"""Paths, model names and retrieval settings, overridable with environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

# Processed folder for each jurisdiction, in ingestion order.
JURISDICTION_FOLDERS = {
    'Maharashtra': 'maharashtra',
    'Tamil Nadu': 'tamil_nadu',
    'Central': 'central',
    'Uttar Pradesh': 'uttar_pradesh',
    'Delhi': 'delhi',
    'Gujarat': 'gujarat',
    'Telangana': 'telangana',
    'Karnataka': 'karnataka',
    'Madhya Pradesh': 'madhya_pradesh',
}
REPORT_NAME = 'ingestion_report.json'


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


def _env_float(name: str) -> float | None:
    value = os.environ.get(name, '').strip()
    return float(value) if value else None


def _default_root() -> Path:
    if 'EV_RAG_ROOT' in os.environ:
        return Path(os.environ['EV_RAG_ROOT']).resolve()
    # Source checkout: src/ev_policy_rag/config.py -> repository root.
    checkout = Path(__file__).resolve().parents[2]
    if (checkout / 'data' / 'source_manifest.json').is_file():
        return checkout
    return Path.cwd().resolve()


@dataclass(frozen=True)
class RetrievalConfig:
    """How seed chunks are found before the evidence links are followed."""
    mode: str = 'hybrid'            # 'dense' (embeddings only) or 'hybrid' (embeddings + BM25)
    seed_k: int = 4                 # seed chunks passed on to context assembly
    candidate_k: int = 20           # candidates taken from each search before fusion
    rerank: bool = True             # reorder fused candidates with a cross-encoder
    rrf_k: int = 60                 # reciprocal-rank-fusion constant
    include_required_pages: bool = True  # always add each jurisdiction's listed core pages
    follow_adjacent: bool = True    # add the neighbouring pages of each seed hit
    max_context_chars: int = 50_000

    def label(self) -> str:
        parts = [self.mode, f'k={self.seed_k}']
        if self.mode == 'hybrid':
            parts.append('rerank' if self.rerank else 'no-rerank')
        if not self.include_required_pages:
            parts.append('no-required-pages')
        if not self.follow_adjacent:
            parts.append('no-adjacent')
        return ' '.join(parts)


# The original pipeline: one dense hit, every required page and link.
BASELINE_RETRIEVAL = RetrievalConfig(mode='dense', seed_k=1, rerank=False)


@dataclass(frozen=True)
class Settings:
    root: Path = field(default_factory=_default_root)
    embedding_model: str = field(default_factory=lambda: os.environ.get(
        'EV_RAG_EMBEDDING_MODEL', 'nomic-ai/nomic-embed-text-v1.5'))
    reranker_model: str = field(default_factory=lambda: os.environ.get(
        'EV_RAG_RERANKER_MODEL', 'Xenova/ms-marco-MiniLM-L-6-v2'))
    answer_model: str = field(default_factory=lambda: os.environ.get('EV_RAG_ANSWER_MODEL', 'openai/gpt-oss-120b'))
    rewrite_model: str = field(default_factory=lambda: os.environ.get(
        'EV_RAG_REWRITE_MODEL', os.environ.get('EV_RAG_ANSWER_MODEL', 'openai/gpt-oss-120b')))
    collection_name: str = 'ev_policy'
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    log_requests: bool = field(default_factory=lambda: _env_bool('EV_RAG_LOG_REQUESTS', True))
    log_questions: bool = field(default_factory=lambda: _env_bool('EV_RAG_LOG_QUESTIONS', False))
    # Optional USD prices per million tokens, used only to estimate cost in logs and reports.
    price_input_per_million: float | None = field(default_factory=lambda: _env_float('EV_RAG_PRICE_INPUT_PER_M'))
    price_output_per_million: float | None = field(default_factory=lambda: _env_float('EV_RAG_PRICE_OUTPUT_PER_M'))

    # Groq request settings: temperature 0 keeps answers repeatable.
    answer_model_settings: dict = field(default_factory=lambda: {
        'temperature': 0, 'max_tokens': 2048, 'reasoning_effort': 'medium', 'timeout': 60, 'max_retries': 0})

    @property
    def data_dir(self) -> Path:
        return self.root / 'data'

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / 'processed'

    @property
    def manifest_path(self) -> Path:
        return self.data_dir / 'source_manifest.json'

    @property
    def rules_path(self) -> Path:
        return self.data_dir / 'retrieval_rules.json'

    @property
    def index_dir(self) -> Path:
        return Path(os.environ.get('EV_RAG_INDEX_DIR', self.data_dir / 'chroma'))

    @property
    def model_cache_dir(self) -> Path:
        return Path(os.environ.get('FASTEMBED_CACHE_PATH', self.root / '.cache' / 'fastembed'))

    @property
    def log_path(self) -> Path:
        return Path(os.environ.get('EV_RAG_LOG_PATH', self.root / 'logs' / 'requests.jsonl'))

    def path(self, relative: str | Path) -> Path:
        """Resolve a path stored in the data files (always relative to the project root)."""
        return self.root / relative

    def with_retrieval(self, retrieval: RetrievalConfig) -> Settings:
        return replace(self, retrieval=retrieval)
