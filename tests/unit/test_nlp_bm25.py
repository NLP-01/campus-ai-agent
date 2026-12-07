import pytest

from backend.nlp.bm25 import BM25Index
from backend.nlp.corpus import PolicyChunk
from backend.nlp.tokenizer import KiwiTokenizer


def chunk(policy_id, text):
    return PolicyChunk(policy_id, "v1", "규정", policy_id, ("general",), text, {})


def test_search_returns_stable_ranked_results_and_original_scores():
    chunks = [chunk("P-1", "휴학 신청 기간"), chunk("P-2", "성적 발표 기간"), chunk("P-3", "휴학 신청")]
    index = BM25Index(chunks, KiwiTokenizer())
    results = index.search("휴학 신청", top_k=2)
    assert [result.chunk.policy_id for result in results] == ["P-1", "P-3"]
    assert [result.rank for result in results] == [1, 2]
    assert results[0].score >= results[1].score
    assert index.search("휴학 신청", top_k=2) == results


def test_query_document_token_intersection_keeps_zero_and_negative_scores():
    chunks = [chunk("P-1", "공통어"), chunk("P-2", "공통어 공통어")]
    index = BM25Index(chunks, KiwiTokenizer())
    results = index.search("공통어", top_k=2)
    assert len(results) == 2
    assert all(result.score <= 0 for result in results)


def test_no_intersection_returns_no_candidates_even_when_scores_are_zero():
    index = BM25Index([chunk("P-1", "휴학")], KiwiTokenizer())
    assert index.search("장학", top_k=5) == []


def test_empty_corpus_and_empty_query():
    tokenizer = KiwiTokenizer()
    assert BM25Index([], tokenizer).search("휴학") == []
    assert BM25Index([chunk("P-1", "휴학")], tokenizer).search("") == []
    assert BM25Index([chunk("P-1", "휴학")], tokenizer).search("휴학", top_k=0) == []
    with pytest.raises(ValueError):
        BM25Index([chunk("P-1", "휴학")], tokenizer).search("휴학", top_k=-1)


def test_documents_with_no_tokens_do_not_initialize_empty_bm25_model():
    chunks = [chunk("P-1", "!!!"), chunk("P-2", "...")]
    index = BM25Index(chunks, KiwiTokenizer())
    assert index.size == 2
    assert index.search("휴학") == []
