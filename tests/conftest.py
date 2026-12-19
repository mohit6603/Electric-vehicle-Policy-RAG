"""Shared fixtures. Tests run offline: hashed bag-of-words embeddings and a scripted chat model."""
import hashlib
import json
import math
import os
import re
import tempfile
from pathlib import Path

import pytest
from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

os.environ['EV_RAG_LOG_REQUESTS'] = '0'
os.environ['EV_RAG_TOKENIZER'] = 'none'  # offline: use the character estimate, never download a tokenizer
os.environ.setdefault('EV_RAG_INDEX_DIR', tempfile.mkdtemp(prefix='ev-rag-test-index-'))

from ev_policy_rag.config import RetrievalConfig, Settings  # noqa: E402
from ev_policy_rag.corpus import Corpus  # noqa: E402
from ev_policy_rag.retrieval import tokenize  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class HashEmbeddings(Embeddings):
    """Deterministic lexical embeddings: good enough for filtering and ranking tests, no model download."""
    dim = 256

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for token in tokenize(text) or ['empty']:
            digest = int(hashlib.md5(token.encode()).hexdigest(), 16)
            vector[digest % self.dim] += 1.0 if (digest >> 9) % 2 else -1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm if v else 1e-6 for v in vector]

    def embed_documents(self, texts):
        return [self._vector(text) for text in texts]

    def embed_query(self, text):
        return self._vector(text)

    def info(self):
        return {'provider': 'test', 'model': 'hash-256'}


def chat_reply(payload, finish_reason='stop', usage=None):
    content = payload if isinstance(payload, str) else json.dumps(payload)
    return AIMessage(content=content, response_metadata={
        'finish_reason': finish_reason, 'token_usage': usage or {'prompt_tokens': 1000, 'completion_tokens': 100}})


def labels_by_page(prompt_text: str) -> dict[str, str]:
    """Map 'title|page' -> first S label, read from the evidence block of a rendered prompt."""
    found = {}
    for label, title, page in re.findall(r'\[(S\d+)\] [^|]+\| ([^|]+) \| document date [^|]+\| PDF page (\d+)', prompt_text):
        found.setdefault(f'{title.strip()}|{page}', label)
    return found


def scripted_llm(make_reply):
    """A chat model whose reply is computed from the rendered prompt text."""
    return lambda: RunnableLambda(lambda prompt: make_reply(prompt.to_string()))


@pytest.fixture(scope='session')
def settings():
    # No token budget here; budgets are tested with explicit sizes in test_retrieval.py.
    return Settings(root=ROOT, log_requests=False,
                    retrieval=RetrievalConfig(mode='hybrid', seed_k=4, rerank=False, max_context_tokens=None))


@pytest.fixture(scope='session')
def corpus(settings):
    return Corpus.load(settings)


@pytest.fixture(scope='session')
def embeddings():
    return HashEmbeddings()


@pytest.fixture(scope='session')
def built_index(settings, corpus, embeddings):
    from ev_policy_rag.index import build_index
    return build_index(corpus.chunks, embeddings, embeddings.info(), settings.index_dir, settings.collection_name,
                       verbose=False)


@pytest.fixture()
def make_assistant(settings, embeddings, built_index, monkeypatch):
    """Factory for a ready assistant with a scripted model; Groq is never called."""
    from ev_policy_rag import assistant as assistant_module
    from ev_policy_rag.assistant import PolicyAssistant
    monkeypatch.setattr(assistant_module, 'groq_key_available', lambda: True)

    def factory(make_reply=None, rewrite_reply=None, retrieval: RetrievalConfig | None = None):
        s = settings if retrieval is None else settings.with_retrieval(retrieval)
        default = lambda text: chat_reply({'status': 'not_established', 'points': []})  # noqa: E731
        assistant = PolicyAssistant(
            s, embeddings=embeddings, reranker=None,
            llm_factory=scripted_llm(make_reply or default),
            rewrite_llm_factory=scripted_llm(rewrite_reply or (lambda text: chat_reply({'question': 'unused'}))))
        assert assistant.start()['status'] == 'ready'
        return assistant
    return factory
