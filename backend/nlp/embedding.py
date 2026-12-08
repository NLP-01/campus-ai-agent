"""Sentence embedding index over immutable policy chunks."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, Sequence

import numpy as np

from .corpus import PolicyChunk, validate_category


DEFAULT_MODEL_NAME = "intfloat/multilingual-e5-small"
DEFAULT_MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
DEFAULT_DOCUMENT_PREFIX = "passage: "
DEFAULT_QUERY_PREFIX = "query: "
_CACHE_SCHEMA_VERSION = 3
_CACHE_FILENAME = "policy_embeddings.npz"
_SPLIT_STRATEGY = "semantic_units_then_token_windows"
_SPLIT_STRATEGY_VERSION = 2
_WINDOW_OVERLAP_TOKENS = 32
logger = logging.getLogger(__name__)


class TextEncoder(Protocol):
    model_name: str
    model_revision: str
    dimension: int
    tokenizer: Any
    max_seq_length: int

    def encode_documents(self, texts: Sequence[str]) -> np.ndarray:
        """Encode raw document strings into a two-dimensional matrix."""

    def encode_query(self, text: str) -> np.ndarray:
        """Encode one raw query string into a one-dimensional vector."""


class SentenceTransformerEncoder:
    """Small adapter that keeps model-specific behavior out of the index."""

    def __init__(
        self,
        model_name: str,
        model_revision: str,
        *,
        device: str,
        batch_size: int,
    ) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.model_revision = model_revision
        self._batch_size = batch_size
        self._model = SentenceTransformer(
            model_name,
            revision=model_revision,
            device=device,
            trust_remote_code=False,
        )
        get_dimension = getattr(self._model, "get_embedding_dimension", None)
        dimension = get_dimension() if get_dimension is not None else self._model.get_sentence_embedding_dimension()
        if dimension is None:
            raise ValueError("embedding model did not report a dimension")
        self.dimension = int(dimension)
        self.pooling_config = self._read_pooling_config()
        self.tokenizer_config = self._read_tokenizer_config()
        self.max_seq_length = int(self._model.max_seq_length)

    def _read_pooling_config(self) -> dict[str, Any]:
        pooling_modules = [
            module
            for _, module in self._model.named_modules()
            if module.__class__.__name__ == "Pooling"
        ]
        if not pooling_modules:
            return {"modules": []}
        pooling = pooling_modules[0]
        settings = {
            key: value
            for key, value in vars(pooling).items()
            if key.startswith("pooling_mode") or key == "include_prompt"
        }
        return {"class": pooling.__class__.__name__, "settings": settings}

    def _read_tokenizer_config(self) -> dict[str, Any]:
        tokenizer = self.tokenizer
        return {
            "name_or_path": str(getattr(tokenizer, "name_or_path", "")),
            "model_max_length": int(tokenizer.model_max_length),
            "padding_side": str(tokenizer.padding_side),
            "truncation_side": str(tokenizer.truncation_side),
            "is_fast": bool(getattr(tokenizer, "is_fast", False)),
            "special_tokens_map": dict(tokenizer.special_tokens_map),
        }

    @property
    def tokenizer(self) -> Any:
        """Expose the actual model tokenizer for corpus length inspection."""
        return self._model.tokenizer

    def encode_documents(self, texts: Sequence[str]) -> np.ndarray:
        inputs = [f"{DEFAULT_DOCUMENT_PREFIX}{text}" for text in texts]
        return np.asarray(
            self._model.encode(
                inputs,
                batch_size=self._batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=False,
            ),
            dtype=np.float32,
        )

    def encode_query(self, text: str) -> np.ndarray:
        return np.asarray(
            self._model.encode(
                f"{DEFAULT_QUERY_PREFIX}{text}",
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=False,
            ),
            dtype=np.float32,
        )


@dataclass(frozen=True)
class EmbeddingResult:
    chunk: PolicyChunk
    score: float
    rank: int


def build_document_text(chunk: PolicyChunk) -> str:
    """Build raw document input; Korean tokenization is intentionally omitted."""
    return f"{chunk.section} {chunk.text}"


@dataclass(frozen=True)
class _EmbeddingChunk:
    source_index: int
    policy_id: str
    ordinal: int
    text: str
    token_count: int
    char_start: int
    char_end: int


def _build_embedding_input(section: str, text: str) -> str:
    return f"{DEFAULT_DOCUMENT_PREFIX}{section} {text}"


def _tokenize_input(tokenizer: Any, text: str) -> tuple[list[Any], list[tuple[int, int]]]:
    encoded = tokenizer(
        text,
        add_special_tokens=True,
        truncation=False,
        return_offsets_mapping=True,
        verbose=False,
    )
    input_ids = encoded["input_ids"]
    offsets = encoded.get("offset_mapping")
    if offsets is None:
        raise ValueError("encoder tokenizer must provide offset_mapping")
    return list(input_ids), [(int(start), int(end)) for start, end in offsets]


def _input_token_count(encoder: TextEncoder, section: str, text: str) -> int:
    input_text = _build_embedding_input(section, text)
    input_ids, _ = _tokenize_input(encoder.tokenizer, input_text)
    return len(input_ids)


def _split_spans(text: str, pattern: re.Pattern[str]) -> list[tuple[int, int]]:
    boundaries = {0, len(text)}
    boundaries.update(match.start() for match in pattern.finditer(text))
    ordered = sorted(boundaries)
    return [(start, end) for start, end in zip(ordered, ordered[1:]) if start < end]


_PRIMARY_BOUNDARIES = re.compile(
    r"(?<=\n)|(?=[①②③④⑤⑥⑦⑧⑨⑩]|(?<!\d)\d+\.\s|[-•]\s)"
)
# Do not treat ``1.`` or ``14.`` item markers, decimal points, or dates as
# sentence endings.  The complete item marker must remain with its body.
_SENTENCE_BOUNDARIES = re.compile(r"(?<!\d[.!?])(?<=[.!?。！？])(?=\s|$)")


def _semantic_spans(text: str) -> list[tuple[int, int]]:
    primary = _split_spans(text, _PRIMARY_BOUNDARIES)
    result: list[tuple[int, int]] = []
    for start, end in primary:
        local_spans = _split_spans(text[start:end], _SENTENCE_BOUNDARIES)
        result.extend((start + local_start, start + local_end) for local_start, local_end in local_spans)
    return result


def _content_token_offsets(
    encoder: TextEncoder,
    section: str,
    text: str,
) -> list[tuple[int, int]]:
    input_text = _build_embedding_input(section, text)
    input_ids, offsets = _tokenize_input(encoder.tokenizer, input_text)
    header_length = len(DEFAULT_DOCUMENT_PREFIX) + len(section) + 1
    content_offsets = [
        (max(0, start - header_length), max(0, end - header_length))
        for token_id, (start, end) in zip(input_ids, offsets)
        if end > header_length
    ]
    if not content_offsets:
        raise ValueError("long embedding unit contains no token offsets")
    return content_offsets


def _split_by_token_windows(
    encoder: TextEncoder,
    section: str,
    text: str,
    char_start: int,
    *,
    overlap_tokens: int = _WINDOW_OVERLAP_TOKENS,
) -> list[tuple[str, int, int, int]]:
    offsets = _content_token_offsets(encoder, section, text)
    windows: list[tuple[str, int, int, int]] = []
    start_token = 0
    while start_token < len(offsets):
        start_char = 0 if start_token == 0 else offsets[start_token][0]
        end_token = start_token
        best_end = None
        while end_token < len(offsets):
            candidate_end = len(text) if end_token == len(offsets) - 1 else offsets[end_token + 1][0]
            candidate = text[start_char:candidate_end]
            count = _input_token_count(encoder, section, candidate)
            if count > encoder.max_seq_length:
                break
            best_end = (candidate_end, count)
            end_token += 1
        if best_end is None:
            raise ValueError("unable to create an embedding window within max_seq_length")
        end_char, count = best_end
        windows.append((text[start_char:end_char], char_start + start_char, char_start + end_char, count))
        if end_token >= len(offsets):
            break
        next_start = max(start_token + 1, end_token - overlap_tokens)
        if next_start <= start_token:
            raise ValueError("embedding window did not advance")
        start_token = next_start
    return windows


def _build_embedding_chunks(
    chunks: Sequence[PolicyChunk],
    encoder: TextEncoder,
) -> tuple[_EmbeddingChunk, ...]:
    embedding_chunks: list[_EmbeddingChunk] = []
    for source_index, chunk in enumerate(chunks):
        whole_document_token_count = _input_token_count(encoder, chunk.section, chunk.text)
        if whole_document_token_count <= encoder.max_seq_length:
            pieces = [(chunk.text, 0, len(chunk.text), whole_document_token_count)]
        else:
            pieces: list[tuple[str, int, int, int]] = []
            current_start: int | None = None
            current_end: int | None = None
            for unit_start, unit_end in _semantic_spans(chunk.text):
                unit = chunk.text[unit_start:unit_end]
                if _input_token_count(encoder, chunk.section, unit) > encoder.max_seq_length:
                    if current_start is not None and current_end is not None:
                        current = chunk.text[current_start:current_end]
                        pieces.append((current, current_start, current_end, _input_token_count(encoder, chunk.section, current)))
                        current_start = current_end = None
                    pieces.extend(_split_by_token_windows(encoder, chunk.section, unit, unit_start))
                    continue
                candidate_start = unit_start if current_start is None else current_start
                candidate = chunk.text[candidate_start:unit_end]
                if _input_token_count(encoder, chunk.section, candidate) <= encoder.max_seq_length:
                    current_start = candidate_start
                    current_end = unit_end
                else:
                    current = chunk.text[current_start:current_end] if current_start is not None else ""
                    if current:
                        pieces.append((current, current_start, current_end, _input_token_count(encoder, chunk.section, current)))
                    current_start, current_end = unit_start, unit_end
            if current_start is not None and current_end is not None:
                current = chunk.text[current_start:current_end]
                pieces.append((current, current_start, current_end, _input_token_count(encoder, chunk.section, current)))
        previous_end = 0
        for ordinal, (text, char_start, char_end, token_count) in enumerate(pieces):
            if char_start > previous_end:
                raise ValueError(f"embedding chunks lost source characters for {chunk.policy_id}")
            previous_end = max(previous_end, char_end)
            embedding_chunks.append(_EmbeddingChunk(source_index, chunk.policy_id, ordinal, text, token_count, char_start, char_end))
        if previous_end != len(chunk.text):
            raise ValueError(f"embedding chunks do not cover source text for {chunk.policy_id}")
    return tuple(embedding_chunks)


def _subchunk_digest(chunks: Sequence[_EmbeddingChunk]) -> str:
    payload = [
        {
            "source_index": chunk.source_index,
            "policy_id": chunk.policy_id,
            "ordinal": chunk.ordinal,
            "text": chunk.text,
            "token_count": chunk.token_count,
            "char_start": chunk.char_start,
            "char_end": chunk.char_end,
        }
        for chunk in chunks
    ]
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _validate_vector_matrix(
    vectors: np.ndarray,
    *,
    dimension: int,
    label: str,
    expected_rows: int | None = None,
) -> None:
    if vectors.ndim != 2 or vectors.shape[1] != dimension:
        raise ValueError(f"invalid embedding vector: {label} has shape {vectors.shape}")
    if expected_rows is not None and vectors.shape[0] != expected_rows:
        raise ValueError(
            f"invalid embedding vector: {label} has {vectors.shape[0]} rows; "
            f"expected {expected_rows}"
        )
    if not np.issubdtype(vectors.dtype, np.floating):
        raise ValueError(f"invalid embedding vector: {label} must have a floating dtype")
    if not np.isfinite(vectors).all():
        raise ValueError(f"invalid embedding vector: {label} contains NaN or Infinity")
    norms = np.linalg.norm(vectors.astype(np.float64), axis=1)
    if vectors.shape[0] and (not np.isfinite(norms).all() or np.any(norms == 0.0)):
        raise ValueError(f"invalid embedding vector: {label} contains a zero vector")


def _validate_normalized_vectors(vectors: np.ndarray, *, label: str) -> None:
    norms = np.linalg.norm(vectors.astype(np.float64), axis=1)
    if vectors.shape[0] and (
        not np.isfinite(norms).all()
        or np.any(norms == 0.0)
        or not np.allclose(norms, 1.0, atol=1e-5)
    ):
        raise ValueError(f"invalid embedding vector: {label} is not L2 normalized")


def _normalize_vectors(
    vectors: np.ndarray,
    *,
    dimension: int,
    label: str,
    expected_rows: int | None = None,
) -> np.ndarray:
    values = np.asarray(vectors, dtype=np.float32)
    _validate_vector_matrix(
        values,
        dimension=dimension,
        label=label,
        expected_rows=expected_rows,
    )
    if values.shape[0] == 0:
        return values.reshape(0, dimension)
    norms = np.linalg.norm(values.astype(np.float64), axis=1, keepdims=True)
    normalized = (values.astype(np.float64) / norms).astype(np.float32)
    _validate_vector_matrix(normalized, dimension=dimension, label=f"normalized {label}")
    _validate_normalized_vectors(normalized, label=f"normalized {label}")
    return normalized


def _normalize_query(vector: np.ndarray, *, dimension: int) -> np.ndarray:
    values = np.asarray(vector, dtype=np.float32)
    if values.ndim != 1:
        raise ValueError(f"query embedding has invalid shape: {values.shape}")
    matrix = values.reshape(1, -1)
    normalized = _normalize_vectors(matrix, dimension=dimension, label="query embedding")
    return normalized[0]


def corpus_digest(chunks: Sequence[PolicyChunk]) -> str:
    payload = [
        {
            "policy_id": chunk.policy_id,
            "version": chunk.version,
            "regulation": chunk.regulation,
            "section": chunk.section,
            "categories": list(chunk.categories),
            "text": chunk.text,
            "metadata": dict(chunk.metadata),
        }
        for chunk in chunks
    ]
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


class EmbeddingIndex:
    def __init__(
        self,
        chunks: Sequence[PolicyChunk],
        *,
        model_name: str = DEFAULT_MODEL_NAME,
        model_revision: str = DEFAULT_MODEL_REVISION,
        cache_dir: Path | None = None,
        device: str = "cpu",
        batch_size: int = 32,
        encoder: TextEncoder | None = None,
    ) -> None:
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        self._chunks = tuple(chunks)
        self._model_name = model_name
        self._model_revision = model_revision
        self._cache_dir = None if cache_dir is None else Path(cache_dir)
        self._cache_rebuild_reason: str | None = None
        if encoder is None:
            encoder = SentenceTransformerEncoder(
                model_name,
                model_revision,
                device=device,
                batch_size=batch_size,
            )
        self._encoder = encoder
        if self._encoder.model_name != model_name or self._encoder.model_revision != model_revision:
            raise ValueError("encoder model identity does not match index configuration")
        self._dimension = int(self._encoder.dimension)
        if self._dimension <= 0:
            raise ValueError("embedding dimension must be positive")
        self._embedding_chunks = _build_embedding_chunks(self._chunks, self._encoder)
        self._source_indices = np.asarray(
            [chunk.source_index for chunk in self._embedding_chunks],
            dtype=np.int64,
        )
        self._subchunk_ordinals = np.asarray(
            [chunk.ordinal for chunk in self._embedding_chunks],
            dtype=np.int64,
        )
        self._vectors = self._load_or_build_vectors()

    @property
    def size(self) -> int:
        return len(self._chunks)

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def model_revision(self) -> str:
        return self._model_revision

    def search(self, query: str, top_k: int = 5, category: str | None = None) -> list[EmbeddingResult]:
        if type(top_k) is not int or top_k < 0:
            raise ValueError("top_k must be a non-negative integer")
        validate_category(category)
        if top_k == 0 or not query.strip() or not self._chunks:
            return []
        query_vector = _normalize_query(self._encoder.encode_query(query), dimension=self._dimension)
        subchunk_scores = self._vectors @ query_vector
        scores = np.full(len(self._chunks), -np.inf, dtype=np.float32)
        np.maximum.at(scores, self._source_indices, subchunk_scores)
        eligible = np.asarray(
            [index for index, chunk in enumerate(self._chunks)
             if category is None or category in chunk.categories],
            dtype=np.int64,
        )
        order = eligible[np.argsort(-scores[eligible], kind="stable")[:top_k]]
        return [
            EmbeddingResult(self._chunks[int(index)], float(scores[index]), rank)
            for rank, index in enumerate(order, 1)
        ]

    def _manifest(self) -> dict[str, Any]:
        return {
            "schema_version": _CACHE_SCHEMA_VERSION,
            "model_name": self._model_name,
            "model_revision": self._model_revision,
            "encoder_model_name": self._encoder.model_name,
            "encoder_model_revision": self._encoder.model_revision,
            "dimension": self._dimension,
            "dtype": "float32",
            "normalized": True,
            "normalization": "l2",
            "document_prefix": DEFAULT_DOCUMENT_PREFIX,
            "query_prefix": DEFAULT_QUERY_PREFIX,
            "pooling": getattr(self._encoder, "pooling_config", {"mode": "unknown"}),
            "tokenizer": getattr(self._encoder, "tokenizer_config", {"mode": "unknown"}),
            "max_seq_length": self._encoder.max_seq_length,
            "section_included": True,
            "split_strategy": _SPLIT_STRATEGY,
            "split_strategy_version": _SPLIT_STRATEGY_VERSION,
            "window_overlap_tokens": _WINDOW_OVERLAP_TOKENS,
            "corpus_sha256": corpus_digest(self._chunks),
            "subchunk_sha256": _subchunk_digest(self._embedding_chunks),
            "policy_ids": [chunk.policy_id for chunk in self._chunks],
            "source_document_count": len(self._chunks),
            "embedding_count": len(self._embedding_chunks),
        }

    def _cache_path(self) -> Path | None:
        if self._cache_dir is None:
            return None
        return self._cache_dir / _CACHE_FILENAME

    def _load_or_build_vectors(self) -> np.ndarray:
        cache_path = self._cache_path()
        if cache_path is not None and cache_path.exists():
            try:
                return self._load_cache(cache_path)
            except (
                OSError,
                KeyError,
                TypeError,
                ValueError,
                json.JSONDecodeError,
                zipfile.BadZipFile,
            ) as error:
                self._cache_rebuild_reason = f"{type(error).__name__}: {error}"
                logger.info("rebuilding invalid embedding cache %s: %s", cache_path, error)
        vectors = self._build_vectors()
        if cache_path is not None:
            self._save_cache(cache_path, vectors)
        return vectors

    def _build_vectors(self) -> np.ndarray:
        if not self._embedding_chunks:
            return np.zeros((0, self._dimension), dtype=np.float32)
        raw_vectors = self._encoder.encode_documents(
            [f"{self._chunks[item.source_index].section} {item.text}" for item in self._embedding_chunks]
        )
        return _normalize_vectors(
            raw_vectors,
            dimension=self._dimension,
            label="document embeddings",
            expected_rows=len(self._embedding_chunks),
        )

    def _load_cache(self, cache_path: Path) -> np.ndarray:
        with np.load(cache_path, allow_pickle=False) as archive:
            vectors = np.asarray(archive["vectors"])
            source_indices = np.asarray(archive["source_indices"])
            subchunk_ordinals = np.asarray(archive["subchunk_ordinals"])
            manifest = json.loads(str(np.asarray(archive["manifest_json"]).item()))
        if not isinstance(manifest, dict):
            raise ValueError("cache manifest must be a JSON object")
        expected = self._manifest()
        for key in expected:
            if manifest.get(key) != expected[key]:
                raise ValueError(f"cache manifest mismatch: {key}")
        if vectors.dtype != np.dtype(np.float32):
            raise ValueError("cache vectors must be float32")
        if source_indices.dtype != np.dtype(np.int64) or subchunk_ordinals.dtype != np.dtype(np.int64):
            raise ValueError("cache mapping arrays must be int64")
        if not np.array_equal(source_indices, self._source_indices):
            raise ValueError("cache source index mapping mismatch")
        if not np.array_equal(subchunk_ordinals, self._subchunk_ordinals):
            raise ValueError("cache subchunk ordinal mapping mismatch")
        _validate_vector_matrix(
            vectors,
            dimension=self._dimension,
            label="cached embeddings",
            expected_rows=len(self._embedding_chunks),
        )
        _validate_normalized_vectors(vectors, label="cached embeddings")
        return vectors

    def _save_cache(self, cache_path: Path, vectors: np.ndarray) -> None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_json = json.dumps(self._manifest(), ensure_ascii=False, sort_keys=True)
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{cache_path.name}.",
            suffix=".npz",
            dir=cache_path.parent,
        )
        os.close(file_descriptor)
        temporary_path = Path(temporary_name)
        try:
            np.savez_compressed(
                temporary_path,
                vectors=vectors.astype(np.float32, copy=False),
                source_indices=self._source_indices,
                subchunk_ordinals=self._subchunk_ordinals,
                manifest_json=np.asarray(manifest_json),
            )
            os.replace(temporary_path, cache_path)
        finally:
            temporary_path.unlink(missing_ok=True)
