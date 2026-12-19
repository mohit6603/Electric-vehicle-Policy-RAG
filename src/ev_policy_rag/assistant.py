"""The public entry point: startup, question screening, retrieval, generation and safe failures.

Every outcome, including errors, is returned as a reply dict with the same fields, so the UI and the
evaluation never have to handle exceptions. Diagnostics hold only error types and phases, never raw
exception text, prompts or keys.
"""
from __future__ import annotations

import math
import re
import time
from collections.abc import Callable, Iterator

from .answer import TOO_LARGE, Answerer, MissingKeyError, groq_chat_model, groq_key_available
from .config import Settings
from .corpus import Corpus
from .embeddings import EmbeddingError, FastEmbedEmbeddings
from .followup import rewrite_followup
from .guards import guard_before_answer
from .index import IndexStateError, build_index, index_exists, open_index
from .retrieval import Reranker, Retriever
from .routing import canonical_jurisdiction, focus_question, route_question, screen_question
from .telemetry import RequestLog, Timer
from .tokens import TokenCounter

MAX_QUESTION_CHARS = 2000
MAX_COMPARE = 3
# On a per-minute 429, wait as long as Groq asks (up to this) and retry, instead of failing the question.
MAX_RATE_LIMIT_WAIT_S = 75
RATE_LIMIT_RETRIES = 2

REPLY_FIELDS = ('status', 'answer', 'sources', 'points', 'jurisdiction', 'verification_cutoff',
                'current_entitlement_answers_allowed', 'model', 'usage', 'reason', 'retryable', 'diagnostics')


class PolicyAssistant:
    def __init__(self, settings: Settings | None = None, embeddings=None, llm_factory: Callable | None = None,
                 rewrite_llm_factory: Callable | None = None, reranker: Reranker | None | bool = True,
                 request_log: RequestLog | None = None):
        self.settings = settings or Settings()
        s = self.settings
        self.embeddings = embeddings or FastEmbedEmbeddings(s.embedding_model, s.model_cache_dir)
        self.llm_factory = llm_factory or (lambda: groq_chat_model(s))
        self.rewrite_llm_factory = rewrite_llm_factory or (
            lambda: groq_chat_model(s, model=s.rewrite_model, max_tokens=400, reasoning_effort='low'))
        if reranker is True:
            reranker = Reranker(s.reranker_model, s.model_cache_dir) if s.retrieval.rerank else None
        self.reranker = reranker or None
        self.count_tokens = TokenCounter(s.tokenizer_repo, s.model_cache_dir)
        self.log = request_log or RequestLog(s.log_path, s.log_requests, s.log_questions,
                                             s.price_input_per_million, s.price_output_per_million)
        self.corpus: Corpus | None = None
        self.store = None
        self.retriever: Retriever | None = None
        self.answerer: Answerer | None = None
        self.sources_ready = False
        self.index_ready = False
        self.last_diagnostic: dict = {}

    # ---- replies ----------------------------------------------------------------------------------
    def reply(self, status: str, message: str, jurisdiction: str | None = None, **fields) -> dict:
        result = {'status': status, 'answer': message, 'sources': [], 'points': [], 'jurisdiction': jurisdiction,
                  'verification_cutoff': self.corpus.cutoff if self.corpus else None,
                  'current_entitlement_answers_allowed': False, 'model': self.settings.answer_model,
                  'usage': {}, 'reason': '', 'retryable': False, 'diagnostics': {}}
        result.update(fields)
        return result

    def failure(self, error: Exception, phase: str, jurisdiction: str | None = None) -> dict:
        """Translate an exception into a status and a message that says how to fix it."""
        diagnostic = {'phase': phase, 'error_type': type(error).__name__}
        if error.__cause__ is not None:
            diagnostic['cause_type'] = type(error.__cause__).__name__
        retryable = False
        if phase == 'sources':
            status, message = 'data_error', ('Policy source files or checks are missing or inconsistent. Restore the '
                                             'committed files or run `ev-rag ingest`, then restart.')
            self.sources_ready = False
        elif phase == 'index' or isinstance(error, IndexStateError):
            status, message = 'index_error', ('The saved index is missing or out of date. Run `ev-rag build-index`, '
                                              'then retry. No automatic rebuild was attempted.')
        elif isinstance(error, EmbeddingError):
            status, message = 'embedding_unavailable', ('The embedding model could not be loaded. The first start '
                                                        'downloads it, so check the internet connection and retry.')
            retryable = True
        elif isinstance(error, (TimeoutError, ConnectionError)):
            status, message = 'embedding_unavailable', 'A local model request failed. Retry in a moment.'
            retryable = True
        elif isinstance(error, (ValueError, KeyError, FileNotFoundError)):
            status, message = 'data_error', ('Policy evidence changed or failed validation. Restore the source files '
                                             'or rerun ingestion and the index build, then restart.')
            self.sources_ready = False
        else:
            status, message = 'internal_error', 'The assistant could not complete this request. Retry, and check the logs if it continues.'
        self.index_ready = False
        self.last_diagnostic = diagnostic
        return self.reply(status, message, jurisdiction, retryable=retryable, diagnostics=diagnostic)

    def groq_failure(self, result: dict) -> dict:
        code, kind = result.get('http_status'), result.get('error_type', 'APIError')
        retryable = False
        if code in (401, 403):
            status, message = 'authentication_error', 'Groq rejected the credentials. Check GROQ_API_KEY and model access, then retry.'
        elif code == 429 and result.get('limit_window') == 'day':
            status, message = 'rate_limited', ("Today's Groq allowance for this model is used up. It renews within "
                                               '24 hours; a larger Groq plan raises it.')
        elif code == 429:
            status, message = 'rate_limited', 'Groq usage is currently limited. Wait for the allowance to recover, then retry.'
            retryable = True
        elif code == 413:
            status, message = 'request_too_large', TOO_LARGE
        elif kind == 'APITimeoutError':
            status, message = 'model_timeout', 'Groq did not answer in time. Check the connection and retry.'
            retryable = True
        elif code is None or code >= 500 or code == 408:
            status, message = 'model_unavailable', 'The answer service is unavailable. Check the connection and retry.'
            retryable = True
        else:
            status, message = 'model_error', 'Groq rejected the request. Check the configured model and settings.'
        diagnostic = {'phase': 'generation', 'error_type': kind, 'http_status': code,
                      **{key: result[key] for key in ('limit_window', 'retry_after_s') if key in result}}
        self.last_diagnostic = diagnostic
        return self.reply(status, message, result['jurisdiction'], retryable=retryable, diagnostics=diagnostic,
                          usage=result.get('usage', {}))

    # ---- startup ------------------------------------------------------------------------------------
    def prepare_sources(self) -> dict:
        try:
            self.corpus = Corpus.load(self.settings)
        except Exception as error:
            return self.failure(error, 'sources')
        self.sources_ready = True
        return self.reply('ready', 'Policy sources loaded; review remains pending.')

    def embedding_info(self) -> dict:
        info = getattr(self.embeddings, 'info', None)
        return info() if callable(info) else {'model': type(self.embeddings).__name__}

    def build_index(self, verbose: bool = True) -> dict:
        """Embed the whole corpus. Only ever called explicitly (CLI, or the Space's first start)."""
        if not self.sources_ready:
            ready = self.prepare_sources()
            if ready['status'] != 'ready':
                return ready
        try:
            build_index(self.corpus.chunks, self.embeddings, self.embedding_info(), self.settings.index_dir,
                        self.settings.collection_name, verbose=verbose)
        except EmbeddingError as error:
            return self.failure(error, 'embedding')
        except Exception as error:
            return self.failure(error, 'index')
        return self.reply('ready', 'Index built.')

    def start(self, build_if_missing: bool = False) -> dict:
        """Load sources and open the saved index. Never re-embeds the corpus unless asked to build a missing index."""
        self.last_diagnostic = {}
        self.index_ready = False
        if not self.sources_ready:
            ready = self.prepare_sources()
            if ready['status'] != 'ready':
                return ready
        if build_if_missing and not index_exists(self.settings.index_dir):
            built = self.build_index()
            if built['status'] != 'ready':
                return built
        try:
            self.store = open_index(self.corpus.chunks, self.embeddings, self.embedding_info(),
                                    self.settings.index_dir, self.settings.collection_name)
        except Exception as error:
            return self.failure(error, 'index')
        self.retriever = Retriever(self.corpus, self.store, self.settings.retrieval, reranker=self.reranker,
                                   count_tokens=self.count_tokens)
        self.answerer = Answerer(self.corpus, self.settings, self.llm_factory, self.count_tokens)
        self.index_ready = True
        return self.reply('ready', 'Saved policy index opened. No corpus embedding or Groq call was needed.')

    @property
    def choices(self) -> list[str]:
        return self.corpus.choices if self.corpus else []

    # ---- asking -------------------------------------------------------------------------------------
    def ask(self, selection, question, follow_up: dict | None = None) -> dict:
        """Answer one question; follow_up = {'question', 'points'} of the previous answer, if any."""
        result = None
        for kind, payload in self.ask_steps(selection, question, follow_up):
            if kind == 'result':
                result = payload
        return result

    def ask_steps(self, selection, question, follow_up: dict | None = None) -> Iterator[tuple[str, object]]:
        """Yield ('progress', message) events, then ('result', reply). Used by the UI to show progress."""
        timer = Timer()
        original_question = question
        reply = yield from self._ask(selection, question, follow_up, timer)
        reply.setdefault('timings', {})
        reply['timings'] = {**timer.phases, 'total_s': timer.total()}
        self.log.write(self.log.entry(reply, original_question if isinstance(original_question, str) else '', timer,
                                      follow_up=bool(follow_up), rewritten=bool(reply.get('rewritten_question'))))
        yield 'result', reply

    def _ask(self, selection, question, follow_up, timer: Timer):
        self.last_diagnostic = {}
        if not isinstance(question, str) or not question.strip() or not re.search(r'\w', question):
            return self.reply('clarification_required', 'Enter a specific EV policy question and choose one jurisdiction.')
        if len(question) > MAX_QUESTION_CHARS:
            return self.reply('clarification_required', 'Shorten the question to 2,000 characters or fewer and ask '
                              'about one benefit at a time.')
        if not self.sources_ready:
            ready = self.prepare_sources()
            if ready['status'] != 'ready':
                return ready
        rewritten = None
        try:
            with timer.phase('route_s'):
                jurisdiction = canonical_jurisdiction(self.corpus.rules, selection)
                if follow_up and follow_up.get('question') and jurisdiction in self.corpus.choices:
                    yield 'progress', 'Reading your follow-up against the last answer'
                    try:
                        with timer.phase('rewrite_s'):
                            rewritten = rewrite_followup(self.rewrite_llm_factory(), jurisdiction, follow_up['question'],
                                                         [point['text'] for point in follow_up.get('points', [])], question)
                    except MissingKeyError:
                        return self.reply('configuration_error', 'Add GROQ_API_KEY to the local .env file, then retry.',
                                          jurisdiction)
                    except Exception:
                        return self.reply('clarification_required', 'The follow-up could not be interpreted. Ask it '
                                          'as a complete question.', jurisdiction, reason='followup_rewrite_failed')
                    question = rewritten
                route = route_question(self.corpus.rules, self.corpus.choices, selection, question)
                jurisdiction = route['jurisdiction']
                if route['status'] != 'ready':
                    return self.reply(route['status'], route['message'], jurisdiction, rewritten_question=rewritten)
                screened = screen_question(question)
                if screened:
                    status, message, reason = screened
                    return self.reply(status, message, jurisdiction, reason=reason, rewritten_question=rewritten)
                guard = guard_before_answer(self.corpus.rules, jurisdiction, question)
                if guard:
                    return self.reply('not_established', guard['message'], jurisdiction, reason=guard['id'],
                                      rewritten_question=rewritten)
        except Exception as error:
            return self.failure(error, 'sources')
        if not groq_key_available():
            return self.reply('configuration_error', 'Add GROQ_API_KEY to the local .env file, then retry.', jurisdiction)
        if not self.index_ready:
            ready = self.start()
            if ready['status'] != 'ready':
                ready['jurisdiction'] = jurisdiction
                return ready
        try:
            yield 'progress', f'Searching the {jurisdiction} documents'
            with timer.phase('retrieval_s'):
                retrieval = self.retriever.retrieve(selection, question)
            context_pages = list(dict.fromkeys(doc.metadata['page_id'] for doc in retrieval.get('context_docs', [])))
            retrieval_info = {'mode': self.settings.retrieval.label(),
                              'seed_page_ids': retrieval.get('seed_page_ids', []),
                              'seed_chunk_ids': retrieval.get('seed_chunk_ids', []),
                              'context_page_ids': context_pages,
                              'context_pages': len(context_pages),
                              'context_chars': sum(len(doc.page_content) for doc in retrieval.get('context_docs', [])),
                              'context_tokens': retrieval.get('context_tokens'),
                              'left_out_page_ids': [item['page_id'] for item in retrieval.get('left_out_pages', [])]}
            if retrieval['status'] == 'retrieved':
                yield 'progress', f'Reading {len(context_pages)} pages and writing a cited answer'
            for attempt in range(RATE_LIMIT_RETRIES + 1):
                with timer.phase('generation_s'):
                    answer = self.answerer.answer(retrieval, question)
                wait = answer.get('retry_after_s')
                if (answer.get('limit_window') != 'minute' or wait is None or wait > MAX_RATE_LIMIT_WAIT_S
                        or attempt == RATE_LIMIT_RETRIES):
                    break
                # Groq's free plan allows 8,000 tokens a minute, about one question; wait it out, visibly.
                yield 'progress', f'Waiting {math.ceil(wait)} s for the Groq per-minute limit'
                with timer.phase('rate_limit_wait_s'):
                    time.sleep(wait)
            retrieval_info['prompt_tokens_estimate'] = answer.get('prompt_tokens_estimate')
        except Exception as error:
            return self.failure(error, 'retrieval_or_answer', jurisdiction)
        if answer['status'] == 'model_error':
            failed = self.groq_failure(answer)
            failed['retrieval'] = retrieval_info
            return failed
        if answer['status'] == 'configuration_error':
            return self.reply('configuration_error', 'Check GROQ_API_KEY and the configured Groq model, then retry.',
                              jurisdiction)
        result = self.reply(answer['status'], answer['answer'], jurisdiction, retrieval=retrieval_info,
                            rewritten_question=rewritten)
        for key in REPLY_FIELDS:
            if key in answer:
                result[key] = answer[key]
        if result['status'] in ('no_evidence', 'context_limit', 'citation_error', 'request_too_large'):
            phase = 'retrieval' if result['status'] in ('no_evidence', 'context_limit') else 'generation'
            result['diagnostics'] = {'phase': phase, 'reason': result['status']}
            self.last_diagnostic = result['diagnostics']
        return result

    # ---- comparison -------------------------------------------------------------------------------------
    def compare_steps(self, jurisdictions: list[str], question: str) -> Iterator[tuple[str, object]]:
        """Answer the same question for up to three jurisdictions, one after another."""
        selected = list(dict.fromkeys(jurisdictions or []))
        if len(selected) < 2 or len(selected) > MAX_COMPARE:
            yield 'result', [self.reply('clarification_required', 'Choose two or three jurisdictions to compare.')]
            return
        results = []
        for jurisdiction in selected:
            focused = focus_question(self.corpus.rules, question, jurisdiction) if self.corpus and isinstance(question, str) else question
            for kind, payload in self.ask_steps(jurisdiction, focused):
                if kind == 'progress':
                    yield 'progress', f'{jurisdiction}: {payload}'
                else:
                    results.append(payload)
                    yield 'partial', list(results)
        yield 'result', results

    def compare(self, jurisdictions: list[str], question: str) -> list[dict]:
        results = []
        for kind, payload in self.compare_steps(jurisdictions, question):
            if kind == 'result':
                results = payload
        return results
