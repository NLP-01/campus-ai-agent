"""Sentence embedding index over immutable policy chunks."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, Sequence

import numpy as np

from .corpus import PolicyChunk


DEFAULT_MODEL_NAME = "intfloat/multilingual-e5-small"
DEFAULT_MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
DEFAULT_DOCUMENT_PREFIX = "passage: "
DEFAULT_QUERY_PREFIX = "query: "
_CACHE_SCHEMA_VERSION = 2
_CACHE_FILENAME = "policy_embeddings.npz"
logger = logging.getLogger(__name__)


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
            "pooling": getattr(self._encoder, "pooling_config", {"mode": "unknown"}),
            "tokenizer": getattr(self._encoder, "tokenizer_config", {"mode": "unknown"}),
            "max_seq_length": getattr(self._encoder, "max_seq_length", None),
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
        if not self._chunks:
            return np.zeros((0, self._dimension), dtype=np.float32)
        raw_vectors = self._encoder.encode_documents(
            [build_document_text(chunk) for chunk in self._chunks]
        )
        return _normalize_vectors(
            raw_vectors,
            dimension=self._dimension,
            label="document embeddings",
            expected_rows=len(self._chunks),
        )

    def _load_cache(self, cache_path: Path) -> np.ndarray:
        with np.load(cache_path, allow_pickle=False) as archive:
            vectors = np.asarray(archive["vectors"])
            policy_ids = [str(value) for value in archive["policy_ids"].tolist()]
            manifest = json.loads(str(np.asarray(archive["manifest_json"]).item()))
        if not isinstance(manifest, dict):
            raise ValueError("cache manifest must be a JSON object")
        expected = self._manifest()
        for key in expected:
            if manifest.get(key) != expected[key]:
                raise ValueError(f"cache manifest mismatch: {key}")
        if vectors.dtype != np.dtype(np.float32):
            raise ValueError("cache vectors must be float32")
        if policy_ids != expected["policy_ids"]:
            raise ValueError("cache policy IDs mismatch")
        _validate_vector_matrix(
            vectors,
            dimension=self._dimension,
            label="cached embeddings",
            expected_rows=len(self._chunks),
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
                policy_ids=np.asarray([chunk.policy_id for chunk in self._chunks]),
                manifest_json=np.asarray(manifest_json),
            )
            os.replace(temporary_path, cache_path)
        finally:
            temporary_path.unlink(missing_ok=True)
