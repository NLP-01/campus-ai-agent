"""BM25 lexical index over immutable policy chunks."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from rank_bm25 import BM25Okapi

from .corpus import PolicyChunk, validate_category
from .tokenizer import KiwiTokenizer


@dataclass(frozen=True)
class BM25Result:
    chunk: PolicyChunk
    score: float
    rank: int


class BM25Index:
    def __init__(self, chunks: Sequence[PolicyChunk], tokenizer: KiwiTokenizer,
                 *, k1: float = 1.5, b: float = 0.75) -> None:
        self._chunks = tuple(chunks)
        self._tokenizer = tokenizer
        self._documents = tuple(tuple(tokenizer.tokenize_chunk(chunk)) for chunk in self._chunks)
        self._bm25 = BM25Okapi([list(tokens) for tokens in self._documents], k1=k1, b=b) \
            if any(self._documents) else None

    @property
    def size(self) -> int:
        return len(self._chunks)

    def search(self, query: str, top_k: int = 5, category: str | None = None) -> list[BM25Result]:
        if type(top_k) is not int or top_k < 0:
            raise ValueError("top_k must be a non-negative integer")
        validate_category(category)
        if top_k == 0 or self._bm25 is None:
            return []
        query_tokens = self._tokenizer.tokenize(query)
        if not query_tokens:
            return []
        query_terms = set(query_tokens)
        scores = self._bm25.get_scores(query_tokens)
        candidates = [
            (index, float(scores[index]))
            for index, document in enumerate(self._documents)
            if query_terms.intersection(document)
            and (category is None or category in self._chunks[index].categories)
        ]
        candidates.sort(key=lambda item: (-item[1], item[0]))
        return [BM25Result(self._chunks[index], score, rank)
                for rank, (index, score) in enumerate(candidates[:top_k], 1)]
