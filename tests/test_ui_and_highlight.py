from gradio_client import Client

from ev_policy_rag.highlight import highlight, key_numbers
from ev_policy_rag.ui import build_app, result_card, sources_html
from test_assistant import MAHARASHTRA, QUESTION


def test_key_numbers_ignore_list_numbering():
    assert key_numbers(['Item 1 is 10% of Rs 1,00,000 and 2.5 lakh']) == {'1', '10', '100000', '2.5'} - {'1'}


def test_highlight_matches_indian_and_western_formats():
    excerpt = '1 e-2W (L1 & L2) 10% 1,00,000 10,000\n2 e-3W (L5M) 10% 15,000 30,000'
    marked = highlight(excerpt, ['The cap is 100,000 vehicles and Rs 10,000 each at 10%.'])
    assert '<mark>1,00,000</mark>' in marked['snippet'] and '<mark>10%</mark>' in marked['snippet']
    assert marked['snippet'].count('<mark>10,000</mark>') == 1
    assert marked['matches'] == 3


def test_highlight_escapes_html():
    marked = highlight('<script>alert(1)</script> fee 5,000', ['fee is 5,000'])
    assert '<script>' not in marked['snippet'] and '&lt;script&gt;' in marked['full']


def test_cards_render_answer_sources_and_escape_text(make_assistant):
    result = make_assistant(MAHARASHTRA).ask('Maharashtra', QUESTION)
    card = result_card(result)
    assert 'Review pending' in card and 'href="https://' in card and '#page=18' in card
    sources = sources_html(result)
    assert 'Open PDF page 18' in sources and '<mark>10%</mark>' in sources
    error = result_card({**result, 'status': 'internal_error', 'answer': '<b>x</b>', 'points': [], 'sources': []})
    assert '&lt;b&gt;x&lt;/b&gt;' in error and 'Couldn&#x27;t answer' in error


def test_app_serves_answers_over_http(make_assistant):
    assistant = make_assistant(MAHARASHTRA)
    demo = build_app(assistant, {'status': 'ready', 'answer': 'ok'})
    _, url, _ = demo.launch(prevent_thread_lock=True, server_name='127.0.0.1', server_port=None, show_api=False,
                            quiet=True)
    try:
        client = Client(url, verbose=False)
        # gr.State is not part of the HTTP API: five inputs in, three outputs back.
        answer, sources, _follow = client.predict(
            'Ask one jurisdiction', 'Maharashtra', [], QUESTION, False, api_name='/answer_policy')
        assert 'ex-factory cost' in answer and 'PDF page 18' in sources
    finally:
        demo.close()
