"""Load the checked chunks, pages and retrieval rules, refusing anything that changed since ingestion."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from langchain_core.documents import Document

from .config import JURISDICTION_FOLDERS, REPORT_NAME, Settings
from .hashing import file_hash, text_hash

# Metadata fields whose linked pages must always be added to the answer context.
REQUIRED_LINK_FIELDS = ('conditions_page_id', 'conditions_page_ids', 'replacement_page_id', 'road_tax_update_page_id',
                        'incentive_period_page_id', 'policy_period_page_id', 'required_update_page_ids')


class CorpusError(ValueError):
    """Source files, chunks or rules are missing or inconsistent."""


def page_links(metadata: dict, fields) -> list[str]:
    """Page IDs stored in the given metadata fields; fields ending in _ids hold JSON lists."""
    links = []
    for name in fields:
        if name not in metadata:
            continue
        targets = json.loads(metadata[name]) if name.endswith('_ids') else [metadata[name]]
        if not isinstance(targets, list) or not all(isinstance(target, str) for target in targets):
            raise CorpusError(f'Invalid page links: {metadata["page_id"]}')
        links.extend(targets)
    return list(dict.fromkeys(links))


def load_chunks(settings: Settings) -> tuple[list[Document], dict[str, str]]:
    """Chunks from every jurisdiction, only if its ingestion report passed and no file changed since."""
    documents, chunk_files = [], {}
    for folder_name in JURISDICTION_FOLDERS.values():
        folder = settings.processed_dir / folder_name
        report_path = folder / REPORT_NAME
        if not report_path.is_file():
            raise CorpusError(f'Missing ingestion report for {folder_name}; run `ev-rag ingest`.')
        report = json.loads(report_path.read_text())
        if report['technical_status'] != 'passed':
            raise CorpusError(f'Ingestion checks have not passed: {folder_name}')
        for filename, expected in report['artifact_sha256'].items():
            if file_hash(folder / filename) != expected:
                raise CorpusError(f'Changed {folder_name}/{filename}; rerun `ev-rag ingest`.')
        if report.get('source_manifest_sha256') not in (None, file_hash(settings.manifest_path)):
            raise CorpusError(f'Changed source manifest; rerun ingestion for {folder_name}.')
        review = settings.data_dir / 'ocr' / folder_name / 'review.json'
        if 'ocr_review_sha256' in report and report['ocr_review_sha256'] != file_hash(review):
            raise CorpusError(f'Changed OCR review; rerun ingestion for {folder_name}.')
        path = folder / 'chunks.jsonl'
        records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        if len(records) != report['chunk_count']:
            raise CorpusError(f'Chunk count differs from ingestion report: {folder_name}')
        for record in records:
            metadata = record['metadata']
            if not metadata['include_in_draft_chunks'] or not record['page_content'].strip():
                raise CorpusError(f'Empty or excluded chunk: {metadata["chunk_id"]}')
            if not all(isinstance(value, (str, int, float, bool)) for value in metadata.values()):
                raise CorpusError(f'Non-scalar metadata: {metadata["chunk_id"]}')
            documents.append(Document(**record))
        chunk_files[str(path.relative_to(settings.root))] = file_hash(path)
    return documents, chunk_files


@dataclass
class Corpus:
    """Everything retrieval needs, loaded once and checked for consistency."""
    settings: Settings
    chunks: list[Document]
    pages: dict[str, Document]
    rules: dict
    input_hashes: dict[str, str] = field(default_factory=dict)

    @property
    def cutoff(self) -> str:
        return self.rules['verification_cutoff']

    @property
    def choices(self) -> list[str]:
        """Jurisdictions that have indexed chunks, sorted."""
        return sorted({doc.metadata['state'] for doc in self.chunks})

    @property
    def chunk_by_id(self) -> dict[str, Document]:
        return self._chunk_by_id

    def __post_init__(self):
        self._chunk_by_id = {doc.metadata['chunk_id']: doc for doc in self.chunks}

    @classmethod
    def load(cls, settings: Settings | None = None) -> Corpus:
        settings = settings or Settings()
        chunks, chunk_files = load_chunks(settings)
        rules = json.loads(settings.rules_path.read_text())
        cutoff = rules['verification_cutoff']
        hashes = {str(settings.rules_path.relative_to(settings.root)): file_hash(settings.rules_path),
                  str(settings.manifest_path.relative_to(settings.root)): file_hash(settings.manifest_path),
                  **chunk_files}
        pages: dict[str, Document] = {}
        for folder_name in JURISDICTION_FOLDERS.values():
            path = settings.processed_dir / folder_name / 'pages.jsonl'
            hashes[str(path.relative_to(settings.root))] = file_hash(path)
            for line in path.read_text(encoding='utf-8').splitlines():
                doc = Document(**json.loads(line))
                page_id = doc.metadata['page_id']
                if page_id in pages:
                    raise CorpusError(f'Duplicate evidence page: {page_id}')
                if text_hash(doc.page_content) != doc.metadata['text_sha256']:
                    raise CorpusError(f'Page text changed: {page_id}')
                if doc.metadata['verification_cutoff'] != cutoff or doc.metadata['document_date'] > cutoff:
                    raise CorpusError(f'Page is outside the recorded cutoff: {page_id}')
                pages[page_id] = doc
        corpus = cls(settings=settings, chunks=chunks, pages=pages, rules=rules, input_hashes=hashes)
        corpus.validate()
        return corpus

    def validate(self) -> None:
        """Rules must match the loaded pages: unchanged PDFs, same-jurisdiction links, valid exclusion spans."""
        for source, expected in {(doc.metadata['source'], doc.metadata['source_sha256']) for doc in self.pages.values()}:
            if file_hash(self.settings.path(source)) != expected:
                raise CorpusError(f'Source PDF changed; rerun ingestion: {source}')
            self.input_hashes[source] = expected
        for page_id, page in self.pages.items():
            for target in page_links(page.metadata, REQUIRED_LINK_FIELDS + ('related_page_ids',)):
                if target not in self.pages or self.pages[target].metadata['state'] != page.metadata['state']:
                    raise CorpusError(f'Missing or cross-jurisdiction page link: {page_id} -> {target}')
        for jurisdiction, targets in self.rules['required_pages'].items():
            for target in targets:
                if target not in self.pages or self.pages[target].metadata['state'] != jurisdiction:
                    raise CorpusError(f'Invalid required page for {jurisdiction}: {target}')
        for page_id, rule in self.rules['page_rules'].items():
            page = self.pages[page_id]
            if page.metadata['text_sha256'] != rule['page_text_sha256']:
                raise CorpusError(f'Review exclusion offsets after page changes: {page_id}')
            previous_end = 0
            for span in rule['exclude_spans']:
                start, end = span['start'], span['end']
                if not previous_end <= start < end <= len(page.page_content):
                    raise CorpusError(f'Invalid exclusion range: {page_id}')
                if text_hash(page.page_content[start:end]) != span['text_sha256']:
                    raise CorpusError(f'Exclusion text hash mismatch: {page_id}')
                previous_end = end
            for target in rule.get('required_page_ids', []):
                if target not in self.pages or self.pages[target].metadata['state'] != page.metadata['state']:
                    raise CorpusError(f'Invalid rule dependency: {page_id} -> {target}')
        for chunk in self.chunks:
            page = self.pages[chunk.metadata['page_id']]
            start = chunk.metadata['start_index']
            if page.page_content[start:start + len(chunk.page_content)] != chunk.page_content:
                raise CorpusError(f'Chunk no longer matches its page: {chunk.metadata["chunk_id"]}')

    def verify_unchanged(self) -> None:
        """Raise if any input file changed after loading (checked before every retrieval)."""
        for relative, expected in self.input_hashes.items():
            if file_hash(self.settings.path(relative)) != expected:
                raise CorpusError('Retrieval input changed; rerun ingestion and rebuild the index.')

    def page_ids_for(self, jurisdiction: str) -> set[str]:
        return {page_id for page_id, page in self.pages.items() if page.metadata['state'] == jurisdiction}
