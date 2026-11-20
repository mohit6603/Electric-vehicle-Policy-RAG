"""Abstain on topics whose sources need human review, as listed in retrieval_rules.json."""
from __future__ import annotations

import re

from .routing import normalise_jurisdiction_text


def _matches(guard: dict, question: str, answer_text: str | None) -> bool:
    text = normalise_jurisdiction_text(question)
    if not all(re.search(pattern, text, re.I) for pattern in guard.get('question_all', [])):
        return False
    if any(re.search(pattern, text, re.I) for pattern in guard.get('question_none', [])):
        return False
    if 'answer_any' in guard:
        return answer_text is not None and any(re.search(pattern, answer_text, re.I) for pattern in guard['answer_any'])
    return True


def guard_before_answer(rules: dict, jurisdiction: str, question: str) -> dict | None:
    """A guard that stops the request before retrieval and generation."""
    for guard in rules.get('review_guards', []):
        if guard['when'] == 'before_answer' and guard['jurisdiction'] == jurisdiction and _matches(guard, question, None):
            return guard
    return None


def guard_after_answer(rules: dict, jurisdiction: str, question: str, points: list[dict]) -> dict | None:
    """A guard that withholds a generated answer whose claims touch an unreviewed topic."""
    answer_text = '\n'.join(point['text'] for point in points)
    for guard in rules.get('review_guards', []):
        if guard['when'] == 'after_answer' and guard['jurisdiction'] == jurisdiction and _matches(guard, question, answer_text):
            return guard
    return None
