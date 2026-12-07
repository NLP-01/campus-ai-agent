"""Kiwi tokenization shared by lexical retrieval and future search indexes."""
from __future__ import annotations

from collections.abc import Collection

from kiwipiepy import Kiwi

from .corpus import PolicyChunk


DEFAULT_ALLOWED_POS = frozenset({
    "NNG", "NNP", "NNB", "NP", "NR", "SL", "SH", "SN", "VV", "VA", "VX", "XR", "MAG", "W_SERIAL",
})


class KiwiTokenizer:
    def __init__(self, kiwi: Kiwi | None = None,
                 allowed_pos: Collection[str] = DEFAULT_ALLOWED_POS) -> None:
        self._kiwi = Kiwi() if kiwi is None else kiwi
        self._allowed_pos = frozenset(allowed_pos)

    def tokenize(self, text: str) -> list[str]:
        if not text.strip():
            return []
        return [token.form.lower() if token.tag == "SL" else token.form
                for token in self._kiwi.tokenize(text)
                if token.tag in self._allowed_pos]

    def tokenize_chunk(self, chunk: PolicyChunk) -> list[str]:
        return self.tokenize(f"{chunk.section} {chunk.text}")
