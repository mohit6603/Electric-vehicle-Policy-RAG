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

# Groq rejects a request (HTTP 413) when its prompt plus expected answer is over the tokens-per-minute
# limit: 8,000 on the free plan. It counts the answer as the smaller of max_tokens and its own estimate,
# which was 300-815 tokens in our tests; the allowance below covers it.
DEFAULT_MAX_REQUEST_TOKENS = 8_000
ANSWER_ALLOWANCE_TOKENS = 1_000
# Evidence budget in tokens: the smallest at which every test question that can fit kept all its labelled
# pages. The instructions, jurisdiction note and question add up to about 1,000 more, so the largest test
# prompt was 6,798 tokens and prompt + allowance stayed under 8,000. See docs/EVALUATION.md.
DEFAULT_CONTEXT_TOKENS = 5_800


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


def _env_float(name: str) -> float | None:
    value = os.environ.get(name, '').strip()
    return float(value) if value else None


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name, '').strip()
    return int(value) if value else default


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
    # Seed chunks passed on to context assembly. k=2 matched k=4 on hit@1 and context recall in
    # evaluation/RESULTS.md with 17% less context, which matters under Groq's tokens-per-minute limit.
    seed_k: int = 2
    candidate_k: int = 20           # candidates taken from each search before fusion
    rerank: bool = True             # reorder fused candidates with a cross-encoder
    rrf_k: int = 60                 # reciprocal-rank-fusion constant
    include_required_pages: bool = True  # always add each jurisdiction's listed core pages
    follow_adjacent: bool = True    # add the neighbouring pages of each seed hit
    # Tokens of evidence per request, or None for no limit. Lowest-priority pages are left out first;
    # the best match and the pages it requires are never cut (see Retriever.assemble_context).
    max_context_tokens: int | None = DEFAULT_CONTEXT_TOKENS

    def label(self) -> str:
        parts = [self.mode, f'k={self.seed_k}']
        if self.mode == 'hybrid':
            parts.append('rerank' if self.rerank else 'no-rerank')
        if not self.include_required_pages:
            parts.append('no-required-pages')
        if not self.follow_adjacent:
            parts.append('no-adjacent')
        if self.max_context_tokens is not None:
            parts.append(f'budget={self.max_context_tokens}')
        return ' '.join(parts)


# The original pipeline: one dense hit, every required page and link, and no token budget.
BASELINE_RETRIEVAL = RetrievalConfig(mode='dense', seed_k=1, rerank=False, max_context_tokens=None)


def _tokenizer_repo() -> str | None:
    from .tokens import TOKENIZER_REPOS
    value = os.environ.get('EV_RAG_TOKENIZER', '').strip()
    if value.lower() == 'none':
        return None
    return value or TOKENIZER_REPOS.get(os.environ.get('EV_RAG_ANSWER_MODEL', 'openai/gpt-oss-120b'))


def _retrieval_from_env() -> RetrievalConfig:
    """EV_RAG_CONTEXT_TOKENS raises the evidence budget on a larger Groq plan; 0 removes it."""
    budget = _env_int('EV_RAG_CONTEXT_TOKENS', DEFAULT_CONTEXT_TOKENS)
    return RetrievalConfig(max_context_tokens=budget or None)

# USD per million (input, output) tokens, from console.groq.com/docs/model pages on 2026-11-20.
# Used only for cost estimates; override with EV_RAG_PRICE_INPUT_PER_M / EV_RAG_PRICE_OUTPUT_PER_M.
KNOWN_PRICES = {'openai/gpt-oss-120b': (0.15, 0.60)}


def _price(index: int):
    def factory():
        name = 'EV_RAG_PRICE_INPUT_PER_M' if index == 0 else 'EV_RAG_PRICE_OUTPUT_PER_M'
        value = _env_float(name)
        if value is not None:
            return value
        model = os.environ.get('EV_RAG_ANSWER_MODEL', 'openai/gpt-oss-120b')
        return KNOWN_PRICES.get(model, (None, None))[index]
    return factory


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
    retrieval: RetrievalConfig = field(default_factory=_retrieval_from_env)
    # A request over this is not sent; raise it with EV_RAG_MAX_REQUEST_TOKENS on a larger Groq plan.
    max_request_tokens: int = field(default_factory=lambda: _env_int('EV_RAG_MAX_REQUEST_TOKENS',
                                                                      DEFAULT_MAX_REQUEST_TOKENS))
    # Hugging Face repo of the answer model's tokenizer, for exact token counts; EV_RAG_TOKENIZER=none
    # uses the character estimate instead.
    tokenizer_repo: str | None = field(default_factory=_tokenizer_repo)
    log_requests: bool = field(default_factory=lambda: _env_bool('EV_RAG_LOG_REQUESTS', True))
    log_questions: bool = field(default_factory=lambda: _env_bool('EV_RAG_LOG_QUESTIONS', False))
    # Optional USD prices per million tokens, used only to estimate cost in logs and reports.
    price_input_per_million: float | None = field(default_factory=_price(0))
    price_output_per_million: float | None = field(default_factory=_price(1))

    # Groq request settings: temperature 0 keeps answers repeatable. No client retries: the assistant waits
    # out a per-minute limit itself, so the UI can say why it is waiting.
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
