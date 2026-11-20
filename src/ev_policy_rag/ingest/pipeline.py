"""Load -> link -> split -> check -> save, the same steps for every jurisdiction.

Outputs go to data/processed/<jurisdiction>/: pages.jsonl, chunks.jsonl and ingestion_report.json.
The index refuses to load chunks unless that report passed and its file hashes still match.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from ..config import REPORT_NAME, Settings
from ..hashing import file_hash, text_hash
from .loader import ingestion_acceptance, load_policy_pages, validate_review_status
from .rules import STATES, compact

SPLITTER_SETTINGS = {'chunk_size': 1000, 'chunk_overlap': 200, 'add_start_index': True}

# Metadata fields holding links to other pages. Every link must point to a loaded page.
LINK_LIST_FIELDS = ('related_page_ids', 'conditions_page_ids', 'required_update_page_ids')
LINK_PAGE_FIELDS = ('conditions_page_id', 'policy_period_page_id', 'incentive_period_page_id',
                    'road_tax_update_page_id', 'replacement_page_id', 'replaces_page_id')


def split_pages(pages: list[Document], separators: list[str] | None = None) -> list[Document]:
    """Split pages into overlapping chunks with stable IDs: page ID, start offset and a content hash."""
    splitter = RecursiveCharacterTextSplitter(**SPLITTER_SETTINGS, separators=separators)
    chunks = splitter.split_documents(pages)
    for chunk in chunks:
        digest = text_hash(chunk.page_content)[:12]
        chunk.metadata['chunk_id'] = f"{chunk.metadata['page_id']}:c{chunk.metadata['start_index']}:{digest}"
    return chunks


def check_pages_and_chunks(state, pages, draft_pages, chunks, expected_page_count, cutoff):
    """Check page metadata and links, and that splitting lost no visible text. Returns chunks grouped by page."""
    page_by_id = {doc.metadata['page_id']: doc for doc in pages}
    source_ids = {doc.metadata['source_id'] for doc in pages}
    assert len(pages) == len(page_by_id) == expected_page_count, (state, len(pages))
    assert len({chunk.metadata['chunk_id'] for chunk in chunks}) == len(chunks), 'duplicate chunk IDs'

    for doc in pages:
        metadata = doc.metadata
        assert metadata['state'] == state and doc.page_content.strip()
        assert metadata['source'].endswith('.pdf') and metadata['document_date'] <= cutoff
        validate_review_status(metadata, metadata['page_id'])
        assert metadata['current_benefit_availability'] == 'not_verified'
        assert metadata['current_entitlement_answers_allowed'] is False
        assert metadata['verification_cutoff'] == cutoff
        assert text_hash(doc.page_content) == metadata['text_sha256']
        for field in LINK_LIST_FIELDS:
            assert all(target in page_by_id for target in json.loads(metadata.get(field, '[]'))), (field, metadata['page_id'])
        for field in LINK_PAGE_FIELDS:
            assert field not in metadata or metadata[field] in page_by_id, (field, metadata['page_id'])
        for field in ('supplements_source_id', 'clarifies_source_id', 'amends_source_id'):
            assert field not in metadata or metadata[field] in source_ids, (field, metadata['page_id'])

    # Each chunk must be an exact slice of its page and keep all page metadata.
    chunks_by_page = {doc.metadata['page_id']: [] for doc in draft_pages}
    for chunk in chunks:
        page = page_by_id[chunk.metadata['page_id']]
        start = chunk.metadata['start_index']
        assert start >= 0 and page.page_content[start:start + len(chunk.page_content)] == chunk.page_content
        assert all(chunk.metadata[key] == value for key, value in page.metadata.items())
        assert all(isinstance(value, (str, int, float, bool)) for value in chunk.metadata.values())
        chunks_by_page[chunk.metadata['page_id']].append(chunk)

    # No visible character of a page may fall outside every chunk.
    for page_id, page_chunks in chunks_by_page.items():
        covered = set()
        for chunk in page_chunks:
            start = chunk.metadata['start_index']
            covered.update(range(start, start + len(chunk.page_content)))
        text = page_by_id[page_id].page_content
        assert all(i in covered or char.isspace() for i, char in enumerate(text)), f'text lost on {page_id}'
    return chunks_by_page


def check_phrases(chunks_by_page, expected) -> int:
    """Key facts must be findable after chunking.

    A plain string must appear in at least one chunk of its page; a tuple of strings must appear
    together in one chunk (so a table is never cut in half). Returns the number of checks passed.
    """
    passed = 0
    for page_id, phrases in expected.items():
        chunk_texts = [compact(chunk.page_content) for chunk in chunks_by_page[page_id]]
        for phrase in phrases:
            group = (phrase,) if isinstance(phrase, str) else phrase
            assert any(all(compact(part) in text for part in group) for text in chunk_texts), (page_id, phrase)
            passed += 1
    return passed


def ingestion_code_hash() -> str:
    """One fingerprint of the ingestion code, recorded in each report."""
    digest = hashlib.sha256()
    for name in ('loader.py', 'rules.py', 'pipeline.py'):
        digest.update((Path(__file__).parent / name).read_bytes())
    return digest.hexdigest()


def write_jsonl(path: Path, documents: list[Document]) -> None:
    # newline='\n' keeps the files byte-identical on every OS.
    path.write_text(''.join(
        json.dumps({'page_content': doc.page_content, 'metadata': doc.metadata}, ensure_ascii=False) + '\n'
        for doc in documents), encoding='utf-8', newline='\n')


def save_outputs(config, settings, output_dir, pages, draft_pages, chunks, review_path, phrase_count, cutoff):
    folder = output_dir / config['folder']
    folder.mkdir(parents=True, exist_ok=True)
    write_jsonl(folder / 'pages.jsonl', pages)
    write_jsonl(folder / 'chunks.jsonl', chunks)
    splitter = dict(SPLITTER_SETTINGS)
    if config.get('separators'):
        splitter['separators'] = config['separators']
    report = {
        'checked_at_utc': datetime.now(UTC).isoformat(), 'technical_status': 'passed',
        'team_acceptance': ingestion_acceptance(pages), 'current_benefit_availability': 'not_verified',
        'verification_cutoff': cutoff, 'page_count': len(pages), 'draft_page_count': len(draft_pages),
        'chunk_count': len(chunks),
        'chunks_by_source': dict(Counter(chunk.metadata['source_id'] for chunk in chunks)),
        'splitter': splitter, 'phrase_checks_passed': phrase_count,
        'artifact_sha256': {name: file_hash(folder / name) for name in ('pages.jsonl', 'chunks.jsonl')},
        'ingestion_code_sha256': ingestion_code_hash(),
        'source_manifest_sha256': file_hash(settings.manifest_path),
    }
    if review_path.exists():
        report['ocr_review_sha256'] = file_hash(review_path)
    (folder / REPORT_NAME).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', newline='\n')
    return report


def run_ingestion(settings: Settings | None = None, output_dir: Path | None = None, verbose: bool = True) -> dict:
    """Ingest every jurisdiction. Writes to data/processed unless output_dir is given (used by tests)."""
    settings = settings or Settings()
    output_dir = Path(output_dir) if output_dir else settings.processed_dir
    manifest = json.loads(settings.manifest_path.read_text())
    cutoff = manifest['verification_cutoff']
    summary, all_chunk_ids = {}, []
    for config in STATES:
        state = config['state']
        review_path = settings.data_dir / 'ocr' / config['folder'] / 'review.json'
        review = json.loads(review_path.read_text()) if review_path.exists() else {'pages': []}
        pages = load_policy_pages(manifest, review, state, settings.root)
        page_by_id = {doc.metadata['page_id']: doc for doc in pages}
        config['link'](pages, page_by_id, manifest)
        draft_pages = [doc for doc in pages if doc.metadata['include_in_draft_chunks']]
        chunks = split_pages(draft_pages, config.get('separators'))
        chunks_by_page = check_pages_and_chunks(state, pages, draft_pages, chunks, config['pages'], cutoff)
        phrase_count = check_phrases(chunks_by_page, config['phrases'])
        if 'check' in config:
            config['check'](page_by_id)
        save_outputs(config, settings, output_dir, pages, draft_pages, chunks, review_path, phrase_count, cutoff)
        summary[state] = {'pages': len(pages), 'chunks': len(chunks), 'phrase_checks': phrase_count}
        all_chunk_ids += [chunk.metadata['chunk_id'] for chunk in chunks]
        if verbose:
            print(f'{state:15} pages: {len(pages):3}  chunks: {len(chunks):3}  phrase checks passed: {phrase_count}')
    # Chunk IDs must be unique across all jurisdictions so the index never mixes them up.
    assert len(all_chunk_ids) == len(set(all_chunk_ids))
    if verbose:
        print('Total chunks:', len(all_chunk_ids))
    return summary
