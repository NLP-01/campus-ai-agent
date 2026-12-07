import os
from pathlib import Path

import pytest

from backend.nlp.bm25 import BM25Index
from backend.nlp.corpus import load_corpus
from backend.nlp.embedding import (
    DEFAULT_MODEL_NAME,
    DEFAULT_MODEL_REVISION,
    EmbeddingIndex,
    SentenceTransformerEncoder,
    build_document_text,
)
from backend.nlp.tokenizer import KiwiTokenizer


if os.environ.get("RUN_EMBEDDING_MODEL_TESTS") != "1":
    pytest.skip(
        "set RUN_EMBEDDING_MODEL_TESTS=1 to run model-download tests",
        allow_module_level=True,
    )


CORPUS_PATH = Path("policies/chunks.jsonl")
SEARCH_CASES = [
    (
        "학교를 잠깐 쉬고 싶어",
        {"SKU-HAKCHIK-028", "SKU-LEAVE-006", "SKU-FAQ-001", "SKU-FAQ-007"},
    ),
    (
        "군대 가야 하는데 학교는 어떻게 하지?",
        {"SKU-LEAVE-004", "SKU-LEAVE-005", "SKU-FAQ-004"},
    ),
    ("입학학기 휴학", {"SKU-LEAVE-006"}),
    ("성적 소수 셋째 자리 절사", {"SKU-GRADE-008"}),
    ("열람실 휴관일", {"SKU-LIB-018"}),
    ("지각 출결", {"SKU-FAQ-019"}),
    ("형제장학금 신청 자격", {"SKU-SCHOLAR-T01"}),
    ("글로벌인재장학금 성적 및 토익 기준", {"SKU-SCHOLAR-010", "SKU-SCHOLAR-T01"}),
    ("외국인학생장학금 지급 대상", {"SKU-SCHOLAR-010", "SKU-SCHOLAR-T01"}),
    ("국가고시장학금 지급 조건", {"SKU-SCHOLAR-T01"}),
    ("생활지원장학금", {"SKU-SCHOLAR-T01"}),
    ("교환학생 성적 미산출 시 장학금 기준", {"SKU-SCHOLAR-010"}),
]


@pytest.fixture(scope="module")
def corpus():
    return load_corpus(CORPUS_PATH)


@pytest.fixture(scope="module")
def encoder():
    return SentenceTransformerEncoder(
        DEFAULT_MODEL_NAME,
        DEFAULT_MODEL_REVISION,
        device="cpu",
        batch_size=16,
    )


def test_e5_token_lengths_and_truncation_candidates(corpus, encoder):
    tokenizer = encoder.tokenizer
    lengths = []
    over_limit = []
    for chunk in corpus:
        text = f"passage: {build_document_text(chunk)}"
        encoded = tokenizer(text, add_special_tokens=True, truncation=False)
        length = len(encoded["input_ids"])
        lengths.append(length)
        if length > 512:
            over_limit.append((chunk.policy_id, length, chunk.section, chunk.text[-120:]))

    print(f"corpus_count={len(corpus)} max_tokens={max(lengths)} over_512={len(over_limit)}")
    for policy_id, length, section, tail in over_limit:
        print(f"over_limit policy_id={policy_id} tokens={length} section={section} tail={tail}")
    assert len(lengths) == 244


def test_actual_model_search_and_bm25_comparison(corpus, encoder):
    embedding_index = EmbeddingIndex(
        corpus,
        model_name=DEFAULT_MODEL_NAME,
        model_revision=DEFAULT_MODEL_REVISION,
        encoder=encoder,
    )
    assert max(item.token_count for item in embedding_index._embedding_chunks) <= encoder.max_seq_length
    for policy_id in ("SKU-SCHOLAR-010", "SKU-SCHOLAR-T01"):
        subchunks = [item for item in embedding_index._embedding_chunks if item.policy_id == policy_id]
        source = next(chunk for chunk in corpus if chunk.policy_id == policy_id)
        assert subchunks[0].char_start == 0
        assert subchunks[-1].char_end == len(source.text)
        assert all(left.char_end >= right.char_start for left, right in zip(subchunks, subchunks[1:]))
        assert all(item.token_count <= encoder.max_seq_length for item in subchunks)
        for item in subchunks:
            print(
                f"subchunk policy_id={policy_id} ordinal={item.ordinal} "
                f"tokens={item.token_count} offset=[{item.char_start},{item.char_end}) "
                f"text={item.text!r}"
            )
        if policy_id == "SKU-SCHOLAR-010":
            assert any(item.text.startswith("14. 특별장학금") for item in subchunks)
            assert not any(item.text.rstrip() == "14." for item in subchunks)
    bm25_index = BM25Index(corpus, KiwiTokenizer())

    for query, expected_ids in SEARCH_CASES:
        bm25_results = bm25_index.search(query, top_k=5)
        embedding_results = embedding_index.search(query, top_k=5)
        bm25_ids = [result.chunk.policy_id for result in bm25_results]
        embedding_ids = [result.chunk.policy_id for result in embedding_results]
        print(f"query={query}")
        print(f"bm25={[(result.chunk.policy_id, result.score) for result in bm25_results]}")
        print(f"embedding={[(result.chunk.policy_id, result.score) for result in embedding_results]}")
        if not set(embedding_ids).intersection(expected_ids):
            print(f"expected_relevant_ids_not_in_embedding_top5={sorted(expected_ids)}")
        assert embedding_results

    unrelated = "오늘 날씨와 맛집을 추천해줘"
    unrelated_results = embedding_index.search(unrelated, top_k=5)
    print(
        f"unrelated={unrelated} results="
        f"{[(result.chunk.policy_id, result.score) for result in unrelated_results]}"
    )
