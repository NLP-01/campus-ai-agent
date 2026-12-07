import numpy as np
import pytest

from backend.nlp.corpus import PolicyChunk
from backend.nlp.embedding import EmbeddingIndex


class FakeEncoder:
    model_name = "fake/encoder"
    model_revision = "fake-revision"
    dimension = 2

    def __init__(self, document_vectors, query_vectors=None):
        self.document_vectors = np.asarray(document_vectors, dtype=np.float32)
        self.query_vectors = {
            query: np.asarray(vector, dtype=np.float32)
            for query, vector in (query_vectors or {}).items()
        }
        self.document_inputs = []
        self.query_inputs = []

    def encode_documents(self, texts):
        self.document_inputs = list(texts)
        return self.document_vectors.copy()

    def encode_query(self, text):
        self.query_inputs.append(text)
        return self.query_vectors.get(text, np.array([1.0, 0.0], dtype=np.float32))


def chunk(policy_id, section, text, categories=("general",)):
    return PolicyChunk(policy_id, "v1", "규정", section, categories, text, {})


def index_kwargs(encoder):
    return {
        "model_name": encoder.model_name,
        "model_revision": encoder.model_revision,
        "encoder": encoder,
    }


def test_embedding_search_normalizes_vectors_and_returns_stable_results():
    encoder = FakeEncoder(
        [[10.0, 0.0], [0.0, 2.0], [1.0, 1.0]],
        {"질의": [1.0, 0.0]},
    )
    index = EmbeddingIndex(
        [chunk("P-1", "제1조", "첫 문서"), chunk("P-2", "제2조", "둘째 문서"),
         chunk("P-3", "제3조", "셋째 문서")],
        **index_kwargs(encoder),
    )

    results = index.search("질의", top_k=3)

    assert [result.chunk.policy_id for result in results] == ["P-1", "P-3", "P-2"]
    assert [result.rank for result in results] == [1, 2, 3]
    assert results[0].score == pytest.approx(1.0)
    assert results[1].score == pytest.approx(2**-0.5)
    assert results[2].score == pytest.approx(0.0)
    assert index.dimension == 2
    assert index.size == 3


def test_embedding_input_uses_original_korean_text_not_kiwi_tokens():
    encoder = FakeEncoder([[1.0, 0.0]])
    index = EmbeddingIndex(
        [chunk("P-1", "제28조(휴학)", "잠깐 쉬고 싶을 때의 규정")],
        **index_kwargs(encoder),
    )

    index.search("학교를 잠깐 쉬고 싶어")

    assert encoder.document_inputs == ["제28조(휴학) 잠깐 쉬고 싶을 때의 규정"]
    assert encoder.query_inputs == ["학교를 잠깐 쉬고 싶어"]


def test_embedding_search_handles_empty_inputs_and_top_k_validation():
    encoder = FakeEncoder([])
    empty_index = EmbeddingIndex([], **index_kwargs(encoder))
    assert empty_index.search("질의") == []

    encoder = FakeEncoder([[1.0, 0.0]])
    index = EmbeddingIndex([chunk("P-1", "제1조", "문서")], **index_kwargs(encoder))
    assert index.search("", top_k=5) == []
    assert index.search("질의", top_k=0) == []
    with pytest.raises(ValueError):
        index.search("질의", top_k=-1)


@pytest.mark.parametrize("vectors", [
    [[float("nan"), 0.0]],
    [[float("inf"), 0.0]],
    [[0.0, 0.0]],
])
def test_invalid_document_vectors_are_rejected(vectors):
    encoder = FakeEncoder(vectors)
    with pytest.raises(ValueError, match="invalid embedding vector"):
        EmbeddingIndex([chunk("P-1", "제1조", "문서")], **index_kwargs(encoder))


def test_document_vector_row_count_must_match_corpus():
    encoder = FakeEncoder([[1.0, 0.0]])
    with pytest.raises(ValueError, match="expected 2"):
        EmbeddingIndex(
            [chunk("P-1", "제1조", "문서"), chunk("P-2", "제2조", "문서")],
            **index_kwargs(encoder),
        )


def test_document_vector_with_large_finite_norm_is_normalized():
    value = float(np.finfo(np.float32).max)
    encoder = FakeEncoder([[value, value]])
    index = EmbeddingIndex([chunk("P-1", "제1조", "문서")], **index_kwargs(encoder))
    assert np.linalg.norm(index._vectors[0]) == pytest.approx(1.0)


def test_invalid_query_vectors_are_rejected():
    encoder = FakeEncoder([[1.0, 0.0]], {"질의": [0.0, 0.0]})
    index = EmbeddingIndex([chunk("P-1", "제1조", "문서")], **index_kwargs(encoder))
    with pytest.raises(ValueError, match="invalid embedding vector"):
        index.search("질의")
