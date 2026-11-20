"""Find seed chunks with hybrid search, then expand them into the full evidence set for an answer.

Search: dense embeddings and BM25 keyword scores are fused with reciprocal rank fusion (RRF) and the
fused candidates are reordered by a cross-encoder. Expansion: each seed page brings its neighbouring
pages, and every page it links to as required (amendments, conditions, policy period) is added.
Superseded spans recorded in retrieval_rules.json are cut out of the final excerpts.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass

from langchain_core.documents import Document

from .config import RetrievalConfig
from .corpus import REQUIRED_LINK_FIELDS, Corpus, CorpusError, page_links
from .embeddings import EmbeddingError
from .hashing import text_hash
from .routing import route_question

STOPWORDS = frozenset('''a an and are as at be by does do did for from how i in is it its of on or per
that the their there these this to under was what when where which who will with according supplied
document documents policy state states stated'''.split())


def tokenize(text: str) -> list[str]:
    """Lower-case word and number tokens; "10,000" and "1,00,000" lose their commas so they match."""
    text = re.sub(r'(?<=\d),(?=\d)', '', text.casefold())
    return [token for token in re.findall(r'[a-z0-9]+(?:\.[0-9]+)?', text) if token not in STOPWORDS]


class KeywordIndex:
    """BM25 over the chunks of each jurisdiction separately."""

    def __init__(self, chunks: list[Document]):
        from rank_bm25 import BM25Okapi
        by_state = defaultdict(list)
        for doc in chunks:
            by_state[doc.metadata['state']].append(doc)
        self._docs = dict(by_state)
        self._bm25 = {state: BM25Okapi([tokenize(doc.page_content) for doc in docs]) for state, docs in by_state.items()}

    def search(self, query: str, state: str, k: int) -> list[Document]:
        if state not in self._bm25:
            return []
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self._bm25[state].get_scores(tokens)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        return [self._docs[state][i] for i in ranked[:k] if scores[i] > 0]


class Reranker:
    """Cross-encoder that scores (question, chunk) pairs; loaded on first use."""

    def __init__(self, model_name: str, cache_dir=None):
        self.model_name = model_name
        self.cache_dir = cache_dir
        self._model = None

    def scores(self, query: str, docs: list[Document]) -> list[float]:
        if self._model is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder
            try:
                self._model = TextCrossEncoder(self.model_name, cache_dir=str(self.cache_dir) if self.cache_dir else None)
            except Exception as error:  # download or ONNX runtime failure
                raise EmbeddingError(f'Could not load reranker model {self.model_name}.') from error
        return list(self._model.rerank(query, [doc.page_content for doc in docs]))


def reciprocal_rank_fusion(rankings: list[list[Document]], k: int) -> list[Document]:
    scores, docs = defaultdict(float), {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking):
            chunk_id = doc.metadata['chunk_id']
            scores[chunk_id] += 1.0 / (k + rank + 1)
            docs[chunk_id] = doc
    return [docs[chunk_id] for chunk_id in sorted(scores, key=lambda cid: scores[cid], reverse=True)]


@dataclass
class Retriever:
    corpus: Corpus
    vector_store: object  # langchain Chroma (anything with similarity_search)
    config: RetrievalConfig
    keyword_index: KeywordIndex | None = None
    reranker: Reranker | None = None

    def __post_init__(self):
        if self.config.mode == 'hybrid' and self.keyword_index is None:
            self.keyword_index = KeywordIndex(self.corpus.chunks)

    # ---- search ---------------------------------------------------------------------------------
    def dense_search(self, question: str, jurisdiction: str, k: int) -> list[Document]:
        return self.vector_store.similarity_search(question, k=k, filter={'state': jurisdiction})

    def search(self, question: str, jurisdiction: str, k: int | None = None) -> list[Document]:
        """Seed chunks for a question, best first, all from the given jurisdiction."""
        config = self.config
        k = k or config.seed_k
        if config.mode == 'dense':
            return self.dense_search(question, jurisdiction, k)
        if config.mode != 'hybrid':
            raise ValueError(f'Unknown retrieval mode: {config.mode}')
        dense = self.dense_search(question, jurisdiction, config.candidate_k)
        keyword = self.keyword_index.search(question, jurisdiction, config.candidate_k)
        fused = reciprocal_rank_fusion([dense, keyword], config.rrf_k)[:config.candidate_k]
        if config.rerank and self.reranker is not None and fused:
            scores = self.reranker.scores(question, fused)
            fused = [doc for _, doc in sorted(zip(scores, fused, strict=True), key=lambda pair: pair[0], reverse=True)]
        return fused[:k]

    # ---- context assembly -------------------------------------------------------------------------
    def assemble_context(self, seed_docs: list[Document], jurisdiction: str) -> tuple[list[Document], list[dict]]:
        """Seed pages, their neighbours and every required linked page, with superseded spans removed."""
        corpus, rules = self.corpus, self.corpus.rules
        selected: dict[str, list[str]] = {}
        omitted: list[dict] = []

        def add_page(page_id: str, reason: str, required: bool = True) -> None:
            if page_id not in corpus.pages:
                raise CorpusError(f'Missing evidence page: {page_id}')
            page = corpus.pages[page_id]
            if page.metadata['state'] != jurisdiction:
                raise CorpusError(f'Cross-jurisdiction context: {page_id}')
            rule = rules['page_rules'].get(page_id, {})
            if not page.metadata['include_in_draft_chunks'] or rule.get('context_role') == 'excluded_outside_scope':
                if required:
                    raise CorpusError(f'Required page is excluded: {page_id}')
                return
            reasons = selected.setdefault(page_id, [])
            if reason not in reasons:
                reasons.append(reason)

        if self.config.include_required_pages:
            for page_id in rules['required_pages'][jurisdiction]:
                add_page(page_id, 'required_for_jurisdiction')
        for doc in seed_docs:
            original = corpus.chunk_by_id.get(doc.metadata['chunk_id'])
            if original is None or doc.metadata != original.metadata or doc.page_content != original.page_content:
                raise CorpusError('Retrieved chunk differs from the checked corpus.')
            if doc.metadata['state'] != jurisdiction:
                raise CorpusError('Filtered search returned another jurisdiction.')
            page_id = doc.metadata['page_id']
            add_page(page_id, 'semantic_hit', required=False)
            if page_id not in selected or not self.config.follow_adjacent:
                continue
            for target in page_links(doc.metadata, ('related_page_ids',)):
                add_page(target, f'adjacent_to:{page_id}', required=False)

        # Follow required links to completion; adjacency is not expanded recursively.
        pending, visited = list(selected), set()
        while pending:
            page_id = pending.pop(0)
            if page_id in visited:
                continue
            visited.add(page_id)
            page = corpus.pages[page_id]
            rule = rules['page_rules'].get(page_id, {})
            for target in page_links(page.metadata, REQUIRED_LINK_FIELDS) + rule.get('required_page_ids', []):
                add_page(target, f'required_by:{page_id}')
                if target not in visited:
                    pending.append(target)

        context_docs = []
        for page_id, reasons in selected.items():
            page = corpus.pages[page_id]
            rule = rules['page_rules'].get(page_id, {})
            start, keep = 0, []
            for span in rule.get('exclude_spans', []):
                keep.append((start, span['start']))
                omitted.append({'page_id': page_id, **span})
                start = span['end']
            keep.append((start, len(page.page_content)))
            for begin, end in keep:
                text = page.page_content[begin:end]
                if not text.strip():
                    continue
                metadata = {**page.metadata, 'evidence_id': f'{page_id}:x{begin}-{end}',
                            'excerpt_start': begin, 'excerpt_end': end, 'excerpt_sha256': text_hash(text),
                            'context_role': rule.get('context_role', 'candidate_with_updates'),
                            'version_note': rule.get('version_note', 'Read with the required dated updates; '
                                                     'current availability is unverified.'),
                            'retrieval_reasons': json.dumps(reasons), 'retrieval_rule_review': rules['review_status']}
                context_docs.append(Document(page_content=text, metadata=metadata))
        return context_docs, omitted

    # ---- full retrieval step ----------------------------------------------------------------------
    def retrieve(self, selection, question) -> dict:
        """Route, check inputs are unchanged, search one jurisdiction and assemble the evidence."""
        corpus = self.corpus
        result = route_question(corpus.rules, corpus.choices, selection, question)
        if result['status'] != 'ready':
            return result
        corpus.verify_unchanged()
        jurisdiction = result['jurisdiction']
        seed_docs = self.search(question.strip(), jurisdiction)
        if not seed_docs:
            result.update(status='no_evidence', message='No indexed evidence was retrieved for the selected jurisdiction.')
            return result
        context_docs, omitted = self.assemble_context(seed_docs, jurisdiction)
        if sum(len(doc.page_content) for doc in context_docs) > self.config.max_context_chars:
            result.update(status='context_limit', message='The required evidence exceeds the context budget; narrow the '
                          'question. No required page was silently dropped.')
            return result
        result.update(status='retrieved', context_docs=context_docs, omitted_spans=omitted,
                      seed_chunk_ids=[doc.metadata['chunk_id'] for doc in seed_docs],
                      seed_page_ids=list(dict.fromkeys(doc.metadata['page_id'] for doc in seed_docs)),
                      version_note=corpus.rules['jurisdiction_notes'][jurisdiction])
        return result
