import pytest

from ev_policy_rag.routing import canonical_jurisdiction, focus_question, route_question, screen_question


@pytest.mark.parametrize('selection, expected', [
    ('Delhi', 'Delhi'), ('New Delhi', 'Delhi'), ('Delhi (NCT)', 'Delhi'), ('NCT of Delhi', 'Delhi'), ('DL', 'Delhi'),
    ('Tamil-Nadu', 'Tamil Nadu'), ('Tamilnadu', 'Tamil Nadu'), ('TN', 'Tamil Nadu'), ('UP', 'Uttar Pradesh'),
    ('PM E-DRIVE', 'Central'), ('FAME', None), (None, None),
])
def test_aliases(corpus, selection, expected):
    assert canonical_jurisdiction(corpus.rules, selection) == expected


def route(corpus, selection, question):
    return route_question(corpus.rules, corpus.choices, selection, question)


def test_routing_outcomes(corpus):
    assert route(corpus, 'Delhi', 'What purchase incentive is described?')['status'] == 'ready'
    assert route(corpus, 'Central', '')['status'] == 'clarification_required'
    assert route(corpus, 'Kerala', 'What is the incentive?')['status'] == 'unsupported_jurisdiction'
    assert route(corpus, 'Maharashtra', 'Tamil Nadu road tax')['status'] == 'clarification_required'
    assert route(corpus, 'Central', 'Combine PM E-DRIVE and Maharashtra benefits')['status'] == 'clarification_required'
    assert route(corpus, 'Central', 'Subsidy for electric buses')['status'] == 'unsupported_scope'


def test_lowercase_up_is_not_uttar_pradesh(corpus):
    result = route(corpus, 'Delhi', 'What incentive can I pick up for a scooter?')
    assert result['status'] == 'ready' and result['jurisdiction'] == 'Delhi'


@pytest.mark.parametrize('question, status', [
    ('benefits', 'clarification_required'),
    ('Tell me more?', 'clarification_required'),
    ('Can I claim an e-2W incentive today?', 'not_established'),
    ('Will I get the subsidy next month?', 'not_established'),
    ('Is the subsidy still available?', 'not_established'),
])
def test_screen_question(question, status):
    assert screen_question(question)[0] == status


def test_screen_question_allows_document_questions():
    assert screen_question('What incentive does the 2026 policy state for e-cars?') is None


@pytest.mark.parametrize('question, expected', [
    ('Compare Delhi and Maharashtra two-wheeler incentives', 'Compare Karnataka two-wheeler incentives'),
    ('What are the e-2W incentives in Tamil Nadu, Karnataka and Delhi?', 'What are the e-2W incentives in Karnataka?'),
    ('How do DL and MH differ on road tax?', 'How do Karnataka differ on road tax?'),
    ('What is the two-wheeler incentive?', 'What is the two-wheeler incentive?'),
])
def test_focus_question_rewrites_comparisons_for_one_jurisdiction(corpus, question, expected):
    focused = focus_question(corpus.rules, question, 'Karnataka')
    assert focused == expected
    assert route(corpus, 'Karnataka', focused)['status'] == 'ready'
