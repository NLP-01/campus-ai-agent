from dataclasses import dataclass

import numpy as np
import pytest

from backend.nlp.entity import (
    EntityDocument,
    EntityResolver,
    EntityType,
    ResolutionResult,
    ResolutionStatus,
    ResolutionThresholds,
    EntitySettingsError,
    load_entity_settings,
    _HybridScore,
    _rrf,
    compact_text,
    normalize_text,
)


@dataclass
class FakeEncoder:
    vectors: dict[str, list[float]]
    query_vectors: dict[str, list[float]]

    model_name: str = "fake"
    model_revision: str = "fake"
    dimension: int = 2
    max_seq_length: int = 128
    tokenizer: object = None

    def __post_init__(self):
        self.document_calls = 0
        self.query_calls = 0

    def encode_documents(self, texts):
        self.document_calls += 1
        return np.asarray([self.vectors[text] for text in texts], dtype=np.float32)

    def encode_query(self, text):
        self.query_calls += 1
        return np.asarray(self.query_vectors[text], dtype=np.float32)


def docs():
    return (
        EntityDocument(EntityType.COURSE, 7, "인공지능개론", ("AI개론",), "AI101", "01", "2026-2"),
        EntityDocument(EntityType.COURSE, 8, "인공지능개론", ("AI개론",), "AI101", "02", "2026-2"),
        EntityDocument(EntityType.COURSE, 2, "데이터베이스", (), "CS301", "01", "2026-1"),
        EntityDocument(EntityType.COURSE, 17, "데이터베이스", (), "CS301", "01", "2026-2"),
    )


def test_normalization_preserves_codes_terms_and_sections():
    assert normalize_text("  ＡＩ１０１  01분반 ") == "ai101 01분반"
    assert compact_text("AI 101") == "ai101"


def test_exact_and_alias_resolution_do_not_call_encoder():
    encoder = FakeEncoder({}, {})
    resolver = EntityResolver(encoder=encoder)
    result = resolver.resolve("AI개론", (docs()[0],))
    assert result.status is ResolutionStatus.RESOLVED
    assert result.resolved.entity_id == 7
    assert result.resolved.match_method == "alias_exact"
    assert encoder.document_calls == encoder.query_calls == 0


def test_duplicate_name_is_ambiguous_and_keeps_both_candidates():
    fake = FakeEncoder(
        {d.searchable_text: [1.0, 0.0] for d in docs()[:2]},
        {"인공지능개론": [1.0, 0.0], "AI개론": [1.0, 0.0]},
    )
    result = EntityResolver(encoder=fake).resolve("인공지능개론", docs())
    assert result.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert [candidate.entity_id for candidate in result.candidates] == [7, 8]
    assert all(candidate.match_method == "canonical_exact" for candidate in result.candidates)
    assert all(candidate.cosine_score is not None for candidate in result.candidates)
    assert result.resolved is None

    alias_result = EntityResolver(encoder=fake).resolve("AI개론", docs())
    assert alias_result.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert [candidate.entity_id for candidate in alias_result.candidates] == [7, 8]
    assert all(candidate.match_method == "alias_exact" for candidate in alias_result.candidates)


def test_code_and_section_are_constraints_not_hints():
    resolver = EntityResolver()
    assert resolver.resolve("AI101 01", docs()[:2]).resolved.entity_id == 7
    assert resolver.resolve("ＡＩ１０１", (docs()[0],)).resolved.entity_id == 7
    assert resolver.resolve("AI101 02", (docs()[0],)).status is ResolutionStatus.NOT_FOUND


def test_term_constraint_resolves_retake_without_dropping_term():
    resolver = EntityResolver()
    result = resolver.resolve("2026-1 데이터베이스", docs()[2:])
    assert result.status is ResolutionStatus.RESOLVED
    assert result.resolved.entity_id == 2


def test_semantic_resolution_requires_explicit_thresholds_and_margin():
    fake = FakeEncoder(
        {d.searchable_text: [1.0, 0.0] for d in docs()[:2]},
        {"인공지능 기초": [1.0, 0.0]},
    )
    result = EntityResolver(encoder=fake).resolve("인공지능 기초", docs()[:2])
    assert result.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert result.candidates[0].cosine_score is not None

    resolver = EntityResolver(
        encoder=fake,
        thresholds=ResolutionThresholds(
            relevance_threshold=0.5,
            resolution_threshold=0.9,
            min_margin=0.1,
            enable_semantic_resolution=True,
        ),
    )
    result = resolver.resolve("인공지능 기초", (docs()[0],))
    assert result.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert result.candidates

    distinct_fake = FakeEncoder(
        {docs()[0].searchable_text: [1.0, 0.0], docs()[1].searchable_text: [0.0, 1.0]},
        {"의미 질의": [1.0, 0.0]},
    )
    enabled = EntityResolver(
        encoder=distinct_fake,
        thresholds=ResolutionThresholds(
            relevance_threshold=-1.0,
            resolution_threshold=0.9,
            min_margin=0.1,
            enable_semantic_resolution=True,
        ),
    ).resolve("의미 질의", docs()[:2])
    assert enabled.status is ResolutionStatus.RESOLVED


def test_low_relevance_single_candidate_is_not_resolved():
    document = docs()[0]
    fake = FakeEncoder({document.searchable_text: [1.0, 0.0]}, {"다른 전공": [0.0, 1.0]})
    result = EntityResolver(
        encoder=fake,
        thresholds=ResolutionThresholds(
            relevance_threshold=0.5, resolution_threshold=0.9, min_margin=0.0
        ),
    ).resolve("다른 전공", (document,))
    assert result.status is ResolutionStatus.NOT_FOUND


def test_empty_query_and_empty_candidates():
    resolver = EntityResolver()
    assert resolver.resolve(" ", docs()).reason == "EMPTY_QUERY"
    assert resolver.resolve("AI개론", ()).reason == "NO_CANDIDATE"


def test_invalid_thresholds():
    with pytest.raises(ValueError):
        ResolutionThresholds(relevance_threshold=1.1)
    with pytest.raises(ValueError):
        ResolutionThresholds(min_margin=-0.1)
    with pytest.raises(ValueError):
        ResolutionThresholds(relevance_threshold=0.8, resolution_threshold=0.7)
    with pytest.raises(TypeError):
        ResolutionThresholds(relevance_threshold=True)
    with pytest.raises(TypeError):
        ResolutionThresholds(enable_semantic_resolution=1)


def test_semantic_auto_resolution_is_disabled_by_default():
    assert ResolutionThresholds().relevance_threshold == pytest.approx(0.84)
    assert ResolutionThresholds().enable_semantic_resolution is False
    document_pair = docs()[:2]
    fake = FakeEncoder(
        {document_pair[0].searchable_text: [1.0, 0.0], document_pair[1].searchable_text: [0.0, 1.0]},
        {"의미 질의": [1.0, 0.0]},
    )
    result = EntityResolver(
        encoder=fake,
        thresholds=ResolutionThresholds(
            relevance_threshold=0.5, resolution_threshold=0.5, min_margin=0.1
        ),
    ).resolve("의미 질의", document_pair)
    assert result.status is ResolutionStatus.AMBIGUOUS_ENTITY


def test_default_settings_file_is_loaded():
    resolver = EntityResolver(encoder=FakeEncoder({}, {}))
    assert resolver._thresholds.relevance_threshold == pytest.approx(0.84)
    assert resolver._thresholds.enable_semantic_resolution is False
    assert resolver._thresholds.resolution_threshold is None
    assert resolver._thresholds.min_margin is None


def test_explicit_thresholds_take_precedence_over_settings_file(tmp_path):
    explicit = ResolutionThresholds(
        relevance_threshold=0.5,
        resolution_threshold=0.5,
        min_margin=0.1,
        enable_semantic_resolution=True,
    )
    resolver = EntityResolver(
        encoder=FakeEncoder({}, {}), thresholds=explicit,
        settings_path=tmp_path / "missing.json",
    )
    assert resolver._thresholds is explicit


@pytest.mark.parametrize(
    "payload",
    [
        "not-json",
        "{}",
        '{"relevance_threshold": 1.2, "enable_semantic_resolution": false, "resolution_threshold": null, "min_margin": null}',
        '{"relevance_threshold": 0.84, "enable_semantic_resolution": 1, "resolution_threshold": null, "min_margin": null}',
    ],
)
def test_invalid_settings_file_is_not_ignored(tmp_path, payload):
    path = tmp_path / "entity_settings.json"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(EntitySettingsError):
        load_entity_settings(path)


def test_settings_path_is_independent_of_current_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    resolver = EntityResolver(encoder=FakeEncoder({}, {}))
    assert resolver._thresholds.relevance_threshold == pytest.approx(0.84)


def test_match_method_distinguishes_canonical_code_and_alias():
    resolver = EntityResolver(encoder=FakeEncoder({}, {}))
    assert resolver.resolve("인공지능개론", (docs()[0],)).resolved.match_method == "canonical_exact"
    assert resolver.resolve("AI101", (docs()[0],)).resolved.match_method == "code_exact"
    assert resolver.resolve("AI개론", (docs()[0],)).resolved.match_method == "alias_exact"


def test_cosine_margin_is_not_rrf_margin_and_rrf_mismatch_blocks_resolution():
    ranked = _rrf(
        docs()[:2],
        [(8, 10.0)],
        [(7, 0.95), (8, 0.80)],
    )
    resolver = EntityResolver(
        thresholds=ResolutionThresholds(
            relevance_threshold=0.5, resolution_threshold=0.5, min_margin=0.1
        )
    )
    assert ranked[0].document.entity_id == 8
    assert resolver._cosine_top(ranked).document.entity_id == 7
    assert resolver._margin(ranked) == pytest.approx(0.15)
    assert not resolver._can_resolve_semantically(ranked)


def test_cosine_ties_are_deterministic():
    fake = FakeEncoder(
        {d.searchable_text: [1.0, 0.0] for d in docs()[:2]},
        {"동점 질의": [1.0, 0.0]},
    )
    resolver = EntityResolver(encoder=fake)
    first = resolver._hybrid_search("동점 질의", (docs()[1], docs()[0]))
    second = resolver._hybrid_search("동점 질의", (docs()[1], docs()[0]))
    assert [item.document.entity_id for item in first] == [8, 7]
    assert [item.document.entity_id for item in second] == [8, 7]


def test_relevance_and_resolution_thresholds_have_distinct_effects():
    document = docs()[0]
    fake = FakeEncoder({document.searchable_text: [1.0, 0.0]}, {"흐릿한 질의": [0.8, 0.6]})
    not_relevant = EntityResolver(
        encoder=fake,
        thresholds=ResolutionThresholds(
            relevance_threshold=0.9, resolution_threshold=0.9, min_margin=0.0
        ),
    ).resolve("흐릿한 질의", (document,))
    assert not_relevant.status is ResolutionStatus.NOT_FOUND

    relevant_but_not_resolvable = EntityResolver(
        encoder=fake,
        thresholds=ResolutionThresholds(
            relevance_threshold=0.5, resolution_threshold=0.9, min_margin=0.0
        ),
    ).resolve("흐릿한 질의", (document,))
    assert relevant_but_not_resolvable.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert relevant_but_not_resolvable.candidates


def test_single_semantic_candidate_never_auto_resolves():
    document = docs()[0]
    fake = FakeEncoder({document.searchable_text: [1.0, 0.0]}, {"자연어 표현": [1.0, 0.0]})
    result = EntityResolver(
        encoder=fake,
        thresholds=ResolutionThresholds(
            relevance_threshold=0.5, resolution_threshold=0.5, min_margin=0.0
        ),
    ).resolve("자연어 표현", (document,))
    assert result.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert result.candidates


def test_resolution_result_invariants_reject_invalid_states():
    candidate = EntityResolver(encoder=FakeEncoder({}, {})).resolve("AI개론", (docs()[0],)).resolved
    with pytest.raises(ValueError):
        ResolutionResult(ResolutionStatus.RESOLVED)
    with pytest.raises(ValueError):
        ResolutionResult(ResolutionStatus.RESOLVED, resolved=candidate, candidates=(candidate,))
    with pytest.raises(ValueError):
        ResolutionResult(ResolutionStatus.AMBIGUOUS_ENTITY)
    with pytest.raises(ValueError):
        ResolutionResult(ResolutionStatus.NOT_FOUND, candidates=(candidate,))
    duplicate_fake = FakeEncoder(
        {d.searchable_text: [1.0, 0.0] for d in docs()[:2]},
        {"인공지능개론": [1.0, 0.0]},
    )
    assert EntityResolver(encoder=duplicate_fake).resolve("인공지능개론", docs()[:2]).to_dict()["requires_user_selection"] is True


def test_document_vectors_are_reused_and_text_changes_invalidate_cache():
    first = docs()[0]
    second = docs()[1]
    fake = FakeEncoder(
        {first.searchable_text: [1.0, 0.0], second.searchable_text: [0.0, 1.0]},
        {"자연어 표현": [1.0, 0.0]},
    )
    resolver = EntityResolver(encoder=fake)
    resolver.resolve("자연어 표현", (first, second))
    resolver.resolve("자연어 표현", (first, second))
    assert fake.document_calls == 1
    changed = EntityDocument(first.entity_type, first.entity_id, "변경된 강의명", first.aliases, first.course_code, first.section, first.term_id)
    fake.vectors[changed.searchable_text] = [1.0, 0.0]
    resolver.resolve("자연어 표현", (changed, second))
    assert fake.document_calls == 2
