"""Metric functions. Each takes plain lists and sets so it can be tested without models."""
from __future__ import annotations

import re
from statistics import mean

from ..telemetry import percentile
from .dataset import ABSTAIN_STATUSES, ANSWER, Case


def first_rank(ranked_pages: list[str], relevant: set[str]) -> int | None:
    """1-based rank of the first relevant page, or None."""
    for rank, page in enumerate(ranked_pages, 1):
        if page in relevant:
            return rank
    return None


def unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def retrieval_case_metrics(case: Case, ranked_pages: list[str], context_pages: list[str], context_chars: int,
                           status: str, prompt_tokens: int | None = None, fits: bool | None = None,
                           left_out: int = 0) -> dict:
    """ranked_pages: pages of the top search hits in order (deep list, e.g. 10 chunks).
    fits: whether the request would pass Groq's size limit; evidence in a request that doesn't fit never
    reaches the model, so it counts as zero in delivered_gold_recall."""
    answer = set(case.answer_pages)
    pages = unique(ranked_pages)
    rank = first_rank(pages, answer)
    context = set(context_pages)
    gold_recall = len(case.gold_pages & context) / len(case.gold_pages)
    return {
        'status': status,
        'first_answer_rank': rank,
        'hit@1': rank is not None and rank <= 1,
        'hit@3': rank is not None and rank <= 3,
        'hit@5': rank is not None and rank <= 5,
        'mrr@10': 1 / rank if rank and rank <= 10 else 0.0,
        'context_answer_recall': len(answer & context) / len(answer),
        'context_gold_recall': gold_recall,
        'context_pages': len(context),
        'context_chars': context_chars,
        'prompt_tokens': prompt_tokens,
        'fits_request': fits,
        'delivered_gold_recall': gold_recall if fits is not False else 0.0,
        'left_out_pages': left_out,
    }


def answer_case_metrics(case: Case, result: dict) -> dict:
    status = result['status']
    if not case.answerable:
        return {'status': status, 'correct_status': status in ABSTAIN_STATUSES, 'answered': status == ANSWER}
    text = '\n'.join(point['text'] for point in result.get('points', []))
    facts_found = [bool(re.search(pattern, text, re.I)) for pattern in case.facts]
    cited_pages = unique([source['page_id'] for source in result.get('sources', [])])
    gold = case.gold_pages
    return {
        'status': status,
        'correct_status': status == ANSWER,
        'answered': status == ANSWER,
        'fact_recall': (sum(facts_found) / len(facts_found)) if (facts_found and status == ANSWER) else (
            0.0 if facts_found else None),
        'all_facts': bool(facts_found) and all(facts_found) and status == ANSWER,
        'cites_answer_page': bool(set(case.answer_pages) & set(cited_pages)),
        'citation_precision': (len([p for p in cited_pages if p in gold]) / len(cited_pages)) if cited_pages else None,
        'cited_pages': cited_pages,
        'missing_facts': [pattern for pattern, found in zip(case.facts, facts_found, strict=True) if not found],
    }


def _rate(rows: list[dict], key: str) -> float | None:
    values = [row[key] for row in rows if row.get(key) is not None]
    if not values:
        return None
    return round(mean(float(value) for value in values), 4)


def summarize_retrieval(rows: list[dict]) -> dict:
    retrieved = [row for row in rows if row['status'] == 'retrieved']
    return {
        'cases': len(rows),
        'hit@1': _rate(rows, 'hit@1'), 'hit@3': _rate(rows, 'hit@3'), 'hit@5': _rate(rows, 'hit@5'),
        'mrr@10': _rate(rows, 'mrr@10'),
        'context_answer_recall': _rate(rows, 'context_answer_recall'),
        'context_gold_recall': _rate(rows, 'context_gold_recall'),
        'mean_context_pages': _rate(retrieved, 'context_pages'),
        'mean_context_chars': _rate(retrieved, 'context_chars'),
        'p95_context_chars': percentile([row['context_chars'] for row in retrieved], 95),
        'fits_rate': _rate(rows, 'fits_request'),
        'context_limit_cases': sum(row['status'] == 'context_limit' for row in rows),
        'delivered_gold_recall': _rate(rows, 'delivered_gold_recall'),
        'mean_prompt_tokens': _rate(rows, 'prompt_tokens'),
        'p95_prompt_tokens': percentile([row.get('prompt_tokens') for row in rows], 95),
        'max_prompt_tokens': max((row['prompt_tokens'] for row in rows if row.get('prompt_tokens')), default=None),
        'mean_left_out_pages': _rate(retrieved, 'left_out_pages'),
    }


def summarize_answers(rows: list[dict]) -> dict:
    answerable = [row for row in rows if row['case']['answerable']]
    negatives = [row for row in rows if not row['case']['answerable']]
    a = [row['metrics'] for row in answerable]
    n = [row['metrics'] for row in negatives]
    answered = [m for m in a if m['answered']]
    latencies = [row['result'].get('timings', {}).get('total_s') for row in rows if row['result']['status'] == ANSWER]
    usage = [row['result'].get('usage') or {} for row in rows if row['result'].get('usage')]
    judged = [row['judge'] for row in rows if row.get('judge')]
    supported = sum(j['supported'] for j in judged)
    total_points = sum(j['points'] for j in judged)
    return {
        'cases': len(rows), 'answerable_cases': len(a), 'negative_cases': len(n),
        'answer_rate': _rate(a, 'answered'),
        'fact_recall': _rate(a, 'fact_recall'),
        'all_facts_rate': _rate(a, 'all_facts'),
        'answer_page_cited_rate': _rate(answered, 'cites_answer_page'),
        'citation_precision': _rate(answered, 'citation_precision'),
        'correct_refusal_rate': _rate(n, 'correct_status'),
        'false_answer_rate_on_negatives': _rate(n, 'answered'),
        'judge_supported_point_rate': round(supported / total_points, 4) if total_points else None,
        'judged_cases': len(judged),
        'p50_latency_s': percentile(latencies, 50), 'p95_latency_s': percentile(latencies, 95),
        'mean_prompt_tokens': round(mean(u.get('prompt_tokens', 0) for u in usage), 1) if usage else None,
        'mean_completion_tokens': round(mean(u.get('completion_tokens', 0) for u in usage), 1) if usage else None,
        'status_counts': {status: sum(1 for row in rows if row['result']['status'] == status)
                          for status in sorted({row['result']['status'] for row in rows})},
    }
