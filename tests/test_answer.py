from dataclasses import replace

import httpx
import pytest
from groq import APITimeoutError, AuthenticationError, InternalServerError, RateLimitError

from conftest import chat_reply, labels_by_page, scripted_llm
from ev_policy_rag.answer import Answerer, PolicyAnswer, PolicyPoint, checked_points, render_answer
from ev_policy_rag.config import RetrievalConfig
from ev_policy_rag.retrieval import Retriever
from ev_policy_rag.tokens import estimate_tokens

QUESTION = 'What L1/L2 two-wheeler incentive percentage and per-vehicle cap does the policy state?'


@pytest.fixture()
def retrieval(corpus, built_index):
    retriever = Retriever(corpus, built_index, RetrievalConfig(mode='hybrid', seed_k=4, rerank=False))
    result = retriever.retrieve('Maharashtra', QUESTION)
    assert result['status'] == 'retrieved'
    return result


def cite_page_18(text):
    label = labels_by_page(text)['Maharashtra Electric Vehicle Policy 2025|18']
    return chat_reply({'status': 'supported', 'points': [
        {'text': 'The incentive for e-2W (L1 and L2) is 10% of the ex-factory cost.', 'citations': [label]},
        {'text': 'The maximum incentive per vehicle is Rs 10,000.', 'citations': [label, label]}]})


def test_valid_answer_gets_page_links_and_excerpts(corpus, settings, retrieval):
    result = Answerer(corpus, settings, scripted_llm(cite_page_18)).answer(retrieval, QUESTION)
    assert result['status'] == 'document_answer'
    assert len(result['sources']) == 1  # duplicate citations collapse to one source
    source = result['sources'][0]
    assert source['page_id'] == 'maharashtra_policy_2025-05-23:p18'
    assert source['official_url'].endswith('#page=18')
    assert 'not verified' in result['answer'] and '2026-09-23' in result['answer']
    assert '10,000' in result['points'][1]['citations'][0]['source_excerpt']


@pytest.mark.parametrize('reply', [
    chat_reply('not json at all'),
    chat_reply({'status': 'supported', 'points': [{'text': 'Claim', 'citations': ['S999']}]}),
    chat_reply({'status': 'supported', 'points': [{'text': 'See https://example.com', 'citations': ['S1']}]}),
    chat_reply({'status': 'supported', 'points': [{'text': 'Claim [S1]', 'citations': ['S1']}]}),
    chat_reply({'status': 'not_established', 'points': [{'text': 'Claim', 'citations': ['S1']}]}),
    chat_reply({'status': 'supported', 'points': []}),
    chat_reply({'status': 'supported', 'points': [{'text': 'Cut off', 'citations': ['S1']}]}, finish_reason='length'),
])
def test_invalid_model_output_is_withheld(corpus, settings, retrieval, reply):
    result = Answerer(corpus, settings, scripted_llm(lambda text: reply)).answer(retrieval, QUESTION)
    assert result['status'] == 'citation_error'
    assert result['sources'] == [] and result['points'] == []


def test_abstention_is_passed_through(corpus, settings, retrieval):
    llm = scripted_llm(lambda text: chat_reply({'status': 'not_established', 'points': []}))
    result = Answerer(corpus, settings, llm).answer(retrieval, QUESTION)
    assert result['status'] == 'not_established' and not result['sources']


class ExactCounter:
    """Stands in for the real tokenizer: an exact count lets the answerer refuse before calling Groq."""
    exact = True

    def __call__(self, text):
        return estimate_tokens(text)


def test_request_over_the_groq_limit_is_refused_without_calling_groq(corpus, settings, retrieval):
    def never():
        raise AssertionError('Groq must not be called for a request it would reject.')
    small_plan = replace(settings, max_request_tokens=2000)
    result = Answerer(corpus, small_plan, never, ExactCounter()).answer(retrieval, QUESTION)
    assert result['status'] == 'request_too_large' and result['prompt_tokens_estimate'] > 1000


def test_estimated_counts_leave_the_size_decision_to_groq(corpus, settings, retrieval):
    reply = chat_reply({'status': 'not_established', 'points': []})
    result = Answerer(corpus, replace(settings, max_request_tokens=2000), scripted_llm(lambda text: reply)).answer(
        retrieval, QUESTION)
    assert result['status'] == 'not_established'


def test_comparison_symbols_become_words():
    sources = {'S1': type('Doc', (), {'page_content': 'x'})()}
    parsed = PolicyAnswer(status='supported', points=[PolicyPoint(text='Cars > Rs 10 lakh and <= 5 kWh', citations=['S1'])])
    assert checked_points(parsed, sources)[0]['text'] == 'Cars more than Rs 10 lakh and at most 5 kWh'


def test_historical_points_are_labelled(corpus, built_index, settings):
    retriever = Retriever(corpus, built_index, RetrievalConfig(mode='dense', seed_k=1, rerank=False))
    retrieval = retriever.retrieve('Tamil Nadu', 'Until when were demand incentives provided?')
    from ev_policy_rag.answer import label_evidence
    _, sources = label_evidence(corpus, retrieval)
    historical = next(sid for sid, doc in sources.items() if doc.metadata['context_role'] == 'historical_only')
    points = [{'text': 'Demand incentives applied till 31.12.2025.', 'citations': [{'source_id': historical, 'source_excerpt': ''}]}]
    answer, _ = render_answer(points, sources, 'Tamil Nadu', corpus.cutoff)
    assert 'Historical provision: Demand incentives' in answer and points[0]['historical']


def _http_error(cls, status):
    request = httpx.Request('POST', 'https://api.groq.com/openai/v1/chat/completions')
    return cls('error', response=httpx.Response(status, request=request), body=None)


@pytest.mark.parametrize('error, status, retryable', [
    (_http_error(AuthenticationError, 401), 'authentication_error', False),
    (_http_error(RateLimitError, 429), 'rate_limited', True),
    (_http_error(InternalServerError, 503), 'model_unavailable', True),
    (APITimeoutError(request=httpx.Request('POST', 'https://api.groq.com')), 'model_timeout', True),
])
def test_groq_failures_become_clear_statuses(make_assistant, error, status, retryable):
    def fail(text):
        raise error
    result = make_assistant(fail).ask('Maharashtra', QUESTION)
    assert result['status'] == status
    assert result['retryable'] is retryable
    assert result['diagnostics']['phase'] == 'generation'
    assert 'error' not in result['answer'].lower() or status != 'authentication_error'
