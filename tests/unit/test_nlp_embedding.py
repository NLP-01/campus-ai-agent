import numpy as np
import pytest

from backend.nlp.corpus import PolicyChunk
from backend.nlp.embedding import EmbeddingIndex, _semantic_spans


class FakeTokenizer:
    model_max_length = 512
    padding_side = "right"
    truncation_side = "right"
    is_fast = True
    special_tokens_map = {"cls_token": "[CLS]", "sep_token": "[SEP]"}
    name_or_path = "fake-tokenizer"

    def __call__(self, text, *, add_special_tokens, truncation, return_offsets_mapping, verbose):
        assert add_special_tokens is True
        assert truncation is False
        assert return_offsets_mapping is True
        return {
            "input_ids": [0] + list(range(len(text))) + [1],
            "offset_mapping": [(0, 0)] + [(index, index + 1) for index in range(len(text))] + [(0, 0)],
        }


class FakeEncoder:
    model_name = "fake/encoder"
    model_revision = "fake-revision"
    dimension = 2
    tokenizer = FakeTokenizer()
    max_seq_length = 512
    pooling_config = {"mode": "mean"}
    tokenizer_config = {"name": "fake-tokenizer"}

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


@pytest.mark.parametrize("top_k", [True, 1.0, "1", None, -1])
def test_embedding_top_k_requires_a_non_negative_integer(top_k):
    encoder = FakeEncoder([[1.0, 0.0]])
    index = EmbeddingIndex([chunk("P-1", "제1조", "문서")], **index_kwargs(encoder))

    with pytest.raises(ValueError, match="non-negative integer"):
        index.search("질의", top_k=top_k)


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


@pytest.mark.parametrize(
    ("body_length", "expected_token_count", "expected_subchunks"),
    [(497, 512, 1), (498, None, 2)],
)
def test_embedding_input_token_boundary_is_checked(body_length, expected_token_count, expected_subchunks):
    encoder = FakeEncoder([[1.0, 0.0]] * expected_subchunks)
    index = EmbeddingIndex(
        [chunk("P-1", "제1조", "가" * body_length)],
        **index_kwargs(encoder),
    )

    assert len(index._embedding_chunks) == expected_subchunks
    assert all(item.token_count <= 512 for item in index._embedding_chunks)
    if expected_token_count is not None:
        assert index._embedding_chunks[0].token_count == expected_token_count


def test_long_document_preserves_all_source_characters_and_mapping():
    text = "① " + "가" * 300 + "\n② " + "나" * 300
    encoder = FakeEncoder([[1.0, 0.0], [0.0, 1.0]])
    index = EmbeddingIndex([chunk("P-1", "제10조", text)], **index_kwargs(encoder))

    pieces = index._embedding_chunks
    assert index.size == 1
    assert [piece.ordinal for piece in pieces] == [0, 1]
    assert [piece.source_index for piece in pieces] == [0, 0]
    assert all(piece.token_count <= 512 for piece in pieces)
    assert pieces[0].char_start == 0
    assert pieces[-1].char_end == len(text)
    assert all(left.char_end >= right.char_start for left, right in zip(pieces, pieces[1:]))
    assert all("passage: " not in piece.text for piece in pieces)


def test_numbered_item_marker_stays_with_item_body_and_decimal_is_not_boundary():
    text = (
        "① 다음 기준을 적용한다.\n"
        "1. 첫 번째 항목은 3.5 이상이어야 한다.\n"
        "14. 특별장학금 : 직전학기 취득학점이 9학점 이상인 학생.\n"
        "② 다음 항은 별도 기준을 따른다."
    )

    spans = _semantic_spans(text)
    pieces = [text[start:end] for start, end in spans]

    assert any(piece.startswith("1. ") and "3.5 이상" in piece for piece in pieces)
    assert any(
        piece.startswith("14. ")
        and "특별장학금 : 직전학기 취득학점이 9학점 이상인 학생." in piece
        for piece in pieces
    )
    assert not any(piece.rstrip() in {"1.", "14."} for piece in pieces)
    assert "".join(pieces) == text


def test_negative_subchunk_scores_use_negative_infinity_aggregation():
    long_text = "가" * 600
    encoder = FakeEncoder([[-1.0, 0.0], [-0.8, 0.6], [-0.2, 0.98]], {"질의": [1.0, 0.0]})
    index = EmbeddingIndex(
        [chunk("LONG", "제1조", long_text), chunk("SHORT", "제2조", "짧은 문서")],
        **index_kwargs(encoder),
    )

    results = index.search("질의", top_k=2)

    assert [result.chunk.policy_id for result in results] == ["SHORT", "LONG"]
    assert results[0].score == pytest.approx(-0.2, abs=1e-2)
    assert results[1].score == pytest.approx(-0.8, abs=1e-2)
    assert len({result.chunk.policy_id for result in results}) == 2


def test_invalid_query_vectors_are_rejected():
    encoder = FakeEncoder([[1.0, 0.0]], {"질의": [0.0, 0.0]})
    index = EmbeddingIndex([chunk("P-1", "제1조", "문서")], **index_kwargs(encoder))
    with pytest.raises(ValueError, match="invalid embedding vector"):
        index.search("질의")


def test_embedding_category_filter_is_applied_before_top_k_and_reranks_results():
    encoder = FakeEncoder([[1.0, 0.0], [0.8, 0.6]], {"질의": [1.0, 0.0]})
    index = EmbeddingIndex(
        [chunk("P-GENERAL", "제1조", "일반", ("general",)),
         chunk("P-LEAVE", "제2조", "휴학", ("leave",))],
        **index_kwargs(encoder),
    )

    results = index.search("질의", top_k=1, category="leave")

    assert [result.chunk.policy_id for result in results] == ["P-LEAVE"]
    assert [result.rank for result in results] == [1]


def test_embedding_invalid_category_is_rejected():
    encoder = FakeEncoder([[1.0, 0.0]])
    index = EmbeddingIndex([chunk("P-1", "제1조", "문서")], **index_kwargs(encoder))

    with pytest.raises(ValueError, match="category"):
        index.search("질의", category="unknown")
