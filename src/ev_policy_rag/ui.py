"""Workbench UI: ask on the left, the cited answer and its evidence on the right."""
from __future__ import annotations

import html
import json
from datetime import date

import gradio as gr

from .assistant import MAX_COMPARE, PolicyAssistant
from .highlight import highlight
from .routing import canonical_jurisdiction

MODE_ONE, MODE_COMPARE = 'Ask one jurisdiction', 'Compare'

# (jurisdiction, short label shown on the button, full question)
EXAMPLES = [
    ('Central', 'e-2W rate, cap and price ceiling',
     'According to the supplied amendment, what is the e-2W incentive rate, cap, price ceiling and percentage limit?'),
    ('Maharashtra', 'L1/L2 two-wheeler incentive',
     'What L1/L2 two-wheeler incentive percentage and per-vehicle cap does the policy state?'),
    ('Tamil Nadu', 'Motor vehicle tax exemption',
     'Which vehicles and dates are covered by the later motor vehicle tax exemption?'),
    ('Uttar Pradesh', 'Two-wheeler purchase subsidy',
     'What two-wheeler purchase subsidy and funding limit does the July 2024 amendment state?'),
    ('Delhi', 'Two-wheeler incentive rates and caps',
     'What yearly two-wheeler purchase incentive rates, caps and price ceiling does the 2026 policy state?'),
    ('Gujarat', 'Auto-rickshaw tax and 2026 deadline',
     'What tax rates and rebates are listed for electric auto rickshaws licensed for up to three passengers, and what '
     'deadline does the 2026 extension state?'),
    ('Telangana', 'Private e-car road tax exemption',
     'What road tax and registration fee exemption, deadline and vehicle-count limit does the 2024 notification state '
     'for private electric cars?'),
    ('Karnataka', 'Fast-charging station subsidy',
     'What fast-charging subsidy rate, per-station cap and station count does the 2025 policy state, and are slow '
     'chargers incentivized?'),
    ('Madhya Pradesh', 'Public charging station subsidy',
     'What small public charging station subsidy rate, cost basis, cap and station count do the supplied documents state?'),
]

STATUS_LABELS = {
    'document_answer': ('Answer', 'ok'),
    'not_established': ('Not established by the documents', 'info'),
    'clarification_required': ('Needs a clearer question', 'info'),
    'unsupported_jurisdiction': ('Not covered', 'info'),
    'unsupported_scope': ('Outside the covered scope', 'info'),
    'no_evidence': ('No matching evidence', 'info'),
    'context_limit': ('Question too broad', 'info'),
    'citation_error': ('Answer withheld', 'warn'),
    'rate_limited': ('Answer service busy', 'warn'),
}

HEAD = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@600;700'
        '&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500&display=swap">')

CSS = """
:root { --wb-primary:#0A7A5E; --wb-primary-hover:#08644D; --wb-accent:#2F64E0; --wb-line:#E3E7EC; --wb-muted:#64707F;
  --wb-bg:#F2F4F7; --wb-surface:#FFFFFF; --wb-text:#0F1722; --wb-green-soft:#E3F3ED; --wb-blue-soft:#EAF0FD;
  --wb-amber-soft:#FFF3D6; --wb-amber:#8A5A00; --wb-red-soft:#FDECEC; --wb-red:#A3261F; --wb-mark:#FFF1B8; }
.dark { --wb-primary:#3FBF96; --wb-primary-hover:#5ED0AA; --wb-accent:#8DB0FF; --wb-line:#243041; --wb-muted:#93A0B2;
  --wb-bg:#0D131A; --wb-surface:#151D27; --wb-text:#E5ECF4; --wb-green-soft:#12352C; --wb-blue-soft:#1A2A4A;
  --wb-amber-soft:#3A2C10; --wb-amber:#F2C46D; --wb-red-soft:#3D1A1A; --wb-red:#FF9B91; --wb-mark:#5A4A12; }
.gradio-container { max-width: 1240px !important; margin: 0 auto !important; }
.wb-top { display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; padding:4px 2px 8px; }
.wb-brand { display:flex; gap:10px; align-items:center; font-family:"Plus Jakarta Sans",Inter,sans-serif; font-weight:700; font-size:18px; color:var(--wb-text); }
.wb-logo { width:30px; height:30px; border-radius:9px; background:var(--wb-primary); display:grid; place-items:center; flex:none; }
.wb-pills { display:flex; gap:6px; flex-wrap:wrap; }
.wb-pill { font-size:12.5px; padding:3px 10px; border-radius:999px; background:var(--wb-surface); color:var(--wb-muted); border:1px solid var(--wb-line); display:inline-flex; gap:6px; align-items:center; }
.wb-pill.ok::before, .wb-pill.bad::before { content:""; width:7px; height:7px; border-radius:50%; background:var(--wb-primary); }
.wb-pill.bad::before { background:var(--wb-red); }
.wb-h { font-family:"Plus Jakarta Sans",Inter,sans-serif !important; font-weight:700; font-size:16px; color:var(--wb-text); margin:0; }
.wb-ask { gap:14px !important; background:var(--wb-surface); border:1px solid var(--wb-line); border-radius:12px; padding:18px !important; box-sizing:border-box; max-width:100%; }
.wb-card, .wb-src { box-sizing:border-box; max-width:100%; overflow-wrap:anywhere; }
@media (max-width: 640px) { .gradio-container { padding-left:12px !important; padding-right:12px !important; } .wb-ask { padding:14px !important; } .wb-card { padding:14px; } }
.wb-ask .block { border:0 !important; box-shadow:none !important; padding:0 !important; background:transparent !important; }
.wb-ask .form { border:0 !important; box-shadow:none !important; background:transparent !important; gap:14px !important; }
.wb-examples button { font-size:13px !important; text-align:left !important; border-radius:8px !important; }
.wb-examples .gallery { gap:6px !important; }
.wb-chips .wrap { gap:6px !important; }
.wb-chips .wrap label { border-radius:999px !important; padding:5px 12px !important; font-size:13px !important; }
.wb-card { background:var(--wb-surface); border:1px solid var(--wb-line); border-radius:12px; padding:18px; display:grid; gap:12px; align-content:start; color:var(--wb-text); }
.wb-head { display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
.wb-head .wb-h { margin-right:auto; }
.wb-tag, .wb-badge { font-size:12px; font-weight:600; padding:2px 9px; border-radius:6px; white-space:nowrap; }
.wb-tag { background:var(--wb-green-soft); color:var(--wb-primary); }
.wb-badge.pending, .wb-badge.warn { background:var(--wb-amber-soft); color:var(--wb-amber); }
.wb-badge.info { background:var(--wb-blue-soft); color:var(--wb-accent); }
.wb-badge.error { background:var(--wb-red-soft); color:var(--wb-red); }
.wb-badge.ok { background:var(--wb-green-soft); color:var(--wb-primary); }
.wb-meta { font-size:13px; color:var(--wb-muted); margin:-4px 0 0; }
.wb-rewrite { font-size:13px; color:var(--wb-muted); margin:0; padding:8px 10px; border-radius:8px; background:var(--wb-bg); }
.wb-points { margin:0; padding-left:20px; display:grid; gap:9px; font-size:15px; line-height:1.55; }
.wb-points li::marker { color:var(--wb-primary); }
.wb-hist { font-size:11px; font-weight:600; letter-spacing:.04em; text-transform:uppercase; color:var(--wb-amber); margin-right:6px; }
a.wb-cite, span.wb-cite { font-size:11px; font-weight:600; color:var(--wb-accent) !important; background:var(--wb-blue-soft); border-radius:5px; padding:1px 6px; margin-left:4px; text-decoration:none !important; white-space:nowrap; }
a.wb-cite:hover { text-decoration:underline !important; }
.wb-message p { margin:0 0 8px; font-size:15px; line-height:1.55; }
.wb-foot { font-size:12.5px; color:var(--wb-muted); margin:0; }
.wb-empty { color:var(--wb-muted); font-size:14px; margin:0; }
.wb-steps { list-style:none; margin:0; padding:0; display:grid; gap:8px; font-size:14px; }
.wb-steps li { display:flex; gap:10px; align-items:center; color:var(--wb-muted); }
.wb-steps li.done { color:var(--wb-text); }
.wb-steps li::before { content:""; width:14px; height:14px; border-radius:50%; flex:none; border:2px solid var(--wb-line); }
.wb-steps li.done::before { background:var(--wb-primary); border-color:var(--wb-primary); }
.wb-steps li.now::before { border-color:var(--wb-primary); border-right-color:transparent; animation:wb-spin .8s linear infinite; }
@keyframes wb-spin { to { transform:rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .wb-steps li.now::before { animation:none; } }
.wb-srcs { display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:12px; }
.wb-src { border:1px solid var(--wb-line); border-radius:10px; padding:14px; display:grid; gap:8px; align-content:start; font-size:13.5px; background:var(--wb-surface); color:var(--wb-text); min-width:0; }
.wb-src-top { display:flex; justify-content:space-between; gap:8px; color:var(--wb-muted); font-size:12.5px; align-items:center; }
.wb-src-top .wb-cite { margin:0; }
.wb-src-title { font-weight:600; margin:0; }
.wb-src-sub { color:var(--wb-muted); font-size:12.5px; margin:0; }
.wb-snippet { margin:0; padding:8px 10px; border-radius:8px; background:var(--wb-bg); font-size:13px; line-height:1.5; overflow-wrap:anywhere; }
.wb-snippet mark, .wb-full mark { background:var(--wb-mark); color:inherit; border-radius:3px; padding:0 2px; }
.wb-src details summary { cursor:pointer; color:var(--wb-muted); font-size:12.5px; }
.wb-full { margin-top:6px; max-height:260px; overflow:auto; font-size:12.5px; line-height:1.5; white-space:pre-wrap; overflow-wrap:anywhere; }
.wb-ocr { font-size:12px; color:var(--wb-amber); margin:0; }
a.wb-open { color:var(--wb-accent) !important; font-weight:600; font-size:13px; text-decoration:none !important; }
a.wb-open:hover { text-decoration:underline !important; }
.wb-compare { display:grid; grid-template-columns:1fr; gap:12px; align-items:start; }
.wb-group-h { font-size:13px; font-weight:600; color:var(--wb-muted); margin:6px 0 0; }
"""

BOLT = ('<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">'
        '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z" fill="#FFFFFF"/></svg>')


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def nice_date(value: str | None) -> str:
    try:
        return date.fromisoformat(value).strftime('%-d %b %Y')
    except (TypeError, ValueError):
        return value or 'unavailable'


# ---- HTML pieces -------------------------------------------------------------------------------------
def topbar_html(ready: bool, jurisdictions: int, pdfs: int) -> str:
    status = '<span class="wb-pill ok">Index ready</span>' if ready else '<span class="wb-pill bad">Index not ready</span>'
    return (f'<div class="wb-top"><div class="wb-brand"><span class="wb-logo">{BOLT}</span>EV Policy Assistant</div>'
            f'<div class="wb-pills">{status}<span class="wb-pill">{jurisdictions} jurisdictions · {pdfs} PDFs</span>'
            '<span class="wb-pill">Source review pending</span></div></div>')


def empty_answer_html(message: str) -> str:
    return (f'<div class="wb-card"><div class="wb-head"><p class="wb-h">Answer</p></div>'
            f'<p class="wb-empty">{esc(message)}</p></div>')


def empty_sources_html() -> str:
    return ('<div class="wb-card"><div class="wb-head"><p class="wb-h">Sources</p></div>'
            '<p class="wb-empty">Each answer point links to the PDF page it came from. The cited pages appear here, '
            'with the quoted figures highlighted.</p></div>')


def progress_html(steps: list[str], title: str = 'Answer') -> str:
    items = ''.join(f'<li class="{"now" if i == len(steps) - 1 else "done"}">{esc(step)}</li>'
                    for i, step in enumerate(steps))
    return (f'<div class="wb-card" aria-live="polite"><div class="wb-head"><p class="wb-h">{esc(title)}</p></div>'
            f'<ul class="wb-steps">{items}</ul></div>')


def _status_badge(result: dict) -> str:
    status = result['status']
    if status in STATUS_LABELS:
        label, kind = STATUS_LABELS[status]
    else:
        label, kind = "Couldn't answer", 'error'
    if status == 'document_answer':
        return '<span class="wb-badge pending">Review pending</span>'
    return f'<span class="wb-badge {kind}">{esc(label)}</span>'


def _points_html(result: dict) -> str:
    by_id = {source['source_id']: source for source in result['sources']}
    items = []
    for point in result['points']:
        ids = list(dict.fromkeys(citation['source_id'] for citation in point['citations']))
        chips = ''.join(
            f'<a class="wb-cite" href="{esc(by_id[sid]["official_url"])}" target="_blank" rel="noopener" '
            f'title="{esc(by_id[sid]["document_title"])}, PDF page {by_id[sid]["pdf_page"]}">{esc(sid)}</a>'
            for sid in ids if sid in by_id)
        hist = '<span class="wb-hist">Historical</span>' if point.get('historical') else ''
        items.append(f'<li>{hist}{esc(point["text"])}{chips}</li>')
    return f'<ul class="wb-points">{"".join(items)}</ul>'


def _message_html(result: dict) -> str:
    paragraphs = [part.strip() for part in result['answer'].split('\n\n') if part.strip()]
    # The header lines repeat the cutoff and review notice already shown in the card.
    paragraphs = [p for p in paragraphs if 'source cutoff:' not in p and not p.startswith('Prototype source review')]
    body = ''.join(f'<p>{esc(p)}</p>' for p in paragraphs) or f'<p>{esc(result["answer"])}</p>'
    if result.get('retryable'):
        body += '<p class="wb-foot">This is temporary. Try again in a moment.</p>'
    return f'<div class="wb-message">{body}</div>'


def result_card(result: dict, title: str = 'Answer', compact: bool = False) -> str:
    jurisdiction = result.get('jurisdiction')
    tag = f'<span class="wb-tag">{esc(jurisdiction)}</span>' if jurisdiction else ''
    parts = [f'<div class="wb-head"><p class="wb-h">{esc(title)}</p>{tag}{_status_badge(result)}</div>']
    if result['status'] == 'document_answer':
        parts.append(f'<p class="wb-meta">Source cutoff {esc(nice_date(result.get("verification_cutoff")))} · '
                     'Current availability and eligibility not verified</p>')
    if result.get('rewritten_question'):
        parts.append(f'<p class="wb-rewrite">Interpreted as: “{esc(result["rewritten_question"])}”</p>')
    parts.append(_points_html(result) if result['status'] == 'document_answer' else _message_html(result))
    timings = result.get('timings') or {}
    retrieval = result.get('retrieval') or {}
    if not compact and result['status'] == 'document_answer' and timings.get('total_s'):
        left_out = len(retrieval.get('left_out_page_ids') or [])
        note = (f' {left_out} lower-priority page{"s" if left_out != 1 else ""} left out to fit the request limit.'
                if left_out else '')
        parts.append(f'<p class="wb-foot">Answered in {timings["total_s"]:.1f} s from '
                     f'{retrieval.get("context_pages", "?")} pages.{note}</p>')
    return f'<div class="wb-card">{"".join(parts)}</div>'


def _source_card(source: dict, points: list[dict]) -> str:
    citing = [point for point in points if any(c['source_id'] == source['source_id'] for c in point['citations'])]
    excerpt = next((c['source_excerpt'] for point in citing for c in point['citations']
                    if c['source_id'] == source['source_id']), '')
    marked = highlight(excerpt, [point['text'] for point in citing])
    role = source.get('context_role', '')
    role_note = ' · historical provision' if role == 'historical_only' else ''
    ocr = (f'<p class="wb-ocr">{esc(source["text_derivation"])}</p>' if source.get('text_derivation') else '')
    return (f'<article class="wb-src"><div class="wb-src-top"><span class="wb-cite">{esc(source["source_id"])}</span>'
            f'<span>PDF page {esc(source["pdf_page"])}</span></div>'
            f'<p class="wb-src-title">{esc(source["document_title"])}</p>'
            f'<p class="wb-src-sub">Dated {esc(nice_date(source.get("document_date")))}{role_note}</p>'
            f'<p class="wb-snippet">{marked["snippet"]}</p>'
            f'<details><summary>Show the full excerpt</summary><div class="wb-full">{marked["full"]}</div></details>'
            f'{ocr}<a class="wb-open" href="{esc(source["official_url"])}" target="_blank" rel="noopener">'
            f'Open PDF page {esc(source["pdf_page"])} ↗</a></article>')


def sources_html(result: dict) -> str:
    if not result.get('sources'):
        return ('<div class="wb-card"><div class="wb-head"><p class="wb-h">Sources</p></div>'
                '<p class="wb-empty">No sources cited.</p></div>')
    cards = ''.join(_source_card(source, result['points']) for source in result['sources'])
    count = len(result['sources'])
    return (f'<div class="wb-card"><div class="wb-head"><p class="wb-h">Sources</p>'
            f'<span class="wb-meta" style="margin:0">{count} cited</span></div><div class="wb-srcs">{cards}</div></div>')


def compare_html(results: list[dict], pending: list[str] | None = None) -> str:
    cards = ''.join(result_card(result, title=result.get('jurisdiction') or 'Answer', compact=True)
                    .replace('<span class="wb-tag">', '<span hidden class="wb-tag">', 1) for result in results)
    cards += ''.join(empty_answer_html(f'{name}: waiting…') for name in (pending or []))
    return f'<div class="wb-compare">{cards}</div>'


def compare_sources_html(results: list[dict]) -> str:
    groups = []
    for result in results:
        if result.get('sources'):
            cards = ''.join(_source_card(source, result['points']) for source in result['sources'])
            groups.append(f'<p class="wb-group-h">{esc(result["jurisdiction"])}</p><div class="wb-srcs">{cards}</div>')
    if not groups:
        return sources_html({'sources': []})
    return f'<div class="wb-card"><div class="wb-head"><p class="wb-h">Sources</p></div>{"".join(groups)}</div>'


def footer_html(cutoff: str | None) -> str:
    return ('<p class="wb-foot">Answers describe the supplied government PDFs (source cutoff '
            f'{esc(nice_date(cutoff))}). Source review is pending, and current availability and personal eligibility '
            'are not verified. Your question and the relevant excerpts are sent to Groq to write the answer; '
            'embeddings and search run locally.</p>')


def theme():
    primary = gr.themes.Color(c50='#E8F5F0', c100='#C9EBDD', c200='#9ED9C2', c300='#6CC3A3', c400='#36A884',
                              c500='#0E8C6B', c600='#0A7A5E', c700='#08644D', c800='#064F3D', c900='#053F31',
                              c950='#032A21', name='charge')
    return gr.themes.Soft(primary_hue=primary, neutral_hue='slate', radius_size='lg',
                          font=[gr.themes.GoogleFont('Inter'), 'system-ui', 'sans-serif'],
                          font_mono=[gr.themes.GoogleFont('JetBrains Mono'), 'ui-monospace', 'monospace']).set(
        body_background_fill='#F2F4F7', body_background_fill_dark='#0D131A',
        block_background_fill='#FFFFFF', block_background_fill_dark='#151D27',
        block_border_color='#E3E7EC', block_border_color_dark='#243041',
        button_primary_background_fill='#0A7A5E', button_primary_background_fill_hover='#08644D',
        button_primary_background_fill_dark='#3FBF96', button_primary_background_fill_hover_dark='#5ED0AA',
        button_primary_text_color='#FFFFFF', button_primary_text_color_dark='#08121A',
        block_title_background_fill='transparent', block_title_background_fill_dark='transparent',
        block_title_text_color='#64707F', block_title_text_color_dark='#93A0B2', block_title_padding='0',
        block_title_text_weight='600', block_label_background_fill='transparent',
        block_label_background_fill_dark='transparent', block_label_text_color='#64707F',
        block_label_text_color_dark='#93A0B2')


# ---- app -------------------------------------------------------------------------------------------------
def build_app(assistant: PolicyAssistant, startup: dict) -> gr.Blocks:
    choices = assistant.choices
    ready = startup['status'] == 'ready'
    pdf_count = len({page.metadata['source_id'] for page in assistant.corpus.pages.values()}) if assistant.corpus else 0
    cutoff = assistant.corpus.cutoff if assistant.corpus else None
    first_message = ('Choose a jurisdiction and ask about one vehicle category or benefit.' if ready
                     else startup['answer'])

    def on_mode(mode):
        compare = mode == MODE_COMPARE
        return (gr.update(visible=not compare), gr.update(visible=compare), gr.update(visible=False, value=False),
                gr.update(placeholder=('Ask once and it runs for each selected jurisdiction, for example: What '
                                       'two-wheeler purchase incentive is offered?') if compare else
                          'Ask about one vehicle category and benefit, for example: What road tax exemption applies to e-cars?'))

    def on_ask(mode, jurisdiction, compare_selection, question, follow, history):
        if mode == MODE_COMPARE:
            selection = list(compare_selection or [])
            steps = []
            for kind, payload in assistant.compare_steps(selection, question):
                if kind == 'progress':
                    steps.append(payload)
                    yield progress_html(steps, 'Comparing'), gr.update(), None, gr.update(visible=False, value=False)
                elif kind == 'partial':
                    done = {result['jurisdiction'] for result in payload}
                    waiting = [name for name in selection if name not in done]
                    yield compare_html(payload, waiting), compare_sources_html(payload), None, gr.update()
                else:
                    yield compare_html(payload), compare_sources_html(payload), None, gr.update(visible=False, value=False)
            return
        follow_up = None
        if follow and history and assistant.corpus and canonical_jurisdiction(
                assistant.corpus.rules, jurisdiction) == history.get('jurisdiction'):
            follow_up = history
        steps = ['Checking the question']
        yield progress_html(steps), empty_sources_html(), history, gr.update()
        for kind, payload in assistant.ask_steps(jurisdiction, question, follow_up):
            if kind == 'progress':
                steps.append(payload)
                yield progress_html(steps), gr.update(), history, gr.update()
                continue
            result = payload
            answered = result['status'] == 'document_answer'
            new_history = ({'jurisdiction': result['jurisdiction'],
                            'question': result.get('rewritten_question') or question,
                            'points': [{'text': point['text']} for point in result['points']]}
                           if answered else history)
            yield (result_card(result), sources_html(result), new_history,
                   gr.update(visible=new_history is not None, value=False))

    def on_clear():
        return ('', empty_answer_html(first_message), empty_sources_html(), None, gr.update(visible=False, value=False),
                gr.update(value=[]))

    with gr.Blocks(theme=theme(), css=CSS, head=HEAD, title='EV Policy Assistant', analytics_enabled=False,
                   fill_width=False) as demo:
        history = gr.State(None)
        gr.HTML(topbar_html(ready, len(choices), pdf_count))
        with gr.Row(equal_height=False):
            with gr.Column(scale=5, min_width=300, elem_classes="wb-ask"):
                gr.HTML('<p class="wb-h">Ask a question</p>')
                mode = gr.Radio([MODE_ONE, MODE_COMPARE], value=MODE_ONE, show_label=False, container=False,
                                elem_classes='wb-chips', elem_id='mode')
                jurisdiction = gr.Radio(choices, value='Maharashtra' if 'Maharashtra' in choices else None,
                                        label='Jurisdiction', elem_classes='wb-chips', elem_id='jurisdiction')
                compare = gr.CheckboxGroup(choices, label=f'Jurisdictions to compare (2 to {MAX_COMPARE})',
                                           visible=False, elem_classes='wb-chips', elem_id='compare')
                question = gr.Textbox(label='Question', lines=3, max_lines=8, elem_id='question',
                                      placeholder='Ask about one vehicle category and benefit, for example: '
                                                  'What road tax exemption applies to e-cars?')
                follow = gr.Checkbox(label='Follow up on the last answer', value=False, visible=False, elem_id='follow')
                with gr.Row():
                    ask_button = gr.Button('Ask', variant='primary', elem_id='ask')
                    clear_button = gr.Button('Clear', variant='secondary', elem_id='clear')
                examples = [example for example in EXAMPLES if example[0] in choices]
                example_list = gr.Dataset(components=[gr.Textbox(visible=False)], samples=[[q] for _, _, q in examples],
                                          sample_labels=[f'{j} · {label}' for j, label, _ in examples], type='index',
                                          layout='gallery', label='Try an example', samples_per_page=9,
                                          elem_classes='wb-examples', visible=bool(examples))
            with gr.Column(scale=7, min_width=300):
                answer = gr.HTML(empty_answer_html(first_message), elem_id='answer')
                sources = gr.HTML(empty_sources_html(), elem_id='sources')
        gr.HTML(footer_html(cutoff))

        def on_example(index):
            name, _, text = examples[index]
            return MODE_ONE, gr.update(value=name, visible=True), gr.update(visible=False), text

        example_list.click(on_example, example_list, [mode, jurisdiction, compare, question], queue=False, api_name=False)
        mode.change(on_mode, mode, [jurisdiction, compare, follow, question], queue=False)
        inputs = [mode, jurisdiction, compare, question, follow, history]
        outputs = [answer, sources, history, follow]
        ask_button.click(on_ask, inputs, outputs, api_name='answer_policy', concurrency_limit=1)
        question.submit(on_ask, inputs, outputs, api_name=False, concurrency_limit=1)
        clear_button.click(on_clear, None, [question, answer, sources, history, follow, compare], queue=False,
                           api_name=False)
    demo.queue(max_size=16, default_concurrency_limit=1, api_open=False)
    return demo


def warm_up(assistant: PolicyAssistant) -> None:
    """Load the embedding and reranker models before the first visitor arrives."""
    if not assistant.index_ready:
        return
    try:
        assistant.retriever.search('two-wheeler purchase incentive', assistant.choices[0])
    except Exception as error:  # the first question will report it properly
        print('Model warm-up failed:', type(error).__name__)


def launch(host: str = '127.0.0.1', port: int = 7860, build_if_missing: bool = False, assistant=None) -> None:
    assistant = assistant or PolicyAssistant()
    startup = assistant.start(build_if_missing=build_if_missing)
    print(startup['answer'])
    if startup['status'] != 'ready':
        print(json.dumps(startup['diagnostics']))
    warm_up(assistant)
    build_app(assistant, startup).launch(server_name=host, server_port=port, share=False, show_error=False,
                                         show_api=False)
