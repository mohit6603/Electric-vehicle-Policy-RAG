import json
import re

import pytest

from ev_policy_rag.evaluation.dataset import Case, load_cases
from ev_policy_rag.evaluation.metrics import (
    answer_case_metrics,
    retrieval_case_metrics,
    summarize_answers,
    summarize_retrieval,
)


@pytest.fixture(scope='module')
def dev_cases(settings, corpus):
    states = {pid: page.metadata['state'] for pid, page in corpus.pages.items()}
    return load_cases(settings.root / 'evaluation' / 'dev_cases.json', states)[1]


def test_dev_set_shape(dev_cases):
    assert len(dev_cases) >= 60
    assert sum(not case.answerable for case in dev_cases) >= 12
    assert len({case.jurisdiction for case in dev_cases if case.answerable}) == 9


def test_every_expected_fact_is_printed_on_its_labelled_pages(dev_cases, corpus):
    """Keeps the labels honest: a fact pattern must match the text of the pages it is credited to."""
    for case in dev_cases:
        if not case.answerable:
            continue
        text = ' '.join(re.sub(r'\s+', ' ', corpus.pages[page].page_content) for page in case.gold_pages)
        for pattern in case.facts:
            assert re.search(pattern, text, re.I), (case.id, pattern)


def test_dataset_rejects_pages_from_another_jurisdiction(tmp_path):
    path = tmp_path / 'cases.json'
    path.write_text(json.dumps({'cases': [{'id': 'x', 'jurisdiction': 'Delhi', 'question': 'q?',
                                           'expected_status': 'document_answer', 'answer_pages': ['g:p1']}]}))
    with pytest.raises(ValueError, match='not a Delhi page'):
        load_cases(path, {'g:p1': 'Gujarat'})


CASE = Case(id='c', jurisdiction='Delhi', question='q', expected_status='document_answer',
            answer_pages=('a:p1',), support_pages=('a:p2',), facts=('10,?000', '2\\.25'))


def test_retrieval_metrics():
    row = retrieval_case_metrics(CASE, ['a:p9', 'a:p1', 'a:p1', 'a:p3'], ['a:p1', 'a:p5'], 1200, 'retrieved')
    assert row['first_answer_rank'] == 2 and not row['hit@1'] and row['hit@3']
    assert row['mrr@10'] == 0.5 and row['context_answer_recall'] == 1.0 and row['context_gold_recall'] == 0.5
    summary = summarize_retrieval([row])
    assert summary['hit@3'] == 1.0 and summary['mean_context_chars'] == 1200


def test_answer_metrics():
    result = {'status': 'document_answer', 'points': [{'text': 'Rs 10000 up to 2.25 lakh'}],
              'sources': [{'page_id': 'a:p1'}, {'page_id': 'a:p7'}], 'timings': {'total_s': 3.0},
              'usage': {'prompt_tokens': 900, 'completion_tokens': 90}}
    metrics = answer_case_metrics(CASE, result)
    assert metrics['fact_recall'] == 1.0 and metrics['all_facts'] and metrics['cites_answer_page']
    assert metrics['citation_precision'] == 0.5
    negative = Case(id='n', jurisdiction='Delhi', question='q', expected_status='not_established')
    refused = answer_case_metrics(negative, {'status': 'clarification_required'})
    assert refused['correct_status'] and not refused['answered']
    summary = summarize_answers([
        {'case': {'answerable': True}, 'metrics': metrics, 'result': result},
        {'case': {'answerable': False}, 'metrics': refused, 'result': {'status': 'clarification_required'}}])
    assert summary['correct_refusal_rate'] == 1.0 and summary['fact_recall'] == 1.0 and summary['p50_latency_s'] == 3.0
