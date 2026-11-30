"""Command line: ev-rag ingest | build-index | check | ask | serve | eval."""
from __future__ import annotations

import argparse
import json
import os
import sys


def _assistant(args=None):
    from .assistant import PolicyAssistant
    from .config import BASELINE_RETRIEVAL, Settings
    settings = Settings()
    if args is not None and getattr(args, 'baseline', False):
        settings = settings.with_retrieval(BASELINE_RETRIEVAL)
    return PolicyAssistant(settings)


def cmd_ingest(args) -> int:
    from .ingest import run_ingestion
    run_ingestion()
    return 0


def cmd_build_index(args) -> int:
    assistant = _assistant()
    result = assistant.build_index()
    print(result['answer'])
    return 0 if result['status'] == 'ready' else 1


def cmd_check(args) -> int:
    """Open the saved index and load the models without calling Groq."""
    assistant = _assistant()
    result = assistant.start()
    print(result['answer'])
    if result['status'] != 'ready':
        return 1
    hits = assistant.retriever.search('two-wheeler purchase incentive', 'Delhi')
    print('Chunks:', len(assistant.corpus.chunks), '| Jurisdictions:', ', '.join(assistant.choices))
    print('Search check:', hits[0].metadata['page_id'] if hits else 'no hits')
    s = assistant.settings  # loading the counter here also caches the tokenizer (the Docker build runs check)
    print(f'Token counts: {assistant.count_tokens.method} | evidence budget: '
          f'{s.retrieval.max_context_tokens or "none"} tokens | request limit: {s.max_request_tokens} tokens')
    return 0


def cmd_ask(args) -> int:
    assistant = _assistant(args)
    result = assistant.ask(args.jurisdiction, args.question)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    else:
        print(result['answer'])
        if result.get('timings'):
            print('\n' + ', '.join(f'{k} {v:.2f}' for k, v in result['timings'].items()))
    return 0 if result['status'] == 'document_answer' else 2


def cmd_serve(args) -> int:
    from .ui import launch
    launch(host=args.host, port=args.port, build_if_missing=args.build_index_if_missing)
    return 0


def cmd_eval(args) -> int:
    from .evaluation.runner import main as eval_main
    return eval_main(args)


def cmd_team_eval(args) -> int:
    from .evaluation.team import run
    try:
        return run(args.freeze, args.batch)
    except (ValueError, FileNotFoundError, FileExistsError) as error:
        print(error)
        return 1


def main(argv=None) -> int:
    from dotenv import load_dotenv
    load_dotenv('.env', override=False)  # optional EV_RAG_* settings and the Groq key
    os.environ.setdefault('TOKENIZERS_PARALLELISM', 'false')  # silences a harmless fork warning from tokenizers
    parser = argparse.ArgumentParser(prog='ev-rag', description='EV Policy Assistant')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('ingest', help='Rebuild data/processed from the PDFs and OCR files.').set_defaults(func=cmd_ingest)
    commands.add_parser('build-index', help='Embed all chunks into data/chroma.').set_defaults(func=cmd_build_index)
    commands.add_parser('check', help='Open the saved index and models without calling Groq.').set_defaults(func=cmd_check)

    ask = commands.add_parser('ask', help='Ask one question from the terminal.')
    ask.add_argument('question')
    ask.add_argument('-j', '--jurisdiction', required=True)
    ask.add_argument('--json', action='store_true', help='Print the full reply as JSON.')
    ask.add_argument('--baseline', action='store_true', help='Use the original dense k=1 retrieval.')
    ask.set_defaults(func=cmd_ask)

    serve = commands.add_parser('serve', help='Start the web app.')
    serve.add_argument('--host', default='127.0.0.1')
    serve.add_argument('--port', type=int, default=7860)
    serve.add_argument('--build-index-if-missing', action='store_true',
                       help='Build the index on first start (used by the hosted demo).')
    serve.set_defaults(func=cmd_serve)

    evaluate = commands.add_parser('eval', help='Run the evaluation set.')
    from .evaluation.runner import add_arguments
    add_arguments(evaluate)
    evaluate.set_defaults(func=cmd_eval)

    team = commands.add_parser('team-eval', help='Formal team evaluation: freeze cases, then run batch 1 or 2.')
    mode = team.add_mutually_exclusive_group(required=True)
    mode.add_argument('--freeze', action='store_true')
    mode.add_argument('--batch', type=int, choices=(1, 2))
    team.set_defaults(func=cmd_team_eval)

    args = parser.parse_args(argv)
    if getattr(args, 'command', None) == 'serve' and not 1 <= args.port <= 65535:
        parser.error('Use a port between 1 and 65535.')
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
