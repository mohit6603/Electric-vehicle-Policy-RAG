"""Per-request timings, token usage and cost, appended to logs/requests.jsonl.

Questions are not stored by default (EV_RAG_LOG_QUESTIONS=1 stores them); only a hash and length are.
LangSmith tracing also works without code changes: set LANGSMITH_TRACING=true and LANGSMITH_API_KEY.
"""
from __future__ import annotations

import json
import math
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .hashing import text_hash


class Timer:
    """Collects named phase durations in seconds."""

    def __init__(self):
        self.phases: dict[str, float] = {}
        self._start = time.perf_counter()

    @contextmanager
    def phase(self, name: str):
        start = time.perf_counter()
        try:
            yield
        finally:
            self.phases[name] = round(self.phases.get(name, 0.0) + time.perf_counter() - start, 4)

    def total(self) -> float:
        return round(time.perf_counter() - self._start, 4)


def estimate_cost(usage: dict, input_per_million: float | None, output_per_million: float | None) -> float | None:
    if input_per_million is None or output_per_million is None or not usage:
        return None
    prompt = usage.get('prompt_tokens', 0) or 0
    completion = usage.get('completion_tokens', 0) or 0
    return round(prompt / 1e6 * input_per_million + completion / 1e6 * output_per_million, 6)


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile (q in 0..100)."""
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    rank = max(1, math.ceil(q / 100 * len(values)))
    return values[rank - 1]


def summarize(entries: list[dict]) -> dict:
    latencies = [entry['latency_s'] for entry in entries if entry.get('latency_s') is not None]
    answered = [entry for entry in entries if entry.get('usage')]
    costs = [entry['cost_usd'] for entry in entries if entry.get('cost_usd') is not None]

    def mean(key):
        values = [entry['usage'].get(key, 0) or 0 for entry in answered]
        return round(sum(values) / len(values), 1) if values else None

    return {'requests': len(entries), 'p50_latency_s': percentile(latencies, 50), 'p95_latency_s': percentile(latencies, 95),
            'mean_prompt_tokens': mean('prompt_tokens'), 'mean_completion_tokens': mean('completion_tokens'),
            'mean_cost_usd': round(sum(costs) / len(costs), 6) if costs else None}


class RequestLog:
    def __init__(self, path: Path, enabled: bool = True, log_questions: bool = False,
                 input_per_million: float | None = None, output_per_million: float | None = None):
        self.path = Path(path)
        self.enabled = enabled
        self.log_questions = log_questions
        self.prices = (input_per_million, output_per_million)
        self._lock = threading.Lock()

    def entry(self, reply: dict, question: str, timer: Timer, **extra) -> dict:
        usage = reply.get('usage') or {}
        entry = {'at_utc': datetime.now(UTC).isoformat(), 'status': reply['status'],
                 'jurisdiction': reply.get('jurisdiction'), 'model': reply.get('model'),
                 'latency_s': timer.total(), 'phases_s': dict(timer.phases), 'usage': usage,
                 'cost_usd': estimate_cost(usage, *self.prices),
                 'question_sha256': text_hash(question or ''), 'question_chars': len(question or ''),
                 'retrieval': {key: value for key, value in (reply.get('retrieval') or {}).items()
                               if key in ('mode', 'seed_page_ids', 'context_chars', 'context_pages', 'context_tokens',
                                          'prompt_tokens_estimate', 'left_out_page_ids')},
                 **extra}
        if self.log_questions:
            entry['question'] = question
        return entry

    def write(self, entry: dict) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + '\n')

    def read(self) -> list[dict]:
        if not self.path.is_file():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding='utf-8').splitlines() if line.strip()]
