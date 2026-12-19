import json
from dataclasses import replace

import pytest
from langchain_core.documents import Document

from ev_policy_rag.config import RetrievalConfig
from ev_policy_rag.corpus import REQUIRED_LINK_FIELDS, CorpusError, page_links
from ev_policy_rag.retrieval import KeywordIndex, Retriever, reciprocal_rank_fusion, tokenize
from ev_policy_rag.tokens import TokenCounter, estimate_tokens


def test_tokenize_normalises_indian_number_formats():
    assert '100000' in tokenize('Rs. 1,00,000 per vehicle')
    assert '100000' in tokenize('100,000 vehicles')
    assert '2.25' in tokenize('INR 2.25 lakh')
    assert 'the' not in tokenize('What does the policy state?')


def test_reciprocal_rank_fusion_rewards_agreement():
    a, b, c = (Document(page_content=x, metadata={'chunk_id': x}) for x in 'abc')
    fused = reciprocal_rank_fusion([[a, b, c], [b, c, a]], k=60)
    assert [doc.metadata['chunk_id'] for doc in fused] == ['b', 'a', 'c']


def test_keyword_search_stays_inside_the_jurisdiction(corpus):
    index = KeywordIndex(corpus.chunks)
    hits = index.search('fast charging station subsidy 25%', 'Karnataka', 10)
    assert hits and {doc.metadata['state'] for doc in hits} == {'Karnataka'}
    assert index.search('subsidy', 'Atlantis', 5) == []


def test_keyword_search_finds_exact_figures(corpus):
    hits = KeywordIndex(corpus.chunks).search('Anekal zone', 'Karnataka', 3)
    assert hits[0].metadata['page_id'] == 'karnataka_policy_2025-02-11:p30'


UNBUDGETED = RetrievalConfig(mode='hybrid', seed_k=4, rerank=False, max_context_tokens=None)


@pytest.fixture()
def retriever(corpus, built_index):
    return Retriever(corpus, built_index, UNBUDGETED)


def test_retrieve_returns_only_selected_jurisdiction(retriever):
    result = retriever.retrieve('Delhi', 'What two-wheeler purchase incentive does the 2026 policy state?')
    assert result['status'] == 'retrieved'
    assert {doc.metadata['state'] for doc in result['context_docs']} == {'Delhi'}
    assert len(result['seed_chunk_ids']) == 4


def test_context_includes_later_tax_order_and_marks_history(retriever):
    result = retriever.retrieve('Tamil Nadu', 'What period does the motor vehicle tax exemption cover?')
    pages = {doc.metadata['page_id']: doc for doc in result['context_docs']}
    assert 'tamil_nadu_motor_vehicle_tax_2025-12-29:p1' in pages
    assert pages['tamil_nadu_policy_2023:p16'].metadata['context_role'] == 'historical_only'


def test_excerpts_are_exact_slices_and_superseded_text_is_cut(retriever, corpus):
    result = retriever.retrieve('Maharashtra', 'What toll exemption is given to electric passenger vehicles?')
    for doc in result['context_docs']:
        page = corpus.pages[doc.metadata['page_id']]
        assert doc.page_content == page.page_content[doc.metadata['excerpt_start']:doc.metadata['excerpt_end']]
    omitted = {span['page_id'] for span in result['omitted_spans']}
    assert 'maharashtra_policy_2025-05-23:p19' in omitted
    replaced = corpus.rules['page_rules']['maharashtra_policy_2025-05-23:p19']['exclude_spans'][0]
    p19 = corpus.pages['maharashtra_policy_2025-05-23:p19'].page_content[replaced['start']:replaced['end']]
    assert all(p19 not in doc.page_content for doc in result['context_docs'])


def test_required_pages_can_be_switched_off(corpus, built_index):
    on = Retriever(corpus, built_index, RetrievalConfig(mode='dense', seed_k=1, rerank=False))
    off = Retriever(corpus, built_index, RetrievalConfig(mode='dense', seed_k=1, rerank=False,
                                                         include_required_pages=False, follow_adjacent=False))
    question = 'Which policy zone covers Anekal?'
    reasons_on = {r for doc in on.retrieve('Karnataka', question)['context_docs']
                  for r in json.loads(doc.metadata['retrieval_reasons'])}
    reasons_off = {r for doc in off.retrieve('Karnataka', question)['context_docs']
                   for r in json.loads(doc.metadata['retrieval_reasons'])}
    assert 'required_for_jurisdiction' in reasons_on
    assert 'required_for_jurisdiction' not in reasons_off


def required_links(corpus, page_id):
    rule = corpus.rules['page_rules'].get(page_id, {})
    return page_links(corpus.pages[page_id].metadata, REQUIRED_LINK_FIELDS) + rule.get('required_page_ids', [])


def with_required(corpus, start):
    pages, queue = [], list(start)
    while queue:
        page = queue.pop(0)
        if page not in pages:
            pages.append(page)
            queue += required_links(corpus, page)
    return pages


def test_budget_keeps_the_best_match_and_everything_it_requires(corpus, built_index):
    question = 'What road tax exemption applies to private electric cars?'
    full_retriever = Retriever(corpus, built_index, UNBUDGETED)
    full = full_retriever.retrieve('Telangana', question)
    cost = {}
    for doc in full['context_docs']:
        cost[doc.metadata['page_id']] = cost.get(doc.metadata['page_id'], 0) + full_retriever.excerpt_tokens(doc)
    best = with_required(corpus, full['seed_page_ids'][:1])
    budget = sum(cost.get(page, 0) for page in best) + 1  # room for the best match and its required pages only

    trimmed = Retriever(corpus, built_index, replace(UNBUDGETED, max_context_tokens=budget)).retrieve('Telangana', question)
    kept = {doc.metadata['page_id'] for doc in trimmed['context_docs']}
    left_out = {item['page_id'] for item in trimmed['left_out_pages']}
    assert trimmed['status'] == 'retrieved' and trimmed['context_tokens'] <= budget
    assert set(best) <= kept and left_out and not kept & left_out
    assert kept | left_out == set(cost)
    for page in kept:  # nothing is sent without the pages it requires
        assert set(required_links(corpus, page)) <= kept


def test_budget_refuses_rather_than_cut_required_pages(corpus, built_index):
    tiny = Retriever(corpus, built_index, replace(UNBUDGETED, max_context_tokens=50))
    result = tiny.retrieve('Delhi', 'What road tax exemption applies to electric cars?')
    assert result['status'] == 'context_limit' and not result.get('context_docs')


def test_no_budget_leaves_nothing_out(retriever):
    result = retriever.retrieve('Delhi', 'What road tax exemption applies to electric cars?')
    assert result['left_out_pages'] == [] and result['context_tokens'] > 0


def test_token_estimate_counts_devanagari_as_denser_than_english():
    assert estimate_tokens('a' * 38) == 10
    assert estimate_tokens('क' * 25) == 10


def test_token_counter_falls_back_to_the_estimate_offline(monkeypatch):
    import huggingface_hub

    def offline(*args, **kwargs):
        raise OSError('offline')
    monkeypatch.setattr(huggingface_hub, 'hf_hub_download', offline)
    counter = TokenCounter('openai/gpt-oss-120b')
    assert counter('policy text ' * 10) == estimate_tokens('policy text ' * 10)
    assert counter.method == 'character estimate'


def test_assembly_refuses_cross_jurisdiction_seeds(retriever, corpus):
    gujarat_chunk = next(doc for doc in corpus.chunks if doc.metadata['state'] == 'Gujarat')
    with pytest.raises(CorpusError, match='another jurisdiction'):
        retriever.assemble_context([gujarat_chunk], 'Delhi')


def test_assembly_refuses_tampered_chunks(retriever, corpus):
    chunk = next(doc for doc in corpus.chunks if doc.metadata['state'] == 'Delhi')
    tampered = Document(page_content=chunk.page_content + ' extra', metadata=dict(chunk.metadata))
    with pytest.raises(CorpusError, match='differs from the checked corpus'):
        retriever.assemble_context([tampered], 'Delhi')
