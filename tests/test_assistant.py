import json

import httpx
from groq import RateLimitError

from conftest import chat_reply, labels_by_page
from ev_policy_rag import assistant as assistant_module
from ev_policy_rag.assistant import REPLY_FIELDS, PolicyAssistant
from ev_policy_rag.telemetry import RequestLog, Timer, percentile, summarize

QUESTION = 'What L1/L2 two-wheeler incentive percentage and per-vehicle cap does the policy state?'


def answer_from_page(title, page, text):
    def reply(prompt):
        label = labels_by_page(prompt).get(f'{title}|{page}')
        if not label:
            return chat_reply({'status': 'not_established', 'points': []})
        return chat_reply({'status': 'supported', 'points': [{'text': text, 'citations': [label]}]})
    return reply


MAHARASHTRA = answer_from_page('Maharashtra Electric Vehicle Policy 2025', 18, 'The incentive is 10% of the ex-factory cost.')


def test_every_reply_has_the_same_fields(make_assistant):
    assistant = make_assistant(MAHARASHTRA)
    replies = [assistant.ask('Central', ''), assistant.ask('Kerala', 'What are the EV incentives?'),
               assistant.ask('Maharashtra', 'Tamil Nadu road tax exemption?'),
               assistant.ask('Central', 'Can I claim an e-2W incentive today?'),
               assistant.ask('Maharashtra', QUESTION)]
    assert [r['status'] for r in replies] == ['clarification_required', 'unsupported_jurisdiction',
                                              'clarification_required', 'not_established', 'document_answer']
    for reply in replies:
        assert set(REPLY_FIELDS) <= set(reply)
        assert reply['current_entitlement_answers_allowed'] is False
    assert replies[3]['reason'] == 'current_entitlement_unverified' and not replies[3]['sources']


def test_answer_reply_carries_timings_and_retrieval_details(make_assistant):
    reply = make_assistant(MAHARASHTRA).ask('Maharashtra', QUESTION)
    assert reply['timings']['total_s'] >= reply['timings']['retrieval_s'] > 0
    assert 'maharashtra_policy_2025-05-23:p18' in reply['retrieval']['context_page_ids']
    assert reply['retrieval']['context_chars'] > 0


def test_progress_events_come_before_the_result(make_assistant):
    events = list(make_assistant(MAHARASHTRA).ask_steps('Maharashtra', QUESTION))
    kinds = [kind for kind, _ in events]
    assert kinds[-1] == 'result' and kinds.count('progress') == 2
    assert events[0][1] == 'Searching the Maharashtra documents'


def test_review_guard_before_answer(make_assistant):
    def must_not_run(text):
        raise AssertionError('Guarded questions must not reach the model.')
    reply = make_assistant(must_not_run).ask('Gujarat', 'What battery capacity limit applied to the purchase subsidy?')
    assert reply['status'] == 'not_established' and reply['reason'] == 'gujarat_battery_limit_review_pending'


def test_review_guard_after_answer_withholds_claim(make_assistant):
    """The scripted model makes a registration claim about e-cycles; the guard withholds it."""
    result = make_assistant(lambda text: _any_label(text, 'E-cycles must be registered under FAME II.')).ask(
        'Tamil Nadu', 'What purchase incentive did the policy list for private e-cycles?')
    assert result['status'] == 'not_established' and result['reason'] == 'cycle_eligibility_review_pending'
    assert not result['sources'] and not result['points']


def _any_label(prompt, text):
    label = sorted(labels_by_page(prompt).values())[0]
    return chat_reply({'status': 'supported', 'points': [{'text': text, 'citations': [label]}]})


def test_missing_key_is_reported_before_retrieval(make_assistant, monkeypatch):
    assistant = make_assistant(MAHARASHTRA)
    monkeypatch.setattr(assistant_module, 'groq_key_available', lambda: False)
    reply = assistant.ask('Maharashtra', QUESTION)
    assert reply['status'] == 'configuration_error' and 'GROQ_API_KEY' in reply['answer']


def test_missing_index_is_reported_without_rebuilding(settings, embeddings, tmp_path, monkeypatch):
    monkeypatch.setenv('EV_RAG_INDEX_DIR', str(tmp_path / 'empty'))
    assistant = PolicyAssistant(settings, embeddings=embeddings, reranker=None)
    result = assistant.start()
    assert result['status'] == 'index_error' and 'build-index' in result['answer']
    assert not (tmp_path / 'empty').exists()


def test_follow_up_is_rewritten_then_answered(make_assistant):
    seen = {}

    def rewrite(prompt):
        seen['prompt'] = prompt
        return chat_reply({'question': 'What incentive applies to L5N electric three-wheeler goods carriers?'})

    assistant = make_assistant(MAHARASHTRA, rewrite_reply=rewrite)
    previous = {'jurisdiction': 'Maharashtra', 'question': QUESTION, 'points': [{'text': 'The incentive is 10%.'}]}
    reply = assistant.ask('Maharashtra', 'What about goods three-wheelers?', follow_up=previous)
    assert reply['rewritten_question'] == 'What incentive applies to L5N electric three-wheeler goods carriers?'
    assert 'The incentive is 10%.' in seen['prompt'] and 'What about goods three-wheelers?' in seen['prompt']
    assert reply['status'] in ('document_answer', 'not_established')


def test_unusable_follow_up_rewrite_asks_for_a_full_question(make_assistant):
    assistant = make_assistant(MAHARASHTRA, rewrite_reply=lambda prompt: chat_reply('nonsense'))
    previous = {'jurisdiction': 'Maharashtra', 'question': QUESTION, 'points': []}
    reply = assistant.ask('Maharashtra', 'and that?', follow_up=previous)
    assert reply['status'] == 'clarification_required' and reply['reason'] == 'followup_rewrite_failed'


def test_compare_runs_each_jurisdiction(make_assistant):
    results = make_assistant(MAHARASHTRA).compare(['Maharashtra', 'Delhi'],
                                                  'Compare Maharashtra and Delhi two-wheeler incentives')
    assert [r['jurisdiction'] for r in results] == ['Maharashtra', 'Delhi']
    assert results[0]['status'] == 'document_answer'
    assert make_assistant(MAHARASHTRA).compare(['Delhi'], 'x')[0]['status'] == 'clarification_required'


def test_request_log_skips_question_text_by_default(make_assistant, tmp_path):
    assistant = make_assistant(MAHARASHTRA)
    assistant.log = RequestLog(tmp_path / 'requests.jsonl', enabled=True, input_per_million=0.15,
                               output_per_million=0.6)
    assistant.ask('Maharashtra', QUESTION)
    entry = json.loads((tmp_path / 'requests.jsonl').read_text().splitlines()[0])
    assert entry['status'] == 'document_answer' and 'question' not in entry
    assert entry['question_chars'] == len(QUESTION) and entry['cost_usd'] == round(1000 / 1e6 * 0.15 + 100 / 1e6 * 0.6, 6)
    assert summarize([entry])['requests'] == 1


def test_percentile_and_timer():
    assert percentile([1, 2, 3, 4], 50) == 2 and percentile([1, 2, 3, 4], 95) == 4 and percentile([], 50) is None
    timer = Timer()
    with timer.phase('x'):
        pass
    assert 'x' in timer.phases and timer.total() >= 0


def _rate_limit(retry_after, message='Rate limit reached on tokens per minute (TPM): Limit 8000'):
    request = httpx.Request('POST', 'https://api.groq.com/openai/v1/chat/completions')
    response = httpx.Response(429, request=request, headers={'retry-after': str(retry_after)})
    return RateLimitError(message, response=response, body=None)


def test_per_minute_limit_is_waited_out_with_a_progress_message(make_assistant):
    calls = []

    def reply(text):
        calls.append(text)
        if len(calls) == 1:
            raise _rate_limit(0.01)
        return chat_reply({'status': 'not_established', 'points': []})
    steps = list(make_assistant(reply).ask_steps('Delhi', 'What road tax exemption applies to electric cars?'))
    assert any(kind == 'progress' and 'Waiting 1 s for the Groq per-minute limit' in payload for kind, payload in steps)
    assert steps[-1][1]['status'] == 'not_established' and len(calls) == 2


def test_daily_limit_is_reported_without_waiting(make_assistant):
    def reply(text):
        raise _rate_limit(3600, 'Rate limit reached on tokens per day (TPD): Limit 200000')
    result = make_assistant(reply).ask('Delhi', 'What road tax exemption applies to electric cars?')
    assert result['status'] == 'rate_limited' and result['retryable'] is False
    assert "Today's Groq allowance" in result['answer'] and result['diagnostics']['limit_window'] == 'day'
