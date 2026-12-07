import json
from dataclasses import replace

import numpy as np
import pytest

import backend.nlp.embedding as embedding_module
from backend.nlp.corpus import PolicyChunk
from backend.nlp.embedding import EmbeddingIndex
from tests.unit.test_nlp_embedding import FakeTokenizer


class CountingEncoder:
    model_name = "fake/cache-encoder"
    model_revision = "revision-a"
    dimension = 2
    tokenizer = FakeTokenizer()
    max_seq_length = 512
    pooling_config = {"mode": "mean"}
    tokenizer_config = {"name": "fake-tokenizer"}

    def __init__(self, *, pooling="mean", tokenizer_name="fake-tokenizer", max_seq_length=512):
        self.document_calls = 0
        self.pooling_config = {"mode": pooling}
        self.tokenizer_config = {"name": tokenizer_name}
        self.max_seq_length = max_seq_length

    def encode_documents(self, texts):
        self.document_calls += 1
        return np.asarray([[1.0, 0.0] for _ in texts], dtype=np.float32)

    def encode_query(self, text):
        return np.asarray([1.0, 0.0], dtype=np.float32)


def chunk(policy_id, text="문서"):
    return PolicyChunk(policy_id, "v1", "규정", policy_id, ("general",), text, {})


def make_index(chunks, cache_dir, encoder):
    return EmbeddingIndex(
        chunks,
        model_name=encoder.model_name,
        model_revision=encoder.model_revision,
        cache_dir=cache_dir,
        encoder=encoder,
    )


def test_cache_dir_none_never_writes_cache(tmp_path):
    encoder = CountingEncoder()
    make_index([chunk("P-1")], None, encoder)

    assert encoder.document_calls == 1
    assert list(tmp_path.iterdir()) == []


def test_single_npz_cache_is_reused(tmp_path):
    first_encoder = CountingEncoder()
    make_index([chunk("P-1")], tmp_path, first_encoder)
    second_encoder = CountingEncoder()
    index = make_index([chunk("P-1")], tmp_path, second_encoder)

    assert (tmp_path / "policy_embeddings.npz").is_file()
    assert first_encoder.document_calls == 1
    assert second_encoder.document_calls == 0
    assert index.search("질의")[0].chunk.policy_id == "P-1"


def test_cache_is_invalidated_when_corpus_changes(tmp_path):
    first_encoder = CountingEncoder()
    make_index([chunk("P-1")], tmp_path, first_encoder)
    second_encoder = CountingEncoder()
    make_index([chunk("P-1", "변경된 문서")], tmp_path, second_encoder)

    assert second_encoder.document_calls == 1


def test_cache_is_invalidated_when_model_revision_changes(tmp_path):
    first_encoder = CountingEncoder()
    make_index([chunk("P-1")], tmp_path, first_encoder)
    second_encoder = CountingEncoder()
    second_encoder.model_revision = "revision-b"
    make_index([chunk("P-1")], tmp_path, second_encoder)

    assert second_encoder.document_calls == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"pooling": "max"},
        {"tokenizer_name": "changed-tokenizer"},
        {"max_seq_length": 256},
    ],
)
def test_cache_is_invalidated_when_split_or_tokenizer_settings_change(tmp_path, kwargs):
    make_index([chunk("P-1")], tmp_path, CountingEncoder())
    changed_encoder = CountingEncoder(**kwargs)

    make_index([chunk("P-1")], tmp_path, changed_encoder)

    assert changed_encoder.document_calls == 1


def test_invalid_cache_vectors_are_rebuilt(tmp_path):
    encoder = CountingEncoder()
    make_index([chunk("P-1")], tmp_path, encoder)
    cache_path = tmp_path / "policy_embeddings.npz"
    with np.load(cache_path, allow_pickle=False) as archive:
        manifest = str(np.asarray(archive["manifest_json"]).item())
        source_indices = archive["source_indices"]
        subchunk_ordinals = archive["subchunk_ordinals"]
    np.savez_compressed(
        cache_path,
        vectors=np.asarray([[np.nan, 0.0]], dtype=np.float32),
        source_indices=source_indices,
        subchunk_ordinals=subchunk_ordinals,
        manifest_json=np.asarray(manifest),
    )

    rebuilt_encoder = CountingEncoder()
    make_index([chunk("P-1")], tmp_path, rebuilt_encoder)

    assert rebuilt_encoder.document_calls == 1
    with np.load(cache_path, allow_pickle=False) as archive:
        vectors = archive["vectors"]
    assert np.isfinite(vectors).all()
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0)


def test_wrong_cached_row_count_is_rebuilt(tmp_path):
    chunks = [chunk("P-1"), chunk("P-2")]
    make_index(chunks, tmp_path, CountingEncoder())
    cache_path = tmp_path / "policy_embeddings.npz"
    with np.load(cache_path, allow_pickle=False) as archive:
        manifest = archive["manifest_json"]
        source_indices = archive["source_indices"]
        subchunk_ordinals = archive["subchunk_ordinals"]
        vectors = np.concatenate([archive["vectors"], archive["vectors"][:1]])
    np.savez_compressed(
        cache_path,
        vectors=vectors,
        source_indices=source_indices,
        subchunk_ordinals=subchunk_ordinals,
        manifest_json=manifest,
    )

    rebuilt_encoder = CountingEncoder()
    make_index(chunks, tmp_path, rebuilt_encoder)

    assert rebuilt_encoder.document_calls == 1


def test_corrupt_cached_mapping_is_rebuilt(tmp_path):
    chunks = [chunk("P-1"), chunk("P-2")]
    make_index(chunks, tmp_path, CountingEncoder())
    cache_path = tmp_path / "policy_embeddings.npz"
    with np.load(cache_path, allow_pickle=False) as archive:
        vectors = archive["vectors"]
        source_indices = archive["source_indices"].copy()
        subchunk_ordinals = archive["subchunk_ordinals"]
        manifest = archive["manifest_json"]
    source_indices[0] = 1
    np.savez_compressed(
        cache_path,
        vectors=vectors,
        source_indices=source_indices,
        subchunk_ordinals=subchunk_ordinals,
        manifest_json=manifest,
    )

    rebuilt_encoder = CountingEncoder()
    make_index(chunks, tmp_path, rebuilt_encoder)

    assert rebuilt_encoder.document_calls == 1


def test_non_object_manifest_is_rebuilt(tmp_path):
    chunks = [chunk("P-1")]
    make_index(chunks, tmp_path, CountingEncoder())
    cache_path = tmp_path / "policy_embeddings.npz"
    with np.load(cache_path, allow_pickle=False) as archive:
        vectors = archive["vectors"]
        source_indices = archive["source_indices"]
        subchunk_ordinals = archive["subchunk_ordinals"]
    np.savez_compressed(
        cache_path,
        vectors=vectors,
        source_indices=source_indices,
        subchunk_ordinals=subchunk_ordinals,
        manifest_json=np.asarray("[1, 2, 3]"),
    )

    rebuilt_encoder = CountingEncoder()
    make_index(chunks, tmp_path, rebuilt_encoder)

    assert rebuilt_encoder.document_calls == 1


def test_corrupt_npz_is_rebuilt(tmp_path):
    chunks = [chunk("P-1")]
    make_index(chunks, tmp_path, CountingEncoder())
    (tmp_path / "policy_embeddings.npz").write_bytes(b"not an npz archive")

    rebuilt_encoder = CountingEncoder()
    make_index(chunks, tmp_path, rebuilt_encoder)

    assert rebuilt_encoder.document_calls == 1


def test_cache_save_failure_preserves_existing_cache_and_cleans_temp(tmp_path, monkeypatch):
    chunks = [chunk("P-1"), chunk("P-2")]
    make_index(chunks, tmp_path, CountingEncoder())
    cache_path = tmp_path / "policy_embeddings.npz"
    original_bytes = cache_path.read_bytes()

    def fail_save(*args, **kwargs):
        raise OSError("simulated cache write failure")

    monkeypatch.setattr(embedding_module.np, "savez_compressed", fail_save)
    changed_chunks = [chunks[0], replace(chunks[1], text="변경된 문서")]
    with pytest.raises(OSError, match="simulated cache write failure"):
        make_index(changed_chunks, tmp_path, CountingEncoder())

    assert cache_path.read_bytes() == original_bytes
    assert list(tmp_path.glob(".policy_embeddings.npz.*")) == []


def test_cache_manifest_records_normalization_and_encoder_identity(tmp_path):
    encoder = CountingEncoder()
    make_index([chunk("P-1")], tmp_path, encoder)

    with np.load(tmp_path / "policy_embeddings.npz", allow_pickle=False) as archive:
        manifest = json.loads(str(np.asarray(archive["manifest_json"]).item()))

    assert manifest["normalized"] is True
    assert manifest["normalization"] == "l2"
    assert manifest["encoder_model_name"] == encoder.model_name
    assert manifest["encoder_model_revision"] == encoder.model_revision
    assert manifest["schema_version"] == 3
    assert manifest["split_strategy"] == "semantic_units_then_token_windows"
    assert manifest["split_strategy_version"] == 2
    assert manifest["window_overlap_tokens"] == 32
    assert manifest["embedding_count"] == 1
    with np.load(tmp_path / "policy_embeddings.npz", allow_pickle=False) as archive:
        assert set(archive.files) == {
            "vectors",
            "source_indices",
            "subchunk_ordinals",
            "manifest_json",
        }
