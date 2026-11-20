"""Build or open the persistent Chroma index; a receipt detects a changed corpus or embedding model."""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from chromadb.config import Settings as ChromaSettings
from chromadb.errors import NotFoundError
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from .hashing import text_hash

RECEIPT_NAME = 'index_manifest.json'


class IndexStateError(ValueError):
    """The saved index is missing, incomplete or out of date."""


def make_index_spec(documents: list[Document], embedding_info: dict, collection: str) -> dict:
    """Fingerprint of the corpus and embedding model. If either changes, the index must be rebuilt."""
    records = [{'page_content': doc.page_content, 'metadata': doc.metadata} for doc in documents]
    ids = [record['metadata']['chunk_id'] for record in records]
    if not ids or len(ids) != len(set(ids)):
        raise IndexStateError('Cannot index empty input or duplicate chunk IDs.')
    records.sort(key=lambda record: record['metadata']['chunk_id'])
    content = json.dumps(records, ensure_ascii=False, sort_keys=True)
    return {'collection': collection, 'corpus_sha256': text_hash(content), 'chunk_count': len(records),
            'embedding': embedding_info, 'distance': 'cosine',
            'chunks_by_state': dict(Counter(doc.metadata['state'] for doc in documents))}


def check_index_contents(store: Chroma, documents: list[Document], check_vectors: bool = False) -> int:
    """Compare stored IDs, text and metadata (and optionally vectors) with the expected chunks."""
    fields = ['documents', 'metadatas'] + (['embeddings'] if check_vectors else [])
    saved = store.get(include=fields)
    expected = {doc.metadata['chunk_id']: doc for doc in documents}
    if len(saved['ids']) != len(expected) or set(saved['ids']) != set(expected):
        raise IndexStateError('Index has missing or stale chunks; rebuild it with `ev-rag build-index`.')
    dimensions = set()
    for position, chunk_id in enumerate(saved['ids']):
        doc = expected[chunk_id]
        if saved['documents'][position] != doc.page_content or saved['metadatas'][position] != doc.metadata:
            raise IndexStateError('Index text or metadata differs from the corpus; rebuild it with `ev-rag build-index`.')
        if check_vectors:
            vector = saved['embeddings'][position]
            if not len(vector) or not all(math.isfinite(value) for value in vector) or not any(vector):
                raise IndexStateError(f'Invalid saved embedding: {chunk_id}')
            dimensions.add(len(vector))
    if check_vectors and len(dimensions) != 1:
        raise IndexStateError('Saved embeddings have inconsistent dimensions.')
    return dimensions.pop() if check_vectors else len(saved['ids'])


def _chroma(collection: str, embeddings: Embeddings, persist_path: Path, **kwargs) -> Chroma:
    return Chroma(collection_name=collection, embedding_function=embeddings, persist_directory=str(persist_path),
                  client_settings=ChromaSettings(anonymized_telemetry=False), **kwargs)


def build_index(documents, embeddings: Embeddings, embedding_info: dict, persist_path: Path, collection: str,
                verbose: bool = True) -> Chroma:
    """Embed every chunk from scratch. The receipt is written last, so a failed build leaves none."""
    spec = make_index_spec(documents, embedding_info, collection)
    persist_path = Path(persist_path)
    persist_path.mkdir(parents=True, exist_ok=True)
    receipt_path = persist_path / RECEIPT_NAME
    receipt_path.unlink(missing_ok=True)
    store = _chroma(collection, embeddings, persist_path, collection_metadata={'hnsw:space': 'cosine'})
    store.reset_collection()
    for start in range(0, len(documents), 32):
        batch = documents[start:start + 32]
        store.add_documents(documents=batch, ids=[doc.metadata['chunk_id'] for doc in batch])
    dimensions = check_index_contents(store, documents, check_vectors=True)
    receipt = {'index_spec': spec, 'embedding_dimensions': dimensions, 'built_at_utc': datetime.now(UTC).isoformat()}
    temporary = receipt_path.with_suffix('.tmp')
    temporary.write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    temporary.replace(receipt_path)
    if verbose:
        print(f'Built index: {len(documents)} chunks, {dimensions} dimensions')
    return store


def index_exists(persist_path: Path) -> bool:
    persist_path = Path(persist_path)
    return (persist_path / RECEIPT_NAME).is_file() and (persist_path / 'chroma.sqlite3').is_file()


def open_index(documents, embeddings: Embeddings, embedding_info: dict, persist_path: Path, collection: str) -> Chroma:
    """Open the saved index without embedding the corpus, after checking the receipt still matches."""
    persist_path = Path(persist_path)
    if not index_exists(persist_path):
        raise IndexStateError('The index is missing or incomplete. Build it once with `ev-rag build-index`.')
    try:
        receipt = json.loads((persist_path / RECEIPT_NAME).read_text())
    except json.JSONDecodeError as error:
        raise IndexStateError('Invalid index receipt; rebuild it with `ev-rag build-index`.') from error
    if receipt.get('index_spec') != make_index_spec(documents, embedding_info, collection):
        raise IndexStateError('The corpus or embedding model changed; rebuild it with `ev-rag build-index`.')
    try:
        store = _chroma(collection, embeddings, persist_path, create_collection_if_not_exists=False)
    except NotFoundError as error:
        raise IndexStateError('The index collection is missing; rebuild it with `ev-rag build-index`.') from error
    check_index_contents(store, documents)
    return store
