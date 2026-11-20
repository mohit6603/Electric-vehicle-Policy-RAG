"""In-process embeddings with FastEmbed (ONNX, no PyTorch and no separate server)."""
from __future__ import annotations

from importlib.metadata import version
from pathlib import Path

from langchain_core.embeddings import Embeddings

# nomic-embed-text was trained with task prefixes; leaving them out lowers retrieval quality.
TASK_PREFIXES = {
    'nomic-ai/': ('search_query: ', 'search_document: '),
}


class EmbeddingError(RuntimeError):
    """The embedding model could not be loaded or run."""


class FastEmbedEmbeddings(Embeddings):
    def __init__(self, model_name: str, cache_dir: Path | None = None, batch_size: int = 32, threads: int | None = None):
        self.model_name = model_name
        self.cache_dir = cache_dir
        self.batch_size = batch_size
        self.threads = threads
        self._model = None
        self.query_prefix, self.document_prefix = next(
            (prefixes for start, prefixes in TASK_PREFIXES.items() if model_name.startswith(start)), ('', ''))

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding
            try:
                self._model = TextEmbedding(self.model_name, cache_dir=str(self.cache_dir) if self.cache_dir else None,
                                            threads=self.threads)
            except Exception as error:  # download or ONNX runtime failure
                raise EmbeddingError(f'Could not load embedding model {self.model_name}.') from error
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        prefixed = [self.document_prefix + text for text in texts]
        return [vector.tolist() for vector in model.embed(prefixed, batch_size=self.batch_size)]

    def embed_query(self, text: str) -> list[float]:
        model = self._load()
        return next(iter(model.embed([self.query_prefix + text]))).tolist()

    def info(self) -> dict:
        """Recorded in the index receipt: a different model or prefix scheme means a rebuild."""
        return {'provider': 'fastembed', 'model': self.model_name, 'fastembed': version('fastembed'),
                'query_prefix': self.query_prefix, 'document_prefix': self.document_prefix}
