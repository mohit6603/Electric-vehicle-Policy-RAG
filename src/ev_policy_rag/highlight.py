"""Show where an answer's figures appear in the cited excerpt, so a reader can check them quickly."""
from __future__ import annotations

import html
import re

NUMBER = re.compile(r'(?<![\w.])\d[\d,]*(?:\.\d+)?')


def _normalise(number: str) -> str:
    return number.replace(',', '').rstrip('.')


def _significant(raw: str, following: str) -> bool:
    """Ignore list numbering and other single digits unless they are a percentage or decimal."""
    digits = re.sub(r'\D', '', raw)
    return len(digits) >= 2 or '.' in raw or following.lstrip().startswith('%')


def key_numbers(texts: list[str]) -> set[str]:
    numbers = set()
    for text in texts:
        for match in NUMBER.finditer(text):
            if _significant(match[0], text[match.end():match.end() + 2]):
                numbers.add(_normalise(match[0]))
    return numbers


def _matches(text: str, numbers: set[str]) -> list[tuple[int, int]]:
    """Spans of the first occurrence of each figure; later repeats usually belong to other table rows."""
    spans, seen = [], set()
    for match in NUMBER.finditer(text):
        value = _normalise(match[0])
        if value in numbers and value not in seen and _significant(match[0], text[match.end():match.end() + 2]):
            seen.add(value)
            end = match.end()
            if text[end:end + 2].lstrip().startswith('%'):
                end = text.index('%', end) + 1
            spans.append((match.start(), end))
    return spans


def _marked(text: str, spans: list[tuple[int, int]], offset: int = 0) -> str:
    parts, position = [], 0
    for start, end in spans:
        start, end = start - offset, end - offset
        if start < position or end > len(text):
            continue
        parts.append(html.escape(text[position:start]))
        parts.append(f'<mark>{html.escape(text[start:end])}</mark>')
        position = end
    parts.append(html.escape(text[position:]))
    return ''.join(parts)


def highlight(excerpt: str, point_texts: list[str], window: int = 320) -> dict:
    """Return {'snippet': html, 'full': html, 'matches': n} for a cited excerpt."""
    text = re.sub(r'\s+', ' ', excerpt).strip()
    spans = _matches(text, key_numbers(point_texts))
    if not spans:
        snippet = text[:window]
        cut = snippet.rfind(' ') if len(text) > window else len(snippet)
        return {'snippet': html.escape(snippet[:cut]) + ('…' if len(text) > window else ''),
                'full': html.escape(text), 'matches': 0}
    # Choose the window that contains the most highlighted figures.
    best_start, best_count = spans[0][0], 0
    for start, _ in spans:
        count = sum(1 for s, e in spans if s >= start and e <= start + window)
        if count > best_count:
            best_start, best_count = start, count
    start = max(0, best_start - 60)
    if start:
        start = text.find(' ', start) + 1 or start
    end = min(len(text), start + window)
    if end < len(text):
        end = text.rfind(' ', start, end) if text.rfind(' ', start, end) > start else end
    inside = [span for span in spans if span[0] >= start and span[1] <= end]
    snippet = ('…' if start else '') + _marked(text[start:end], inside, offset=start) + ('…' if end < len(text) else '')
    return {'snippet': snippet, 'full': _marked(text, spans), 'matches': len(spans)}
