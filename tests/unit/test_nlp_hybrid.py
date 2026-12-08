from dataclasses import dataclass

import pytest

from backend.nlp.corpus import PolicyChunk
from backend.nlp.hybrid import (
    COSINE_RELEVANCE_THRESHOLD,
    HybridRetriever,
    NoRelevantPolicyError,
    reciprocal_rank_fusion,
)


def chunk(policy_id, categories=("general",)):
    return PolicyChunk(policy_id, "v1", "규정", policy_id, categories, "본문", {})


@dataclass(frozen=True)
class Ranked:
    chunk: PolicyChunk
    rank: int


@dataclass(frozen=True)
class Scored:
    chunk: PolicyChunk
    rank: int
    score: float


class FakeIndex:
    def __init__(self, results):
        self.results = results
        self.calls = []

    def search(self, query, top_k=5, category=None):
        self.calls.append((query, top_k, category))
        return self.results[:top_k]


def test_rrf_uses_k_60_and_merges_common_and_single_source_candidates():
    p1, p2, p3 = chunk("P-1"), chunk("P-2"), chunk("P-3")

    results = reciprocal_rank_fusion(
        [Ranked(p1, 1), Ranked(p2, 2)],
        [Ranked(p2, 1), Ranked(p3, 2)],
    )

    assert [result.chunk.policy_id for result in results] == ["P-2", "P-1", "P-3"]
    assert results[0].score == pytest.approx(1 / 62 + 1 / 61)
    assert results[1].score == pytest.approx(1 / 61)
    assert results[2].score == pytest.approx(1 / 62)
    assert [result.rank for result in results] == [1, 2, 3]


def test_rrf_deduplicates_policy_ids_within_each_searcher():
    p1, p2 = chunk("P-1"), chunk("P-2")

    results = reciprocal_rank_fusion(
        [Ranked(p1, 1), Ranked(p1, 2), Ranked(p2, 3)],
        [],
    )

    assert [result.chunk.policy_id for result in results] == ["P-1", "P-2"]
    assert results[0].score == pytest.approx(1 / 61)


def test_rrf_ties_are_sorted_by_policy_id():
    results = reciprocal_rank_fusion(
        [Ranked(chunk("P-B"), 1)],
        [Ranked(chunk("P-A"), 1)],
    )

    assert [result.chunk.policy_id for result in results] == ["P-A", "P-B"]
    assert reciprocal_rank_fusion(
        [Ranked(chunk("P-B"), 1)], [Ranked(chunk("P-A"), 1)]
    ) == results


def test_hybrid_retriever_injects_category_and_uses_minimum_candidate_count():
    bm25 = FakeIndex([Ranked(chunk("P-1", ("leave",)), 1)])
    embedding = FakeIndex([Ranked(chunk("P-1", ("leave",)), 1)])
    retriever = HybridRetriever(bm25, embedding)

    results = retriever.search("휴학", category="leave", top_k=25)

    assert [result.chunk.policy_id for result in results] == ["P-1"]
    assert bm25.calls == [("휴학", 25, "leave")]
    assert embedding.calls == [("휴학", 25, "leave")]


@pytest.mark.parametrize(
    ("query", "top_k", "candidate_k"),
    [("", 5, None), ("   ", 5, None), ("질의", 0, None)],
)
def test_hybrid_empty_queries_and_zero_top_k_return_empty_without_searching(
    query, top_k, candidate_k
):
    bm25 = FakeIndex([])
    embedding = FakeIndex([])
    retriever = HybridRetriever(bm25, embedding)

    assert retriever.search(query, top_k=top_k, candidate_k=candidate_k) == []
    assert bm25.calls == []
    assert embedding.calls == []


def test_hybrid_rejects_negative_top_k_and_candidate_k_below_top_k():
    retriever = HybridRetriever(FakeIndex([]), FakeIndex([]))

    with pytest.raises(ValueError, match="top_k"):
        retriever.search("질의", top_k=-1)
    with pytest.raises(ValueError, match="candidate_k"):
        retriever.search("질의", top_k=5, candidate_k=4)


@pytest.mark.parametrize("top_k", [True, 1.0, "1", None, -1])
def test_hybrid_top_k_requires_a_non_negative_integer(top_k):
    retriever = HybridRetriever(FakeIndex([]), FakeIndex([]))

    with pytest.raises(ValueError, match="non-negative integer"):
        retriever.search("질의", top_k=top_k)


@pytest.mark.parametrize("candidate_k", [True, 1.0, "20", 0, -1])
def test_hybrid_candidate_k_requires_a_positive_integer(candidate_k):
    retriever = HybridRetriever(FakeIndex([]), FakeIndex([]))

    with pytest.raises(ValueError, match="candidate_k"):
        retriever.search("질의", top_k=1, candidate_k=candidate_k)


def test_search_policy_applies_query_threshold_and_returns_policy_fields():
    p1 = chunk("P-1", ("leave",))
    p1 = PolicyChunk(p1.policy_id, "v2", "휴학 규정", "제1조", p1.categories, "휴학 본문", {})

    class ScoredIndex:
        def __init__(self, results):
            self.results = results
            self.calls = []

        def search(self, query, top_k=5, category=None):
            self.calls.append((query, top_k, category))
            return self.results[:top_k]

    bm25 = ScoredIndex([Scored(p1, 1, 12.0)])
    embedding = ScoredIndex([Scored(p1, 1, COSINE_RELEVANCE_THRESHOLD)])
    retriever = HybridRetriever(bm25, embedding)

    assert retriever.search_policy("휴학", category="leave") == [{
        "policy_id": "P-1", "version": "v2", "regulation": "휴학 규정",
        "section": "제1조", "text": "휴학 본문",
    }]
    assert bm25.calls == [("휴학", 20, "leave")]
    assert embedding.calls == [("휴학", 20, "leave")]


def test_search_policy_rejects_query_without_cosine_evidence():
    p1 = chunk("P-1")

    class ScoredIndex:
        def search(self, query, top_k=5, category=None):
            return [Scored(p1, 1, COSINE_RELEVANCE_THRESHOLD - 0.001)]

    retriever = HybridRetriever(ScoredIndex(), ScoredIndex())

    with pytest.raises(NoRelevantPolicyError) as error:
        retriever.search_policy("무관 질의")
    assert error.value.code == "NO_RELEVANT_POLICY"


def test_search_policy_rejects_empty_query():
    retriever = HybridRetriever(FakeIndex([]), FakeIndex([]))

    with pytest.raises(NoRelevantPolicyError) as error:
        retriever.search_policy("   ")
    assert error.value.code == "NO_RELEVANT_POLICY"


def test_search_debug_reports_scores_ranks_union_and_top_k_membership():
    p1, p2, p3 = chunk("P-1"), chunk("P-2"), chunk("P-3")
    bm25 = FakeIndex([Scored(p1, 1, 12.5), Scored(p2, 2, 3.0)])
    embedding = FakeIndex([
        Scored(p2, 1, COSINE_RELEVANCE_THRESHOLD),
        Scored(p3, 2, 0.9),
    ])
    retriever = HybridRetriever(bm25, embedding, candidate_k=2)

    debug = retriever.search_debug("질의", category="general", top_k=2)

    assert debug.query == "질의"
    assert debug.category == "general"
    assert debug.candidate_k == 2
    assert debug.top_k == 2
    assert debug.rrf_k == 60
    assert debug.maximum_cosine == pytest.approx(0.9)
    assert debug.relevance_gate_passed is True
    assert debug.result_count == 2
    assert debug.no_relevant_policy is False
    assert debug.bm25_executed is True
    assert debug.embedding_executed is True

    documents = {document.policy_id: document for document in debug.documents}
    assert set(documents) == {"P-1", "P-2", "P-3"}
    assert documents["P-1"].bm25_score == 12.5
    assert documents["P-1"].bm25_rank == 1
    assert documents["P-1"].cosine_score is None
    assert documents["P-1"].embedding_rank is None
    assert documents["P-1"].rrf_score == pytest.approx(1 / 61)
    assert documents["P-1"].rrf_rank == 2
    assert documents["P-1"].included_in_top_k is True
    assert documents["P-2"].cosine_score == pytest.approx(COSINE_RELEVANCE_THRESHOLD)
    assert documents["P-2"].embedding_rank == 1
    assert documents["P-2"].rrf_score == pytest.approx(1 / 62 + 1 / 61)
    assert documents["P-2"].rrf_rank == 1
    assert documents["P-3"].bm25_score is None
    assert documents["P-3"].rrf_rank == 3
    assert documents["P-3"].included_in_top_k is False

    serialized = debug.to_dict()
    assert serialized["documents"][0]["rrf_score"] is not None
    assert serialized["documents"][2]["bm25_score"] is None


def test_search_debug_applies_category_candidate_and_top_k_once_per_index():
    p1 = chunk("P-1", ("leave",))
    bm25 = FakeIndex([Scored(p1, 1, 2.0)])
    embedding = FakeIndex([Scored(p1, 1, COSINE_RELEVANCE_THRESHOLD)])
    retriever = HybridRetriever(bm25, embedding, candidate_k=7)

    debug = retriever.search_debug("휴학", category="leave", top_k=1)

    assert debug.result_count == 1
    assert bm25.calls == [("휴학", 7, "leave")]
    assert embedding.calls == [("휴학", 7, "leave")]


def test_search_debug_records_relevance_gate_failure_without_running_bm25():
    p1 = chunk("P-1")
    bm25 = FakeIndex([Scored(p1, 1, 4.0)])
    embedding = FakeIndex([Scored(p1, 1, COSINE_RELEVANCE_THRESHOLD - 0.001)])
    retriever = HybridRetriever(bm25, embedding)

    debug = retriever.search_debug("무관 질의")

    assert debug.maximum_cosine == pytest.approx(COSINE_RELEVANCE_THRESHOLD - 0.001)
    assert debug.relevance_gate_passed is False
    assert debug.no_relevant_policy is True
    assert debug.result_count == 0
    assert debug.bm25_executed is False
    assert debug.embedding_executed is True
    assert len(debug.documents) == 1
    assert debug.documents[0].cosine_score == pytest.approx(COSINE_RELEVANCE_THRESHOLD - 0.001)
    assert debug.documents[0].bm25_score is None
    assert bm25.calls == []
    assert embedding.calls == [("무관 질의", 20, None)]


@pytest.mark.parametrize("query", ["", "   "])
def test_search_debug_records_empty_query_without_running_searchers(query):
    bm25 = FakeIndex([])
    embedding = FakeIndex([])
    debug = HybridRetriever(bm25, embedding).search_debug(query)

    assert debug.no_relevant_policy is True
    assert debug.relevance_gate_passed is False
    assert debug.maximum_cosine is None
    assert debug.bm25_executed is False
    assert debug.embedding_executed is False
    assert debug.documents == ()
    assert bm25.calls == []
    assert embedding.calls == []


def test_hybrid_constructor_candidate_k_requires_a_positive_integer():
    with pytest.raises(ValueError, match="candidate_k"):
        HybridRetriever(FakeIndex([]), FakeIndex([]), candidate_k=20.0)


def test_hybrid_rejects_invalid_category_and_non_positive_rrf_k():
    with pytest.raises(ValueError, match="rrf_k"):
        reciprocal_rank_fusion([], [], rrf_k=0)

    retriever = HybridRetriever(FakeIndex([]), FakeIndex([]))
    with pytest.raises(ValueError, match="category"):
        retriever.search("질의", category="unknown")
