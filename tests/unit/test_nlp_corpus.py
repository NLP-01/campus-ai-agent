import json
from pathlib import Path

import pytest

from backend.nlp.corpus import PolicyChunk, load_corpus


def write_jsonl(path, rows):
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8")


def row(policy_id="P-1", **changes):
    value = {
        "policy_id": policy_id,
        "version": "v1",
        "regulation": "규정",
        "section": "제1조(목적)",
        "categories": ["general"],
        "text": "규정 본문",
        "source_page": 1,
    }
    value.update(changes)
    return value


def test_load_real_corpus_preserves_order_and_metadata():
    chunks = load_corpus(Path("policies/chunks.jsonl"))
    assert len(chunks) == 244
    assert chunks[0].policy_id == "SKU-HAKCHIK-001"
    assert chunks[-1].policy_id == "SKU-FAQ-021"
    assert chunks[0].metadata["source_page"] == 37
    with pytest.raises(TypeError):
        chunks[0].metadata["new"] = "value"


def test_load_corpus_skips_blank_lines_and_returns_immutable_chunk(tmp_path):
    path = tmp_path / "chunks.jsonl"
    write_jsonl(path, [row("P-1", extra="kept")])
    path.write_text(path.read_text(encoding="utf-8") + "\n  \n", encoding="utf-8")
    chunks = load_corpus(path)
    assert chunks == [PolicyChunk("P-1", "v1", "규정", "제1조(목적)", ("general",), "규정 본문", chunks[0].metadata)]
    assert chunks[0].metadata["extra"] == "kept"
    with pytest.raises(TypeError):
        chunks[0].metadata["extra"] = "changed"


@pytest.mark.parametrize("content", ["not json", "[]", '"text"'])
def test_load_corpus_rejects_malformed_or_non_object_lines(tmp_path, content):
    path = tmp_path / "chunks.jsonl"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="line 1"):
        load_corpus(path)


def test_load_corpus_rejects_missing_fields_bad_types_and_duplicate_ids(tmp_path):
    path = tmp_path / "chunks.jsonl"
    write_jsonl(path, [row("P-1", text=""), row("P-1")])
    with pytest.raises(ValueError, match="line 1"):
        load_corpus(path)
    write_jsonl(path, [row("P-1"), row("P-1")])
    with pytest.raises(ValueError, match="duplicate policy_id"):
        load_corpus(path)
    write_jsonl(path, [row("P-1", categories="general")])
    with pytest.raises(ValueError, match="categories"):
        load_corpus(path)


@pytest.mark.parametrize("field", ["policy_id", "version", "regulation", "section", "text"])
def test_load_corpus_rejects_whitespace_only_required_strings(tmp_path, field):
    path = tmp_path / "chunks.jsonl"
    write_jsonl(path, [row(**{field: "   "})])
    with pytest.raises(ValueError, match=field):
        load_corpus(path)


def test_load_corpus_rejects_whitespace_only_categories(tmp_path):
    path = tmp_path / "chunks.jsonl"
    write_jsonl(path, [row(categories=["general", "  "])])
    with pytest.raises(ValueError, match="categories"):
        load_corpus(path)
