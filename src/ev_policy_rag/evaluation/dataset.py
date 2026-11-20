"""Load and validate the development evaluation set (evaluation/dev_cases.json)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ANSWER = 'document_answer'
ABSTAIN_STATUSES = frozenset({'not_established', 'clarification_required', 'unsupported_jurisdiction',
                              'unsupported_scope', 'no_evidence'})


@dataclass(frozen=True)
class Case:
    id: str
    jurisdiction: str
    question: str
    expected_status: str
    answer_pages: tuple[str, ...] = ()
    support_pages: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()
    origin: str = ''
    tags: tuple[str, ...] = field(default_factory=tuple)

    @property
    def answerable(self) -> bool:
        return self.expected_status == ANSWER

    @property
    def gold_pages(self) -> set[str]:
        return set(self.answer_pages) | set(self.support_pages)


def load_cases(path: Path, page_states: dict[str, str]) -> tuple[dict, list[Case]]:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    cases, seen = [], set()
    for raw in data['cases']:
        case = Case(id=raw['id'], jurisdiction=raw['jurisdiction'], question=raw['question'],
                    expected_status=raw['expected_status'], answer_pages=tuple(raw.get('answer_pages', [])),
                    support_pages=tuple(raw.get('support_pages', [])), facts=tuple(raw.get('facts', [])),
                    origin=raw.get('origin', ''), tags=tuple(raw.get('tags', [])))
        if case.id in seen:
            raise ValueError(f'Duplicate case id: {case.id}')
        seen.add(case.id)
        if not case.question.strip():
            raise ValueError(f'{case.id}: empty question')
        if case.answerable:
            if not case.answer_pages:
                raise ValueError(f'{case.id}: an answerable case needs answer_pages')
            for page in case.gold_pages:
                if page_states.get(page) != case.jurisdiction:
                    raise ValueError(f'{case.id}: {page} is not a {case.jurisdiction} page')
        elif case.expected_status not in ABSTAIN_STATUSES:
            raise ValueError(f'{case.id}: unknown expected_status {case.expected_status}')
        for pattern in case.facts:
            re.compile(pattern)
        cases.append(case)
    return data, cases
