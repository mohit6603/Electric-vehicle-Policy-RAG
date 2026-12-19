"""Run the evaluation set against several retrieval setups and write evaluation/RESULTS.md.

Retrieval metrics need no API key. Answer metrics call Groq once per case (plus once more with --judge).
"""
from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

from ..config import ANSWER_ALLOWANCE_TOKENS, BASELINE_RETRIEVAL, RetrievalConfig, Settings
from .dataset import load_cases
from .metrics import answer_case_metrics, retrieval_case_metrics, summarize_answers, summarize_retrieval

# The first six compare search methods with no token budget; the budget-* setups use the default search
# (hybrid, k=2, re-ranked) with different evidence budgets. 'default' is what the app runs.
CONFIGS = {
    'baseline': BASELINE_RETRIEVAL,
    'dense-k4': RetrievalConfig(mode='dense', seed_k=4, rerank=False, max_context_tokens=None),
    'hybrid-k4': RetrievalConfig(mode='hybrid', seed_k=4, rerank=False, max_context_tokens=None),
    'hybrid-rerank-k4': RetrievalConfig(mode='hybrid', seed_k=4, rerank=True, max_context_tokens=None),
    'hybrid-rerank-k4-no-required': RetrievalConfig(mode='hybrid', seed_k=4, rerank=True, include_required_pages=False,
                                                    max_context_tokens=None),
    'hybrid-rerank-k2': RetrievalConfig(mode='hybrid', seed_k=2, rerank=True, max_context_tokens=None),
    'budget-5000': RetrievalConfig(max_context_tokens=5000),
    'budget-5300': RetrievalConfig(max_context_tokens=5300),
    'budget-5600': RetrievalConfig(max_context_tokens=5600),
    'default': RetrievalConfig(),
    'budget-6200': RetrievalConfig(max_context_tokens=6200),
}
DEFAULT_RETRIEVAL_CONFIGS = list(CONFIGS)
DEFAULT_ANSWER_CONFIGS = ['baseline', 'default']
RETRY_STATUSES = ('rate_limited', 'model_unavailable', 'model_timeout')


def add_arguments(parser) -> None:
    parser.add_argument('--cases', default='evaluation/dev_cases.json')
    parser.add_argument('--retrieval-only', action='store_true', help='Skip answer generation (no Groq calls).')
    parser.add_argument('--configs', default=','.join(DEFAULT_RETRIEVAL_CONFIGS),
                        help='Retrieval setups to compare: ' + ', '.join(CONFIGS))
    parser.add_argument('--answer-configs', default=','.join(DEFAULT_ANSWER_CONFIGS))
    parser.add_argument('--limit', type=int, help='Only the first N cases (quick runs).')
    parser.add_argument('--only', help='Comma-separated case IDs.')
    parser.add_argument('--judge', action='store_true', help='Also grade each answer point with an LLM judge.')
    parser.add_argument('--pause', type=float, default=2.0, help='Minimum seconds between Groq calls.')
    parser.add_argument('--tpm', type=int, default=8000,
                        help="Your Groq tokens-per-minute limit; calls are paced to stay under it (default 8000).")
    parser.add_argument('--out', default='evaluation/results')
    parser.add_argument('--no-markdown', action='store_true', help='Do not rewrite evaluation/RESULTS.md.')


def _select(cases, args):
    if args.only:
        wanted = set(args.only.split(','))
        cases = [case for case in cases if case.id in wanted]
    return cases[:args.limit] if args.limit else cases


def _case_dict(case) -> dict:
    return {'id': case.id, 'jurisdiction': case.jurisdiction, 'question': case.question,
            'expected_status': case.expected_status, 'answerable': case.answerable,
            'answer_pages': list(case.answer_pages), 'support_pages': list(case.support_pages)}


def _cached_search(retriever, cache: dict):
    """Setups that share a search method share its results; only the evidence assembly differs.
    The deepest ranking is kept and sliced, since a shorter ranking is always its prefix."""
    config, search = retriever.config, retriever.search
    depth = max(10, config.seed_k)

    def cached(question, jurisdiction, k=None):
        key = (config.mode, config.rerank, config.candidate_k, config.rrf_k, question, jurisdiction)
        if key not in cache or len(cache[key][0]) < depth:
            started = time.perf_counter()
            cache[key] = (search(question, jurisdiction, depth), time.perf_counter() - started)
        return cache[key][0][:k or config.seed_k]
    retriever.search = cached
    return retriever


def run_retrieval(assistant, cases, config_names) -> dict:
    from ..answer import build_prompt
    from ..answer import prompt_tokens as count_prompt
    from ..retrieval import Retriever
    output, cache = {}, {}
    limit = assistant.settings.max_request_tokens
    for name in config_names:
        config = CONFIGS[name]
        retriever = _cached_search(Retriever(
            assistant.corpus, assistant.store, config, keyword_index=assistant.retriever.keyword_index,
            reranker=assistant.reranker, count_tokens=assistant.count_tokens), cache)
        rows, search_seconds = [], 0.0
        for case in cases:
            if not case.answerable:
                continue
            ranked = retriever.search(case.question, case.jurisdiction, k=10)
            search_seconds += cache[(config.mode, config.rerank, config.candidate_k, config.rrf_k, case.question,
                                     case.jurisdiction)][1]
            retrieval = retriever.retrieve(case.jurisdiction, case.question)
            docs = retrieval.get('context_docs', [])
            prompt, fits = None, retrieval['status'] == 'retrieved'
            if fits:
                prompt = count_prompt(build_prompt(assistant.corpus, retrieval, case.question)[0], assistant.count_tokens)
                fits = prompt + ANSWER_ALLOWANCE_TOKENS <= limit
            metrics = retrieval_case_metrics(case, [doc.metadata['page_id'] for doc in ranked],
                                             [doc.metadata['page_id'] for doc in docs],
                                             sum(len(doc.page_content) for doc in docs), retrieval['status'],
                                             prompt_tokens=prompt, fits=fits,
                                             left_out=len(retrieval.get('left_out_pages', [])))
            rows.append({'case': case.id, **metrics, 'top_pages': list(dict.fromkeys(
                doc.metadata['page_id'] for doc in ranked))[:5]})
        summary = summarize_retrieval(rows)
        summary['seconds_per_query'] = round(search_seconds / max(1, len(rows)), 3)
        output[name] = {'config': config.label(), 'summary': summary, 'rows': rows}
        print(f'{name:30} hit@1 {summary["hit@1"]:.3f}  context recall {summary["context_gold_recall"]:.3f}  '
              f'fits {summary["fits_rate"]:.3f}  refused {summary["context_limit_cases"]}  '
              f'max prompt {summary["max_prompt_tokens"]}')
    return output


def _ask_with_retry(assistant, case, pause: float) -> dict:
    delay = 30
    for attempt in range(5):
        result = assistant.ask(case.jurisdiction, case.question)
        if result['status'] not in RETRY_STATUSES or attempt == 4:
            return result
        print(f'  {case.id}: {result["status"]}, waiting {delay}s')
        time.sleep(delay)
        delay = min(delay * 2, 240)
    return result


def _trim(result: dict) -> dict:
    keep = ('status', 'answer', 'points', 'jurisdiction', 'usage', 'timings', 'reason', 'retrieval', 'diagnostics')
    trimmed = {key: result.get(key) for key in keep}
    trimmed['sources'] = [{k: s[k] for k in ('source_id', 'page_id', 'pdf_page', 'document_title')}
                          for s in result.get('sources', [])]
    return trimmed


def _paced_sleep(usage: dict, pause: float, tpm: int) -> None:
    """Wait long enough that the tokens just used stay under the tokens-per-minute limit."""
    tokens = (usage or {}).get('total_tokens') or sum((usage or {}).get(k, 0) or 0
                                                       for k in ('prompt_tokens', 'completion_tokens'))
    time.sleep(max(pause, tokens / max(tpm, 1) * 60))


def run_answers(base_assistant, cases, config_names, judge: bool, pause: float, tpm: int) -> dict:
    from ..answer import groq_chat_model
    from ..assistant import PolicyAssistant
    from ..telemetry import estimate_cost
    from .judge import judge_answer
    output = {}
    for name in config_names:
        settings = base_assistant.settings.with_retrieval(CONFIGS[name])
        assistant = PolicyAssistant(settings, embeddings=base_assistant.embeddings, reranker=base_assistant.reranker)
        assert assistant.start()['status'] == 'ready'
        judge_llm = groq_chat_model(settings, max_tokens=1500, reasoning_effort='low') if judge else None
        prices = (settings.price_input_per_million, settings.price_output_per_million)
        rows = []
        for number, case in enumerate(cases, 1):
            result = _ask_with_retry(assistant, case, pause)
            row = {'case': _case_dict(case), 'result': _trim(result), 'metrics': answer_case_metrics(case, result),
                   'cost_usd': estimate_cost(result.get('usage') or {}, *prices)}
            _paced_sleep(result.get('usage'), pause, tpm)
            if judge and result['status'] == 'document_answer':
                try:
                    row['judge'] = judge_answer(judge_llm, case.question, result)
                    _paced_sleep(row['judge'].get('usage'), pause, tpm)
                except Exception as error:  # a failed grade is recorded, not fatal
                    row['judge_error'] = type(error).__name__
                    time.sleep(30)
            rows.append(row)
            print(f'  [{name}] {number}/{len(cases)} {case.id}: {result["status"]}', flush=True)
        summary = summarize_answers(rows)
        costs = [row['cost_usd'] for row in rows if row['cost_usd'] is not None and row['result'].get('usage')]
        summary['mean_cost_usd'] = round(sum(costs) / len(costs), 6) if costs else None
        output[name] = {'config': CONFIGS[name].label(), 'summary': summary, 'rows': rows}
    return output


def _pct(value) -> str:
    return '–' if value is None else f'{value * 100:.1f}%'


def _num(value, digits=0) -> str:
    return '–' if value is None else f'{value:,.{digits}f}'


def write_markdown(path: Path, report: dict) -> None:
    lines = ['# Evaluation results', '',
             f'Run {report["run_at_utc"][:16].replace("T", " ")} UTC on {report["cases"]["total"]} cases '
             f'({report["cases"]["answerable"]} answerable, {report["cases"]["negative"]} that should be refused). '
             f'{report["labelling"]}', '',
             f'Embeddings: `{report["embedding_model"]}`. Reranker: `{report["reranker_model"]}`. '
             f'Answer model: `{report["answer_model"]}`.', '']
    retrieval = report.get('retrieval') or {}
    if retrieval:
        lines += ['## Retrieval', '',
                  'Search metrics use the top 10 chunks; "answer page" is the page that prints the fact asked about. '
                  'Context recall counts the labelled answer and supporting pages included in the evidence sent to the model.', '',
                  '| Setup | Hit@1 | Hit@3 | Hit@5 | MRR@10 | Context recall | Mean context chars | Search time |',
                  '|---|---|---|---|---|---|---|---|']
        for name, item in retrieval.items():
            s = item['summary']
            lines.append(f'| {name} (`{item["config"]}`) | {_pct(s["hit@1"])} | {_pct(s["hit@3"])} | {_pct(s["hit@5"])} | '
                         f'{_num(s["mrr@10"], 3)} | {_pct(s["context_gold_recall"])} | {_num(s["mean_context_chars"])} | '
                         f'{_num(s["seconds_per_query"], 2)} s |')
        lines += ['', '## Request size', '',
                  f'Prompt tokens are counted with the {report.get("token_count_method", "?")}. A request fits when the '
                  f'prompt plus a {report.get("answer_allowance_tokens", "?"):,}-token answer allowance is at most '
                  f'{report.get("max_request_tokens", "?"):,} (Groq free plan). "Refused" means the best match and the '
                  'pages it requires exceed the budget, so the app asks for a narrower question instead of cutting them. '
                  '"Evidence reaching the model" counts labelled pages only in requests that fit.', '',
                  '| Setup | Requests that fit | Refused | Evidence reaching the model | Mean prompt tokens | '
                  'Max prompt tokens | Pages left out |',
                  '|---|---|---|---|---|---|---|']
        for name, item in retrieval.items():
            s = item['summary']
            lines.append(f'| {name} | {_pct(s.get("fits_rate"))} | {s.get("context_limit_cases", 0)} | '
                         f'{_pct(s.get("delivered_gold_recall"))} | {_num(s.get("mean_prompt_tokens"))} | '
                         f'{_num(s.get("max_prompt_tokens"))} | {_num(s.get("mean_left_out_pages"), 1)} |')
        lines.append('')
    answers = report.get('answers') or {}
    if answers:
        lines += ['## Answers', '',
                  'Fact recall: share of expected facts (regex patterns) present in the answer. Citation precision: '
                  'share of cited pages that are labelled answer or supporting pages. Judge: share of answer points an '
                  'LLM grader marked fully supported by their cited excerpts.', '',
                  '| Setup | Answered | Fact recall | All facts | Cites answer page | Citation precision | Correct refusals | '
                  'Judge supported | p50 latency | p95 latency | Prompt tokens | Cost per answer |',
                  '|---|---|---|---|---|---|---|---|---|---|---|---|']
        for name, item in answers.items():
            s = item['summary']
            cost = '–' if s.get('mean_cost_usd') is None else f'${s["mean_cost_usd"]:.4f}'
            lines.append(f'| {name} | {_pct(s["answer_rate"])} | {_pct(s["fact_recall"])} | {_pct(s["all_facts_rate"])} | '
                         f'{_pct(s["answer_page_cited_rate"])} | {_pct(s["citation_precision"])} | '
                         f'{_pct(s["correct_refusal_rate"])} | {_pct(s["judge_supported_point_rate"])} | '
                         f'{_num(s["p50_latency_s"], 1)} s | {_num(s["p95_latency_s"], 1)} s | {_num(s["mean_prompt_tokens"])} | '
                         f'{cost} |')
        lines.append('')
        for name, item in answers.items():
            lines.append(f'- **{name}** statuses: ' + ', '.join(f'{k} {v}' for k, v in item['summary']['status_counts'].items()))
        lines.append('')
    lines += ['Raw per-case results are in `evaluation/results/`.', '']
    path.write_text('\n'.join(lines), encoding='utf-8')


def main(args) -> int:
    from ..answer import groq_key_available
    from ..assistant import PolicyAssistant
    settings = Settings()
    assistant = PolicyAssistant(settings)
    ready = assistant.start()
    if ready['status'] != 'ready':
        print(ready['answer'])
        return 1
    page_states = {page_id: page.metadata['state'] for page_id, page in assistant.corpus.pages.items()}
    data, cases = load_cases(settings.path(args.cases), page_states)
    cases = _select(cases, args)
    report = {'run_at_utc': datetime.now(UTC).isoformat(), 'cases_file': args.cases,
              'labelling': data.get('labelling', ''),
              'cases': {'total': len(cases), 'answerable': sum(c.answerable for c in cases),
                        'negative': sum(not c.answerable for c in cases)},
              'embedding_model': settings.embedding_model, 'reranker_model': settings.reranker_model,
              'answer_model': settings.answer_model, 'token_count_method': assistant.count_tokens.method,
              'max_request_tokens': settings.max_request_tokens, 'answer_allowance_tokens': ANSWER_ALLOWANCE_TOKENS}
    configs = [name.strip() for name in args.configs.split(',') if name.strip()]
    unknown = [name for name in configs + args.answer_configs.split(',') if name and name not in CONFIGS]
    if unknown:
        print('Unknown setups:', ', '.join(unknown))
        return 1
    print('Retrieval')
    report['retrieval'] = run_retrieval(assistant, cases, configs)
    if not args.retrieval_only:
        if not groq_key_available():
            print('No GROQ_API_KEY in .env: skipping answer metrics. Use --retrieval-only to silence this.')
        else:
            print('Answers')
            report['answers'] = run_answers(assistant, cases, [n for n in args.answer_configs.split(',') if n],
                                            args.judge, args.pause, args.tpm)
    out = settings.path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
    kind = 'retrieval' if 'answers' not in report else 'full'
    (out / f'{stamp}-{kind}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n')
    if not args.limit and not args.only and not args.no_markdown:
        write_markdown(settings.path('evaluation/RESULTS.md'), report)
        print('Wrote evaluation/RESULTS.md')
    return 0
