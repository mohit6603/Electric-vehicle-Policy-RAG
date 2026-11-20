import json
import shutil
from dataclasses import replace

import pytest

from ev_policy_rag.corpus import Corpus, CorpusError
from ev_policy_rag.index import RECEIPT_NAME, IndexStateError, build_index, open_index


def test_corpus_loads_all_jurisdictions(corpus):
    assert len(corpus.chunks) == 804
    assert len(corpus.choices) == 9
    assert corpus.cutoff == '2026-09-23'
    assert all(doc.metadata['current_entitlement_answers_allowed'] is False for doc in corpus.chunks)


@pytest.fixture()
def copied_root(settings, tmp_path):
    """A project copy whose processed files and rules can be edited; PDFs are symlinked."""
    data = tmp_path / 'data'
    data.mkdir()
    for name in ('policies', 'ocr'):
        (data / name).symlink_to(settings.data_dir / name)
    shutil.copytree(settings.processed_dir, data / 'processed')
    for name in ('source_manifest.json', 'retrieval_rules.json'):
        shutil.copy(settings.data_dir / name, data / name)
    return replace(settings, root=tmp_path)


def test_changed_chunk_file_is_refused(copied_root):
    path = copied_root.processed_dir / 'delhi' / 'chunks.jsonl'
    path.write_text(path.read_text().replace('Delhi', 'Dehli', 1))
    with pytest.raises(CorpusError, match='Changed delhi/chunks.jsonl'):
        Corpus.load(copied_root)


def test_broken_exclusion_span_is_refused(copied_root):
    rules = json.loads(copied_root.rules_path.read_text())
    page_id = next(pid for pid, rule in rules['page_rules'].items() if rule['exclude_spans'])
    rules['page_rules'][page_id]['exclude_spans'][0]['text_sha256'] = '0' * 64
    copied_root.rules_path.write_text(json.dumps(rules))
    with pytest.raises(CorpusError, match='Exclusion text hash mismatch'):
        Corpus.load(copied_root)


def test_cross_jurisdiction_required_page_is_refused(copied_root):
    rules = json.loads(copied_root.rules_path.read_text())
    rules['required_pages']['Delhi'].append(rules['required_pages']['Gujarat'][0])
    copied_root.rules_path.write_text(json.dumps(rules))
    with pytest.raises(CorpusError, match='Invalid required page for Delhi'):
        Corpus.load(copied_root)


def test_index_reopens_without_embedding_the_corpus(corpus, embeddings, tmp_path):
    documents = corpus.chunks[:40]
    build_index(documents, embeddings, embeddings.info(), tmp_path, 'small', verbose=False)

    class QueryOnly(type(embeddings)):
        def embed_documents(self, texts):
            raise AssertionError('Reopening must not embed the corpus.')

    store = open_index(documents, QueryOnly(), embeddings.info(), tmp_path, 'small')
    assert store._collection.count() == 40


def test_index_detects_changed_model_corpus_and_missing_receipt(corpus, embeddings, tmp_path):
    documents = corpus.chunks[:20]
    build_index(documents, embeddings, embeddings.info(), tmp_path, 'small', verbose=False)
    with pytest.raises(IndexStateError, match='embedding model changed'):
        open_index(documents, embeddings, {'model': 'other'}, tmp_path, 'small')
    with pytest.raises(IndexStateError, match='corpus or embedding model changed'):
        open_index(corpus.chunks[:21], embeddings, embeddings.info(), tmp_path, 'small')
    (tmp_path / RECEIPT_NAME).unlink()
    with pytest.raises(IndexStateError, match='missing or incomplete'):
        open_index(documents, embeddings, embeddings.info(), tmp_path, 'small')
