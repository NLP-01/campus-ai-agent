"""Sentence embedding index over immutable policy chunks."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, Sequence

import numpy as np

from .corpus import PolicyChunk


DEFAULT_MODEL_NAME = "intfloat/multilingual-e5-small"
DEFAULT_MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
DEFAULT_DOCUMENT_PREFIX = "passage: "
DEFAULT_QUERY_PREFIX = "query: "
_CACHE_SCHEMA_VERSION = 1
_CACHE_FILENAME = "policy_embeddings.npz"


class TextEncoder(Protocol):
    model_name: str
    model_revision: str
    dimension: int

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


def _validate_vector_matrix(vectors: np.ndarray, *, dimension: int, label: str) -> None:
    if vectors.ndim != 2 or vectors.shape[1] != dimension:
        raise ValueError(f"invalid embedding vector: {label} has shape {vectors.shape}")
    if not np.issubdtype(vectors.dtype, np.floating):
        raise ValueError(f"invalid embedding vector: {label} must have a floating dtype")
    if not np.isfinite(vectors).all():
        raise ValueError(f"invalid embedding vector: {label} contains NaN or Infinity")
    if vectors.shape[0] and np.any(np.linalg.norm(vectors, axis=1) == 0.0):
        raise ValueError(f"invalid embedding vector: {label} contains a zero vector")


def _normalize_vectors(vectors: np.ndarray, *, dimension: int, label: str) -> np.ndarray:
    values = np.asarray(vectors, dtype=np.float32)
    _validate_vector_matrix(values, dimension=dimension, label=label)
    if values.shape[0] == 0:
        return values.reshape(0, dimension)
    return values / np.linalg.norm(values, axis=1, keepdims=True)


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
        self._encoder = encoder or SentenceTransformerEncoder(
            model_name,
            model_revision,
            device=device,
            batch_size=batch_size,
        )
        if self._encoder.model_name != model_name or self._encoder.model_revision != model_revision:
            raise ValueError("encoder model identity does not match index configuration")
        self._dimension = int(self._encoder.dimension)
        if self._dimension <= 0:
            raise ValueError("embedding dimension must be positive")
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

    def search(self, query: str, top_k: int = 5) -> list[EmbeddingResult]:
        if top_k < 0:
            raise ValueError("top_k must be non-negative")
        if top_k == 0 or not query.strip() or not self._chunks:
            return []
        query_vector = _normalize_query(self._encoder.encode_query(query), dimension=self._dimension)
        scores = self._vectors @ query_vector
        order = np.argsort(-scores, kind="stable")[:top_k]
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
            "corpus_sha256": corpus_digest(self._chunks),
            "policy_ids": [chunk.policy_id for chunk in self._chunks],
            "embedding_count": len(self._chunks),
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
            except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
                pass
        vectors = self._build_vectors()
        if cache_path is not None:
            self._save_cache(cache_path, vectors)
        return vectors

    def _build_vectors(self) -> np.ndarray:
        if not self._chunks:
            return np.zeros((0, self._dimension), dtype=np.float32)
        raw_vectors = self._encoder.encode_documents(
            [build_document_text(chunk) for chunk in self._chunks]
        )
        return _normalize_vectors(raw_vectors, dimension=self._dimension, label="document embeddings")

    def _load_cache(self, cache_path: Path) -> np.ndarray:
        with np.load(cache_path, allow_pickle=False) as archive:
            vectors = np.asarray(archive["vectors"])
            policy_ids = [str(value) for value in archive["policy_ids"].tolist()]
            manifest = json.loads(str(np.asarray(archive["manifest_json"]).item()))
        expected = self._manifest()
        for key in expected:
            if manifest.get(key) != expected[key]:
                raise ValueError(f"cache manifest mismatch: {key}")
        if vectors.dtype != np.dtype(np.float32):
            raise ValueError("cache vectors must be float32")
        if policy_ids != expected["policy_ids"]:
            raise ValueError("cache policy IDs mismatch")
        _validate_vector_matrix(vectors, dimension=self._dimension, label="cached embeddings")
        if vectors.shape != (len(self._chunks), self._dimension):
            raise ValueError(f"cache vectors have invalid shape: {vectors.shape}")
        if vectors.shape[0] and not np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5):
            raise ValueError("cached embeddings are not L2 normalized")
        return vectors

    def _save_cache(self, cache_path: Path, vectors: np.ndarray) -> None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = cache_path.with_name(f".{cache_path.name}.tmp")
        manifest_json = json.dumps(self._manifest(), ensure_ascii=False, sort_keys=True)
        try:
            np.savez_compressed(
                temporary_path,
                vectors=vectors.astype(np.float32, copy=False),
                policy_ids=np.asarray([chunk.policy_id for chunk in self._chunks]),
                manifest_json=np.asarray(manifest_json),
            )
            generated_path = temporary_path.with_name(f"{temporary_path.name}.npz")
            os.replace(generated_path, cache_path)
        finally:
            for path in (temporary_path, temporary_path.with_name(f"{temporary_path.name}.npz")):
                if path.exists():
                    path.unlink()
