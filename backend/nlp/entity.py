"""Entity resolution for courses and scholarships.

This module deliberately does not reuse :class:`PolicyChunk`.  Policy search
returns evidence documents, while this module returns identifiers for database
objects.  The resolver keeps the policy search implementation unchanged and
reuses only its tokenizer, E5 encoder adapter, and RRF convention.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Callable, Literal, Protocol, Sequence

import numpy as np
from rank_bm25 import BM25Okapi

from backend.services import courses as course_service
from backend.services import scholarships as scholarship_service
from backend.services.contracts import CourseRef, ServiceContext, ScholarshipSummary

from .embedding import (
    DEFAULT_DOCUMENT_PREFIX,
    DEFAULT_MODEL_NAME,
    DEFAULT_MODEL_REVISION,
    SentenceTransformerEncoder,
    TextEncoder,
)
from .tokenizer import KiwiTokenizer


RRF_K = 60
DEFAULT_ENTITY_RELEVANCE_THRESHOLD = 0.84
ENTITY_SETTINGS_PATH = Path(__file__).resolve().with_name("entity_settings.json")


class EntityType(StrEnum):
    COURSE = "course"
    SCHOLARSHIP = "scholarship"


class ResolutionStatus(StrEnum):
    RESOLVED = "RESOLVED"
    AMBIGUOUS_ENTITY = "AMBIGUOUS_ENTITY"
    NOT_FOUND = "NOT_FOUND"


class EntitySettingsError(ValueError):
    """Raised when the Entity Resolver settings file is missing or invalid."""


@dataclass(frozen=True)
class ResolutionThresholds:
    """Optional semantic resolution settings.

    Semantic auto-resolution is disabled unless ``enable_semantic_resolution``
    is explicitly set to ``True``. ``None`` means that semantic results are
    not auto-resolved by that criterion. Exact and alias matches do not need
    these settings.
    """

    relevance_threshold: float | None = DEFAULT_ENTITY_RELEVANCE_THRESHOLD
    resolution_threshold: float | None = None
    min_margin: float | None = None
    enable_semantic_resolution: bool = False

    def __post_init__(self) -> None:
        values = (
            (self.relevance_threshold, "relevance_threshold"),
            (self.resolution_threshold, "resolution_threshold"),
            (self.min_margin, "min_margin"),
        )
        if not isinstance(self.enable_semantic_resolution, bool):
            raise TypeError("enable_semantic_resolution must be a bool")
        for value, name in values:
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
                raise TypeError(f"{name} must be a number or None")
        for value, name in values[:2]:
            if value is not None and not -1.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between -1 and 1")
        if self.min_margin is not None and not 0.0 <= self.min_margin <= 2.0:
            raise ValueError("min_margin must be between 0 and 2")
        if (self.resolution_threshold is not None and self.relevance_threshold is None):
            raise ValueError("resolution_threshold requires relevance_threshold")
        if (self.resolution_threshold is not None and self.resolution_threshold < self.relevance_threshold):
            raise ValueError("resolution_threshold must be at least relevance_threshold")


def load_entity_settings(path: Path | None = None) -> ResolutionThresholds:
    """Load and validate Entity Resolver settings independent of the cwd."""
    settings_path = path or ENTITY_SETTINGS_PATH
    try:
        payload = json.loads(settings_path.read_text(encoding="utf-8"))
    except OSError as error:
        raise EntitySettingsError(f"cannot read Entity Resolver settings: {settings_path}") from error
    except json.JSONDecodeError as error:
        raise EntitySettingsError(f"invalid Entity Resolver settings JSON: {settings_path}") from error
    if not isinstance(payload, dict):
        raise EntitySettingsError("Entity Resolver settings must be a JSON object")

    required = {
        "relevance_threshold",
        "enable_semantic_resolution",
        "resolution_threshold",
        "min_margin",
    }
    if set(payload) != required:
        raise EntitySettingsError("Entity Resolver settings must contain exactly the required keys")
    try:
        return ResolutionThresholds(**payload)
    except (TypeError, ValueError) as error:
        raise EntitySettingsError(f"invalid Entity Resolver settings values: {settings_path}") from error


@dataclass(frozen=True)
class EntityDocument:
    entity_type: EntityType
    entity_id: int
    canonical_name: str
    aliases: tuple[str, ...] = ()
    course_code: str | None = None
    section: str | None = None
    term_id: str | None = None

    @property
    def searchable_text(self) -> str:
        values = [self.canonical_name, *self.aliases, self.course_code, self.section, self.term_id]
        return " ".join(value for value in values if value)


@dataclass(frozen=True)
class EntityCandidate:
    entity_type: EntityType
    entity_id: int
    canonical_name: str
    aliases: tuple[str, ...]
    course_code: str | None = None
    section: str | None = None
    term_id: str | None = None
    cosine_score: float | None = None
    margin: float | None = None
    rrf_score: float | None = None
    match_method: str | None = None

    @classmethod
    def from_document(cls, document: EntityDocument, **scores: object) -> "EntityCandidate":
        return cls(
            entity_type=document.entity_type,
            entity_id=document.entity_id,
            canonical_name=document.canonical_name,
            aliases=document.aliases,
            course_code=document.course_code,
            section=document.section,
            term_id=document.term_id,
            **scores,
        )

    def to_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "entity_type": self.entity_type.value,
            "entity_id": self.entity_id,
            "canonical_name": self.canonical_name,
            "aliases": list(self.aliases),
        }
        for key, value in (
            ("course_code", self.course_code), ("section", self.section), ("term_id", self.term_id),
            ("cosine_score", self.cosine_score), ("margin", self.margin),
            ("rrf_score", self.rrf_score), ("match_method", self.match_method),
        ):
            if value is not None:
                result[key] = value
        if self.entity_type is EntityType.COURSE:
            result["course_id"] = result.pop("entity_id")
            result["course_name"] = result.pop("canonical_name")
        elif self.entity_type is EntityType.SCHOLARSHIP:
            result["scholarship_id"] = result.pop("entity_id")
            result["name"] = result.pop("canonical_name")
        return result


@dataclass(frozen=True)
class ResolutionResult:
    status: ResolutionStatus
    resolved: EntityCandidate | None = None
    candidates: tuple[EntityCandidate, ...] = ()
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.status is ResolutionStatus.RESOLVED:
            if self.resolved is None or self.candidates:
                raise ValueError("RESOLVED requires one resolved entity and no candidates")
        elif self.status is ResolutionStatus.AMBIGUOUS_ENTITY:
            if self.resolved is not None or not self.candidates:
                raise ValueError("AMBIGUOUS_ENTITY requires candidates and no resolved entity")
        elif self.status is ResolutionStatus.NOT_FOUND:
            if self.resolved is not None or self.candidates:
                raise ValueError("NOT_FOUND cannot contain an entity or candidates")
        else:
            raise ValueError("unknown resolution status")

    def to_dict(self) -> dict[str, object]:
        result: dict[str, object] = {"status": self.status.value}
        if self.resolved is not None:
            result["entity"] = self.resolved.to_dict()
        if self.candidates:
            result["candidates"] = [candidate.to_dict() for candidate in self.candidates]
        if self.status is ResolutionStatus.AMBIGUOUS_ENTITY:
            result["requires_user_selection"] = True
        if self.reason is not None:
            result["reason"] = self.reason
        return result


class EncoderFactory(Protocol):
    def __call__(self) -> TextEncoder: ...


def normalize_text(value: str) -> str:
    """Normalize comparable text without deleting meaningful digits or codes."""
    if not isinstance(value, str):
        raise TypeError("value must be a string")
    value = unicodedata.normalize("NFKC", value).strip().casefold()
    return re.sub(r"\s+", " ", value)


def compact_text(value: str) -> str:
    """Comparison form for names and codes; significant characters remain."""
    return normalize_text(value).replace(" ", "")


_SECTION_LABEL_RE = re.compile(r"(?<!\d)(\d{1,2})\s*(?:분반|반)\b", re.IGNORECASE)
_SECTION_SUFFIX_RE = re.compile(r"(?:section\s*|[-/]\s*)(\d{1,2})(?:\s*$|\s+)", re.IGNORECASE)
_BARE_SECTION_RE = re.compile(r"^\s*(\d{1,2})\s*(?:분반|반)?\s*$", re.IGNORECASE)
_COURSE_CODE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2,}\s*-?\s*\d{2,4})(?![A-Za-z0-9])", re.IGNORECASE)
_TERM_RE = re.compile(r"(?<!\d)(20\d{2}-[12])(?!\d)")


@dataclass(frozen=True)
class _QueryConstraints:
    code: str | None = None
    section: str | None = None
    term_id: str | None = None

    @property
    def has_explicit_scope(self) -> bool:
        return any((self.code, self.section, self.term_id))


def _constraints(query: str) -> _QueryConstraints:
    query = normalize_text(query)
    code_match = _COURSE_CODE_RE.search(query)
    section_match = _SECTION_LABEL_RE.search(query)
    section = section_match.group(1) if section_match else None
    if section is None and code_match:
        suffix_match = _SECTION_SUFFIX_RE.search(query)
        section = suffix_match.group(1) if suffix_match else None
    if section is None and code_match:
        tail_match = _BARE_SECTION_RE.match(query[code_match.end():])
        section = tail_match.group(1) if tail_match else None
    term_match = _TERM_RE.search(query)
    code = compact_text(code_match.group(1)) if code_match else None
    return _QueryConstraints(code, section.zfill(2) if section else None, term_match.group(1) if term_match else None)


def _matches_constraints(document: EntityDocument, constraints: _QueryConstraints) -> bool:
    if constraints.code and compact_text(document.course_code or "") != constraints.code:
        return False
    if constraints.section and document.section != constraints.section:
        return False
    if constraints.term_id and document.term_id != constraints.term_id:
        return False
    return True


COURSE_ALIASES: dict[str, tuple[str, ...]] = {
    "인공지능개론": ("AI개론",),
    "자연어처리": ("NLP",),
    "머신러닝": ("기계학습", "ML"),
}

SCHOLARSHIP_ALIASES: dict[str, tuple[str, ...]] = {
    "면학A장학금": ("면학A",),
    "면학B장학금": ("면학B",),
}


def _aliases(name: str, mapping: dict[str, tuple[str, ...]]) -> tuple[str, ...]:
    return mapping.get(name, ())


def course_documents(courses: Sequence[CourseRef]) -> tuple[EntityDocument, ...]:
    return tuple(EntityDocument(
        EntityType.COURSE,
        course["course_id"],
        course["course_name"],
        _aliases(course["course_name"], COURSE_ALIASES),
        course["course_code"],
        course["section"],
        course["term_id"],
    ) for course in courses)


def scholarship_documents(items: Sequence[ScholarshipSummary]) -> tuple[EntityDocument, ...]:
    return tuple(EntityDocument(
        EntityType.SCHOLARSHIP,
        item["scholarship_id"],
        item["name"],
        _aliases(item["name"], SCHOLARSHIP_ALIASES),
        term_id=item["target_term_id"],
    ) for item in items)


def _exact_matches(query: str, documents: Sequence[EntityDocument]) -> tuple[EntityDocument, ...]:
    return tuple(document for document, _ in _exact_match_details(query, documents))


def _exact_match_details(
    query: str, documents: Sequence[EntityDocument]
) -> tuple[tuple[EntityDocument, str], ...]:
    normalized = compact_text(query)
    constraints = _constraints(query)
    residual = normalized
    for value in (constraints.code, constraints.term_id, constraints.section):
        if value:
            residual = residual.replace(compact_text(value), "")
    matches: list[tuple[EntityDocument, str]] = []
    for document in documents:
        if not _matches_constraints(document, constraints):
            continue
        canonical = compact_text(document.canonical_name)
        aliases = {compact_text(alias) for alias in document.aliases}
        code = compact_text(document.course_code or "")
        canonical_match = normalized == canonical or residual == canonical
        code_match = bool(constraints.code and code == constraints.code)
        alias_match = normalized in aliases or residual in aliases
        if canonical_match:
            matches.append((document, "canonical_exact"))
        elif code_match:
            matches.append((document, "code_exact"))
        elif alias_match:
            matches.append((document, "alias_exact"))
    return tuple(matches)


def _tokenize_document(tokenizer: KiwiTokenizer, document: EntityDocument) -> list[str]:
    return tokenizer.tokenize(document.searchable_text)


def _normalize_vectors(vectors: np.ndarray) -> np.ndarray:
    values = np.asarray(vectors, dtype=np.float32)
    if values.ndim != 2:
        raise ValueError("document embeddings must be a matrix")
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise ValueError("document embeddings must not contain zero vectors")
    return values / norms


@dataclass(frozen=True)
class _HybridScore:
    document: EntityDocument
    rrf_score: float
    rrf_rank: int
    bm25_score: float | None
    bm25_rank: int | None
    cosine_score: float
    cosine_rank: int


def _rrf(
    documents: Sequence[EntityDocument],
    lexical: Sequence[tuple[int, float]],
    semantic: Sequence[tuple[int, float]],
) -> list[_HybridScore]:
    scores: dict[int, float] = {}
    bm25_data = {entity_id: (score, rank) for rank, (entity_id, score) in enumerate(lexical, 1)}
    cosine_data = {entity_id: (score, rank) for rank, (entity_id, score) in enumerate(semantic, 1)}
    by_id = {document.entity_id: document for document in documents}
    for ranked in (lexical, semantic):
        for rank, (entity_id, _) in enumerate(ranked, 1):
            scores[entity_id] = scores.get(entity_id, 0.0) + 1.0 / (RRF_K + rank)
    ordered = sorted(scores, key=lambda entity_id: (-scores[entity_id], entity_id))
    return [
        _HybridScore(
            by_id[entity_id], scores[entity_id], rank,
            bm25_data.get(entity_id, (None, None))[0], bm25_data.get(entity_id, (None, None))[1],
            cosine_data[entity_id][0], cosine_data[entity_id][1],
        )
        for rank, entity_id in enumerate(ordered, 1)
        if entity_id in cosine_data
    ]


class EntityResolver:
    """Resolve database entities while keeping authorization outside the index."""

    def __init__(
        self,
        *,
        tokenizer: KiwiTokenizer | None = None,
        encoder: TextEncoder | None = None,
        encoder_factory: EncoderFactory | None = None,
        thresholds: ResolutionThresholds | None = None,
        settings_path: Path | None = None,
        candidate_k: int = 20,
    ) -> None:
        if type(candidate_k) is not int or candidate_k <= 0:
            raise ValueError("candidate_k must be a positive integer")
        if encoder is not None and encoder_factory is not None:
            raise ValueError("provide encoder or encoder_factory, not both")
        self._tokenizer = tokenizer or KiwiTokenizer()
        self._encoder = encoder
        self._encoder_factory = encoder_factory or self._default_encoder
        self._thresholds = thresholds if thresholds is not None else load_entity_settings(settings_path)
        self._candidate_k = candidate_k
        self._document_vectors: dict[tuple[str, str, str], np.ndarray] = {}

    @staticmethod
    def _default_encoder() -> TextEncoder:
        return SentenceTransformerEncoder(
            DEFAULT_MODEL_NAME,
            DEFAULT_MODEL_REVISION,
            device="cpu",
            batch_size=32,
        )

    def _get_encoder(self) -> TextEncoder:
        if self._encoder is None:
            self._encoder = self._encoder_factory()
        return self._encoder

    def resolve_course(self, conn, ctx: ServiceContext, query: str) -> ResolutionResult:
        documents = course_documents(course_service.get_my_courses(conn, ctx))
        return self.resolve(query, documents)

    def resolve_scholarship(self, conn, ctx: ServiceContext, query: str) -> ResolutionResult:
        documents = scholarship_documents(scholarship_service.list(conn, ctx))
        return self.resolve(query, documents)

    def resolve(self, query: str, documents: Sequence[EntityDocument]) -> ResolutionResult:
        if not isinstance(query, str) or not query.strip():
            return ResolutionResult(ResolutionStatus.NOT_FOUND, reason="EMPTY_QUERY")
        scoped = tuple(document for document in documents if _matches_constraints(document, _constraints(query)))
        if not scoped:
            return ResolutionResult(ResolutionStatus.NOT_FOUND, reason="NO_CANDIDATE")

        exact = _exact_match_details(query, scoped)
        if len(exact) == 1:
            document, method = exact[0]
            return ResolutionResult(
                ResolutionStatus.RESOLVED,
                resolved=EntityCandidate.from_document(document, match_method=method),
            )
        if len(exact) > 1:
            exact_documents = tuple(document for document, _ in exact)
            exact_methods = {document.entity_id: method for document, method in exact}
            ranked_exact = self._hybrid_search(query, exact_documents)
            ranked_ids = {item.document.entity_id for item in ranked_exact}
            ordered_exact = list(ranked_exact)
            ordered_exact.extend(
                _HybridScore(document, 0.0, len(ordered_exact) + 1, None, None, 0.0, len(ordered_exact) + 1)
                for document in sorted(exact_documents, key=lambda item: item.entity_id)
                if document.entity_id not in ranked_ids
            )
            return ResolutionResult(
                ResolutionStatus.AMBIGUOUS_ENTITY,
                candidates=tuple(
                    EntityCandidate.from_document(
                        item.document,
                        **{
                            "cosine_score": item.cosine_score if item.document.entity_id in ranked_ids else None,
                            "margin": self._margin(ordered_exact) if len(ordered_exact) > 1 else None,
                            "rrf_score": item.rrf_score if item.document.entity_id in ranked_ids else None,
                            "match_method": exact_methods[item.document.entity_id],
                        },
                    )
                    for item in ordered_exact
                ),
                reason="MULTIPLE_EXACT_MATCHES",
            )

        ranked = self._hybrid_search(query, scoped)
        if not ranked:
            return ResolutionResult(ResolutionStatus.NOT_FOUND, reason="NO_RELEVANT_CANDIDATE")
        candidates = self._candidates_from_ranked(ranked)
        if self._can_resolve_semantically(ranked):
            top = self._cosine_top(ranked)
            return ResolutionResult(
                ResolutionStatus.RESOLVED,
                resolved=EntityCandidate.from_document(
                    top.document,
                    cosine_score=top.cosine_score,
                    margin=self._margin(ranked),
                    rrf_score=top.rrf_score,
                    match_method="hybrid",
                ),
            )
        return ResolutionResult(ResolutionStatus.AMBIGUOUS_ENTITY, candidates=tuple(candidates), reason="SEMANTIC_UNCERTAINTY")

    def _hybrid_search(
        self, query: str, documents: Sequence[EntityDocument]
    ) -> list[_HybridScore]:
        if not documents:
            return []
        lexical_tokens = self._tokenizer.tokenize(query)
        lexical_scores: list[tuple[int, float]] = []
        if lexical_tokens:
            corpus = [_tokenize_document(self._tokenizer, document) for document in documents]
            bm25 = BM25Okapi(corpus)
            scores = bm25.get_scores(lexical_tokens)
            query_terms = set(lexical_tokens)
            order = sorted(
                (index for index, tokens in enumerate(corpus) if query_terms.intersection(tokens)),
                key=lambda index: (-float(scores[index]), index),
            )
            lexical_scores = [(documents[index].entity_id, float(scores[index])) for index in order[:self._candidate_k]]

        encoder = self._get_encoder()
        vectors = self._cached_document_vectors(encoder, documents)
        query_vector = np.asarray(encoder.encode_query(query), dtype=np.float32)
        query_norm = np.linalg.norm(query_vector)
        if query_norm == 0:
            return []
        cosine_scores = vectors @ (query_vector / query_norm)
        order = np.argsort(-cosine_scores, kind="stable")[:self._candidate_k]
        semantic_scores = [(documents[int(index)].entity_id, float(cosine_scores[int(index)])) for index in order]
        if self._thresholds.relevance_threshold is not None:
            semantic_scores = [score for score in semantic_scores if score[1] >= self._thresholds.relevance_threshold]
            relevant_ids = {entity_id for entity_id, _ in semantic_scores}
            lexical_scores = [score for score in lexical_scores if score[0] in relevant_ids]
        return _rrf(documents, lexical_scores, semantic_scores)

    def _cached_document_vectors(
        self, encoder: TextEncoder, documents: Sequence[EntityDocument]
    ) -> np.ndarray:
        model_key = (encoder.model_name, encoder.model_revision)
        missing = [
            document for document in documents
            if (*model_key, f"{DEFAULT_DOCUMENT_PREFIX}{document.searchable_text}") not in self._document_vectors
        ]
        if missing:
            values = _normalize_vectors(encoder.encode_documents([document.searchable_text for document in missing]))
            for document, vector in zip(missing, values):
                key = (*model_key, f"{DEFAULT_DOCUMENT_PREFIX}{document.searchable_text}")
                self._document_vectors[key] = np.array(vector, dtype=np.float32, copy=True)
        return np.stack([
            np.array(self._document_vectors[(*model_key, f"{DEFAULT_DOCUMENT_PREFIX}{document.searchable_text}")], copy=True)
            for document in documents
        ])

    def _candidates_from_ranked(
        self, ranked: Sequence[_HybridScore]
    ) -> list[EntityCandidate]:
        margin = self._margin(ranked)
        cosine_top = self._cosine_top(ranked).document.entity_id
        return [EntityCandidate.from_document(
            item.document,
            cosine_score=item.cosine_score,
            margin=margin if item.document.entity_id == cosine_top else None,
            rrf_score=item.rrf_score,
            match_method="hybrid",
        ) for item in ranked[:self._candidate_k]]

    def _cosine_top(self, ranked: Sequence[_HybridScore]) -> _HybridScore:
        return min(ranked, key=lambda item: (item.cosine_rank, item.document.entity_id))

    def _cosine_ranked(self, ranked: Sequence[_HybridScore]) -> list[_HybridScore]:
        return sorted(ranked, key=lambda item: (item.cosine_rank, item.document.entity_id))

    def _margin(self, ranked: Sequence[_HybridScore]) -> float | None:
        cosine_ranked = self._cosine_ranked(ranked)
        if len(cosine_ranked) < 2:
            return None
        return cosine_ranked[0].cosine_score - cosine_ranked[1].cosine_score

    def _can_resolve_semantically(self, ranked: Sequence[_HybridScore]) -> bool:
        thresholds = self._thresholds
        if (
            not ranked
            or not thresholds.enable_semantic_resolution
            or thresholds.resolution_threshold is None
            or thresholds.min_margin is None
        ):
            return False
        cosine_ranked = self._cosine_ranked(ranked)
        if len(cosine_ranked) < 2:
            return False
        cosine_top = cosine_ranked[0]
        rrf_top = ranked[0]
        margin = cosine_top.cosine_score - cosine_ranked[1].cosine_score
        return (
            cosine_top.document.entity_id == rrf_top.document.entity_id
            and cosine_top.cosine_score >= thresholds.resolution_threshold
            and margin >= thresholds.min_margin
        )


__all__ = [
    "COURSE_ALIASES", "DEFAULT_ENTITY_RELEVANCE_THRESHOLD", "ENTITY_SETTINGS_PATH", "SCHOLARSHIP_ALIASES",
    "EntityCandidate", "EntityDocument", "EntityResolver", "EntitySettingsError", "EntityType",
    "ResolutionResult", "ResolutionStatus", "ResolutionThresholds", "compact_text", "course_documents",
    "load_entity_settings", "normalize_text", "scholarship_documents",
]
