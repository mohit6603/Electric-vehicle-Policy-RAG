"""Turn the PDFs listed in data/source_manifest.json into one Document per physical page."""
from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.documents import Document
from pypdf import PdfReader

from ..hashing import file_hash, text_hash

MANIFEST_FIELDS = (
    'state', 'policy_year', 'source_id', 'document_title', 'document_date', 'official_url',
    'team_verified', 'accepted_for_ingestion', 'current_benefit_availability', 'current_entitlement_answers_allowed',
)
OPTIONAL_FIELDS = (
    'supplements_source_id', 'clarifies_source_id', 'amends_source_id', 'amended_section', 'effective_from',
    'effective_to', 'benefit_scope', 'document_date_precision', 'text_derivation',
)


def validate_review_status(record: dict, label: str) -> None:
    """Review flags must be booleans; accepted text needs a named reviewer and a valid past date."""
    verified = record['team_verified']
    accepted = record.get('accepted_for_ingestion', False)
    if type(verified) is not bool or type(accepted) is not bool:
        raise ValueError(f'Review flags must be booleans: {label}')
    if accepted and not verified:
        raise ValueError(f'Accepted text needs team verification: {label}')
    if verified:
        if not isinstance(record.get('reviewer'), str) or not record['reviewer'].strip():
            raise ValueError(f'Missing team reviewer: {label}')
        try:
            reviewed = datetime.strptime(record['reviewed_on'], '%Y-%m-%d').date()
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f'Missing or invalid team review date: {label}') from error
        if reviewed > datetime.now(UTC).date():
            raise ValueError(f'Team review date is in the future: {label}')


def ingestion_acceptance(documents: list[Document]) -> str:
    """A jurisdiction counts as accepted only if every page is."""
    if all(doc.metadata['accepted_for_ingestion'] for doc in documents):
        return 'team_review_recorded'
    return 'deferred_not_verified'


def load_policy_pages(manifest: dict, review: dict, state: str, root: Path) -> list[Document]:
    """Load every selected page of every source for one jurisdiction, using reviewed OCR text where listed."""
    sources = [source for source in manifest['sources'] if source['state'] == state]
    if not sources or len({source['source_id'] for source in sources}) != len(sources):
        raise ValueError('Missing or duplicate source records.')

    ocr_pages = {}
    for page in review['pages']:
        key = (page['source_id'], page['pdf_page'])
        if key in ocr_pages:
            raise ValueError(f'Duplicate OCR page: {key}')
        ocr_pages[key] = page

    documents = []
    for source in sources:
        source_id = source['source_id']
        validate_review_status(source, source_id)
        pdf_path = root / source['filename']
        if file_hash(pdf_path) != source['sha256']:
            raise ValueError(f'PDF hash mismatch: {source_id}')
        reader = PdfReader(pdf_path)
        if len(reader.pages) != source['pdf_page_count']:
            raise ValueError(f'PDF page count mismatch: {source_id}')
        page_numbers = source['candidate_pdf_pages']
        if not page_numbers or len(set(page_numbers)) != len(page_numbers):
            raise ValueError(f'Missing or duplicate candidate pages: {source_id}')
        source_ocr = {page for sid, page in ocr_pages if sid == source_id}
        uses_ocr = 'ocr_review_file' in source
        expected_ocr = set(source.get('ocr_pdf_pages', page_numbers)) if uses_ocr else set()
        if not expected_ocr <= set(page_numbers):
            raise ValueError(f'OCR pages outside candidate pages: {source_id}')
        if uses_ocr and source_ocr != expected_ocr:
            raise ValueError(f'OCR coverage mismatch: {source_id}')
        if source_ocr and not uses_ocr:
            raise ValueError(f'Unexpected OCR records: {source_id}')

        for pdf_page in page_numbers:
            if not isinstance(pdf_page, int) or not 1 <= pdf_page <= len(reader.pages):
                raise ValueError(f'Invalid physical page: {source_id}, {pdf_page}')
            metadata = {key: source[key] for key in MANIFEST_FIELDS}
            if source['team_verified']:
                metadata.update(reviewer=source['reviewer'], reviewed_on=source['reviewed_on'])
            metadata.update({
                'source': source['filename'],
                'source_sha256': source['sha256'],
                'pdf_page': pdf_page,
                'page_id': f'{source_id}:p{pdf_page}',
                'page_role': source.get('page_roles', {}).get(str(pdf_page), 'policy_text'),
                'verification_cutoff': manifest['verification_cutoff'],
                'text_status': 'pdf_extraction',
            })
            for key in OPTIONAL_FIELDS:
                if key in source:
                    metadata[key] = source[key]

            if pdf_page in source_ocr:
                # Scanned or garbled page: use the reviewed OCR text file instead of the PDF text.
                page = ocr_pages[(source_id, pdf_page)]
                validate_review_status(page, f'{source_id}:p{pdf_page}')
                if source['accepted_for_ingestion'] and not page.get('accepted_for_ingestion', False):
                    raise ValueError(f'Accepted source contains unaccepted OCR: {source_id}, {pdf_page}')
                if page['source_pdf'] != source['filename'] or page['source_sha256'] != source['sha256']:
                    raise ValueError(f'OCR source mismatch: {source_id}, {pdf_page}')
                if page.get('page_role', metadata['page_role']) != metadata['page_role']:
                    raise ValueError(f'OCR page role mismatch: {source_id}, {pdf_page}')
                text_path = root / page['proposed_text']
                if file_hash(text_path) != page['proposed_sha256']:
                    raise ValueError(f'OCR proposal hash mismatch: {source_id}, {pdf_page}')
                page_text = text_path.read_text(encoding='utf-8')
                if 'text_derivation' in page:
                    metadata['text_derivation'] = page['text_derivation']
                metadata.update({
                    'text_file': page['proposed_text'],
                    'text_status': 'ai_proposal',
                    'team_verified': source['team_verified'] and page['team_verified'],
                    'accepted_for_ingestion': source['accepted_for_ingestion'] and page.get('accepted_for_ingestion', False),
                })
                if metadata['team_verified']:
                    metadata.update(reviewer=page['reviewer'], reviewed_on=page['reviewed_on'])
                    note = re.sub('pending team review', 'team review recorded',
                                  metadata.get('text_derivation', 'AI-assisted OCR text'), flags=re.I)
                    metadata['text_derivation'] = note + f" Reviewer: {page['reviewer']}, {page['reviewed_on']}."
                else:
                    metadata.pop('reviewer', None)
                    metadata.pop('reviewed_on', None)
            else:
                pdf = reader.pages[pdf_page - 1]
                if pdf_page in source.get('layout_pdf_pages', []):
                    raw_text = pdf.extract_text(extraction_mode='layout')
                    # Collapse layout padding, keeping row order and line breaks.
                    page_text = '\n'.join(' '.join(line.split()) for line in raw_text.splitlines())
                    page_text = re.sub(r'\n{3,}', '\n\n', page_text).strip()
                    metadata['text_status'] = 'pdf_layout_whitespace_normalized'
                else:
                    page_text = pdf.extract_text()
            # Mixed-language pages: keep only the English part from the recorded marker.
            marker = source.get('text_start_markers', {}).get(str(pdf_page))
            if marker:
                if marker not in page_text:
                    raise ValueError(f'Missing text start marker: {source_id}, {pdf_page}')
                metadata['raw_text_sha256'] = text_hash(page_text)
                page_text = page_text[page_text.index(marker):]
                metadata['text_scope'] = 'english_section_from_recorded_marker'
            if not page_text or not page_text.strip():
                raise ValueError(f'Empty page text: {source_id}, {pdf_page}')
            metadata['text_sha256'] = text_hash(page_text)
            documents.append(Document(page_content=page_text, metadata=metadata))
    return documents
