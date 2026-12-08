"""Hybrid policy retrieval using reciprocal rank fusion."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from .corpus import POLICY_CATEGORIES, PolicyChunk, validate_category


RRF_K = 60
DEFAULT_CANDIDATE_K = 20
DEFAULT_TOP_K = 5
COSINE_RELEVANCE_THRESHOLD = 0.837


class RankedResult(Protocol):
    chunk: PolicyChunk
    rank: int


@dataclass(frozen=True)
class HybridResult:
    chunk: PolicyChunk
    score: float
    rank: int


@dataclass(frozen=True)
class SearchDebugDocument:
    """Per-policy evidence collected during one hybrid search."""

    policy_id: str
    regulation: str
    section: str
    bm25_score: float | None
    bm25_rank: int | None
    cosine_score: float | None
    embedding_rank: int | None
    rrf_score: float | None
    rrf_rank: int | None
    included_in_top_k: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "policy_id": self.policy_id,
            "regulation": self.regulation,
            "section": self.section,
            "bm25_score": self.bm25_score,
            "bm25_rank": self.bm25_rank,
            "cosine_score": self.cosine_score,
            "embedding_rank": self.embedding_rank,
            "rrf_score": self.rrf_score,
            "rrf_rank": self.rrf_rank,
            "included_in_top_k": self.included_in_top_k,
        }


@dataclass(frozen=True)
class SearchDebug:
    """Structured trace of the policy-search execution path."""

    query: str
    category: str | None
    candidate_k: int
    top_k: int
    rrf_k: int
    relevance_threshold: float
    maximum_cosine: float | None
    relevance_gate_passed: bool
    result_count: int
    no_relevant_policy: bool
    bm25_executed: bool
    embedding_executed: bool
    documents: tuple[SearchDebugDocument, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "query": self.query,
            "category": self.category,
            "candidate_k": self.candidate_k,
            "top_k": self.top_k,
            "rrf_k": self.rrf_k,
            "relevance_threshold": self.relevance_threshold,
            "maximum_cosine": self.maximum_cosine,
            "relevance_gate_passed": self.relevance_gate_passed,
            "result_count": self.result_count,
            "no_relevant_policy": self.no_relevant_policy,
            "bm25_executed": self.bm25_executed,
            "embedding_executed": self.embedding_executed,
            "documents": [document.to_dict() for document in self.documents],
        }


class NoRelevantPolicyError(Exception):
    """Raised when the query-level embedding relevance check finds no policy evidence."""

    code = "NO_RELEVANT_POLICY"

    def __init__(self, query: str, threshold: float = COSINE_RELEVANCE_THRESHOLD) -> None:
        self.query = query
        self.threshold = threshold
        super().__init__(self.code)


def reciprocal_rank_fusion(
    bm25_results: Sequence[RankedResult],
    embedding_results: Sequence[RankedResult],
    *,
    rrf_k: int = RRF_K,
) -> list[HybridResult]:
    """Merge ranked results without comparing lexical and embedding scores."""
    if rrf_k <= 0:
        raise ValueError("rrf_k must be positive")

    scores: dict[str, float] = {}
    chunks: dict[str, PolicyChunk] = {}

    for results in (bm25_results, embedding_results):
        seen_in_searcher: set[str] = set()
        for result in results:
            policy_id = result.chunk.policy_id
            if policy_id in seen_in_searcher:
                continue
            seen_in_searcher.add(policy_id)
            rank = result.rank
            if rank <= 0:
                raise ValueError("result rank must be positive")
            chunks.setdefault(policy_id, result.chunk)
            scores[policy_id] = scores.get(policy_id, 0.0) + 1.0 / (rrf_k + rank)

    ordered = sorted(scores, key=lambda policy_id: (-scores[policy_id], policy_id))
    return [
        HybridResult(chunks[policy_id], scores[policy_id], rank)
        for rank, policy_id in enumerate(ordered, 1)
    ]


class SearchIndex(Protocol):
    def search(
        self,
        query: str,
        top_k: int = 5,
        category: str | None = None,
    ) -> list[RankedResult]:
        ...


class HybridRetriever:
    """Combine injected BM25 and embedding indexes at the policy-id level."""

    def __init__(
        self,
        bm25_index: SearchIndex,
        embedding_index: SearchIndex,
        *,
        candidate_k: int = DEFAULT_CANDIDATE_K,
        rrf_k: int = RRF_K,
    ) -> None:
        if type(candidate_k) is not int or candidate_k <= 0:
            raise ValueError("candidate_k must be a positive integer")
        if rrf_k <= 0:
            raise ValueError("rrf_k must be positive")
        self._bm25_index = bm25_index
        self._embedding_index = embedding_index
        self._candidate_k = candidate_k
        self._rrf_k = rrf_k

    def search(
        self,
        query: str,
        category: str | None = None,
        top_k: int = DEFAULT_TOP_K,
        *,
        candidate_k: int | None = None,
    ) -> list[HybridResult]:
        if not isinstance(query, str):
            raise TypeError("query must be a string")
        if type(top_k) is not int or top_k < 0:
            raise ValueError("top_k must be a non-negative integer")
        validate_category(category)
        if candidate_k is None:
            candidate_k = max(self._candidate_k, top_k)
        elif type(candidate_k) is not int or candidate_k <= 0:
            raise ValueError("candidate_k must be a positive integer or None")
        if candidate_k < top_k:
            raise ValueError("candidate_k must be at least top_k")
        if top_k == 0 or not query.strip():
            return []
        return self._retrieve(query, category, candidate_k)[:top_k]

    def _retrieve(
        self, query: str, category: str | None, candidate_k: int
    ) -> list[HybridResult]:
        bm25_results = self._bm25_index.search(query, top_k=candidate_k, category=category)
        embedding_results = self._embedding_index.search(query, top_k=candidate_k, category=category)
        return reciprocal_rank_fusion(bm25_results, embedding_results, rrf_k=self._rrf_k)

    def search_policy(
        self,
        query: str,
        category: str | None = None,
    ) -> list[dict[str, str]]:
        """Return policy evidence after a query-level cosine relevance check.

        The cosine threshold only decides whether the query has any plausible
        policy evidence. It does not certify every returned document as relevant.
        RRF scores remain ranking scores and are intentionally not returned as
        probabilities.
        """
        if not isinstance(query, str):
            raise TypeError("query must be a string")
        validate_category(category)
        candidate_k = max(self._candidate_k, DEFAULT_TOP_K)
        if not query.strip():
            raise NoRelevantPolicyError(query)

        embedding_results = self._embedding_index.search(
            query, top_k=candidate_k, category=category
        )
        maximum_cosine = max((result.score for result in embedding_results), default=None)
        if maximum_cosine is None or maximum_cosine < COSINE_RELEVANCE_THRESHOLD:
            raise NoRelevantPolicyError(query)

        bm25_results = self._bm25_index.search(query, top_k=candidate_k, category=category)
        hybrid_results = reciprocal_rank_fusion(
            bm25_results, embedding_results, rrf_k=self._rrf_k
        )[:DEFAULT_TOP_K]
        if not hybrid_results:
            raise NoRelevantPolicyError(query)
        return [
            {
                "policy_id": result.chunk.policy_id,
                "version": result.chunk.version,
                "regulation": result.chunk.regulation,
                "section": result.chunk.section,
                "text": result.chunk.text,
            }
            for result in hybrid_results
        ]

    def search_debug(
        self,
        query: str,
        category: str | None = None,
        top_k: int = DEFAULT_TOP_K,
        *,
        candidate_k: int | None = None,
    ) -> SearchDebug:
        """Return one structured trace of the same gated policy search path.

        This method is intentionally diagnostic: a failed relevance gate is
        represented in the returned report instead of being raised, so callers
        can inspect which stage ran. Normal search methods retain their existing
        exception and return contracts.
        """
        if not isinstance(query, str):
            raise TypeError("query must be a string")
        if type(top_k) is not int or top_k < 0:
            raise ValueError("top_k must be a non-negative integer")
        validate_category(category)
        if candidate_k is None:
            candidate_k = max(self._candidate_k, top_k)
        elif type(candidate_k) is not int or candidate_k <= 0:
            raise ValueError("candidate_k must be a positive integer or None")
        if candidate_k < top_k:
            raise ValueError("candidate_k must be at least top_k")

        empty_report = SearchDebug(
            query=query,
            category=category,
            candidate_k=candidate_k,
            top_k=top_k,
            rrf_k=self._rrf_k,
            relevance_threshold=COSINE_RELEVANCE_THRESHOLD,
            maximum_cosine=None,
            relevance_gate_passed=False,
            result_count=0,
            no_relevant_policy=True,
            bm25_executed=False,
            embedding_executed=False,
            documents=(),
        )
        if not query.strip() or top_k == 0:
            return empty_report

        embedding_results = self._embedding_index.search(
            query, top_k=candidate_k, category=category
        )
        maximum_cosine = max((result.score for result in embedding_results), default=None)
        if maximum_cosine is None or maximum_cosine < COSINE_RELEVANCE_THRESHOLD:
            return self._debug_report(
                query, category, candidate_k, top_k, self._rrf_k, maximum_cosine,
                False, 0, True, False, embedding_results, (), (),
            )

        bm25_results = self._bm25_index.search(
            query, top_k=candidate_k, category=category
        )
        all_hybrid_results = reciprocal_rank_fusion(
            bm25_results, embedding_results, rrf_k=self._rrf_k
        )
        return self._debug_report(
            query, category, candidate_k, top_k, self._rrf_k, maximum_cosine,
            True, min(top_k, len(all_hybrid_results)), not all_hybrid_results,
            True, embedding_results, bm25_results, all_hybrid_results,
        )

    @staticmethod
    def _debug_report(
        query: str,
        category: str | None,
        candidate_k: int,
        top_k: int,
        rrf_k: int,
        maximum_cosine: float | None,
        relevance_gate_passed: bool,
        result_count: int,
        no_relevant_policy: bool,
        bm25_executed: bool,
        embedding_results: Sequence[RankedResult],
        bm25_results: Sequence[RankedResult],
        hybrid_results: Sequence[HybridResult],
    ) -> SearchDebug:
        bm25_by_id = {result.chunk.policy_id: result for result in bm25_results}
        embedding_by_id = {result.chunk.policy_id: result for result in embedding_results}
        rrf_by_id = {result.chunk.policy_id: result for result in hybrid_results}
        policy_ids = set(bm25_by_id) | set(embedding_by_id)
        documents = tuple(
            SearchDebugDocument(
                policy_id=policy_id,
                regulation=(bm25_by_id.get(policy_id) or embedding_by_id[policy_id]).chunk.regulation,
                section=(bm25_by_id.get(policy_id) or embedding_by_id[policy_id]).chunk.section,
                bm25_score=None if policy_id not in bm25_by_id else bm25_by_id[policy_id].score,
                bm25_rank=None if policy_id not in bm25_by_id else bm25_by_id[policy_id].rank,
                cosine_score=None if policy_id not in embedding_by_id else embedding_by_id[policy_id].score,
                embedding_rank=None if policy_id not in embedding_by_id else embedding_by_id[policy_id].rank,
                rrf_score=None if policy_id not in rrf_by_id else rrf_by_id[policy_id].score,
                rrf_rank=None if policy_id not in rrf_by_id else rrf_by_id[policy_id].rank,
                included_in_top_k=(
                    policy_id in rrf_by_id and rrf_by_id[policy_id].rank <= top_k
                ),
            )
            for policy_id in sorted(policy_ids)
        )
        return SearchDebug(
            query=query,
            category=category,
            candidate_k=candidate_k,
            top_k=top_k,
            rrf_k=rrf_k,
            relevance_threshold=COSINE_RELEVANCE_THRESHOLD,
            maximum_cosine=maximum_cosine,
            relevance_gate_passed=relevance_gate_passed,
            result_count=result_count,
            no_relevant_policy=no_relevant_policy,
            bm25_executed=bm25_executed,
            embedding_executed=True,
            documents=documents,
        )


__all__ = [
    "DEFAULT_CANDIDATE_K",
    "DEFAULT_TOP_K",
    "COSINE_RELEVANCE_THRESHOLD",
    "HybridResult",
    "SearchDebug",
    "SearchDebugDocument",
    "HybridRetriever",
    "NoRelevantPolicyError",
    "POLICY_CATEGORIES",
    "RRF_K",
    "reciprocal_rank_fusion",
]
