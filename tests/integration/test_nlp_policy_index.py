from pathlib import Path

from backend.nlp.bm25 import BM25Index
from backend.nlp.corpus import load_corpus
from backend.nlp.tokenizer import KiwiTokenizer


def test_representative_policy_queries_retrieve_expected_policy_ids_in_top_k():
    chunks = load_corpus(Path("policies/chunks.jsonl"))
    index = BM25Index(chunks, KiwiTokenizer())
    cases = {
        "입학학기 휴학": "SKU-LEAVE-006",
        "성적 소수 셋째 자리 절사": "SKU-GRADE-008",
        "열람실 휴관일": "SKU-LIB-018",
        "지각 출결": "SKU-FAQ-019",
    }
    for query, expected_id in cases.items():
        assert expected_id in {result.chunk.policy_id for result in index.search(query, top_k=5)}
