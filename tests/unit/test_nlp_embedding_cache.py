import json

import numpy as np

from backend.nlp.corpus import PolicyChunk
from backend.nlp.embedding import EmbeddingIndex


class CountingEncoder:
    model_name = "fake/cache-encoder"
    model_revision = "revision-a"
    dimension = 2

    def __init__(self):
        self.document_calls = 0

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


def test_invalid_cache_vectors_are_rebuilt(tmp_path):
    encoder = CountingEncoder()
    make_index([chunk("P-1")], tmp_path, encoder)
    cache_path = tmp_path / "policy_embeddings.npz"
    with np.load(cache_path, allow_pickle=False) as archive:
        manifest = str(np.asarray(archive["manifest_json"]).item())
        policy_ids = archive["policy_ids"]
    np.savez_compressed(
        cache_path,
        vectors=np.asarray([[np.nan, 0.0]], dtype=np.float32),
        policy_ids=policy_ids,
        manifest_json=np.asarray(manifest),
    )

    rebuilt_encoder = CountingEncoder()
    make_index([chunk("P-1")], tmp_path, rebuilt_encoder)

    assert rebuilt_encoder.document_calls == 1
    with np.load(cache_path, allow_pickle=False) as archive:
        vectors = archive["vectors"]
    assert np.isfinite(vectors).all()
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0)


def test_cache_manifest_records_normalization_and_encoder_identity(tmp_path):
    encoder = CountingEncoder()
    make_index([chunk("P-1")], tmp_path, encoder)

    with np.load(tmp_path / "policy_embeddings.npz", allow_pickle=False) as archive:
        manifest = json.loads(str(np.asarray(archive["manifest_json"]).item()))

    assert manifest["normalized"] is True
    assert manifest["normalization"] == "l2"
    assert manifest["encoder_model_name"] == encoder.model_name
    assert manifest["encoder_model_revision"] == encoder.model_revision
