"""B-03: rule JSON sources exist in chunks.jsonl, rule_ids are unique, scholarship rule_ids match the seed."""
import json
import shutil

import pytest

from backend.db import seed, seed_data
from backend.rules import validators as v

# ---------------------------------------------------------------- helpers


@pytest.fixture
def rules_copy(tmp_path):
    target = tmp_path / "rules"
    target.mkdir()
    for name in v.RULE_FILE_NAMES:
        shutil.copy(v.RULES_DIR / f"{name}.json", target / f"{name}.json")
    return target


def edit_json(path, fn):
    data = json.loads(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def rule(data, rule_id, section="rules"):
    return next(r for r in data[section] if r.get("rule_id") == rule_id)


# ---------------------------------------------------------------- loaders (foundational)


def test_load_rule_files_real():
    assert set(v.load_rule_files()) == {"grade", "leave", "return", "scholarship", "seat"}


def test_load_policy_ids_real():
    ids = v.load_policy_ids()
    assert len(ids) == 244
    assert {"SKU-FAQ-021", "SKU-LIB-018"} <= ids


def test_missing_rule_file_raises(rules_copy):
    (rules_copy / "seat.json").unlink()
    with pytest.raises(FileNotFoundError):
        v.load_rule_files(rules_copy)


def test_broken_rule_json_raises(rules_copy):
    (rules_copy / "leave.json").write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        v.load_rule_files(rules_copy)


def test_broken_chunks_line_raises(tmp_path):
    good = json.dumps({"policy_id": "SKU-X-001"})
    bad_json = tmp_path / "bad.jsonl"
    bad_json.write_text(f"{good}\nnot json\n", encoding="utf-8")
    with pytest.raises(ValueError):
        v.load_policy_ids(bad_json)
    no_id = tmp_path / "noid.jsonl"
    no_id.write_text(f"{good}\n{json.dumps({'title': 'x'})}\n", encoding="utf-8")
    with pytest.raises(KeyError):
        v.load_policy_ids(no_id)


# ---------------------------------------------------------------- US1: source values


def source_problems(rules_dir=None):
    files = v.load_rule_files(rules_dir) if rules_dir else v.load_rule_files()
    return v.find_source_problems(files, v.load_policy_ids())


def test_real_sources_are_valid():
    problems = source_problems()
    assert problems == [], "\n".join(map(str, problems))


def test_real_source_count():
    files = v.load_rule_files()
    count = sum(1 for f in files.values() for _, key, _, _ in v._walk(f) if key == "source")
    assert count == 79


def test_invalid_source_reported_with_location(rules_copy):
    edit_json(rules_copy / "seat.json", lambda d: rule(d, "SEAT-OPEN-HOURS")["source"].append("SKU-LIB-999"))
    problems = source_problems(rules_copy)
    assert len(problems) == 1
    p = problems[0]
    assert (p.kind, p.file, p.rule_id, p.value) == ("INVALID_SOURCE", "seat", "SEAT-OPEN-HOURS", "SKU-LIB-999")
    assert p.json_path.startswith("rules[") and p.json_path.endswith(".source")
    assert "SKU-LIB-999" in str(p) and "SEAT-OPEN-HOURS" in str(p)


def test_empty_or_non_list_source(rules_copy):
    def change(d):
        rule(d, "SEAT-AVAILABLE")["source"] = []
        rule(d, "SEAT-ELIGIBLE-USER")["source"] = "SKU-LIB-016"
    edit_json(rules_copy / "seat.json", change)
    problems = source_problems(rules_copy)
    assert [(p.kind, p.rule_id) for p in problems] == [
        ("EMPTY_OR_NON_LIST_SOURCE", "SEAT-ELIGIBLE-USER"),
        ("EMPTY_OR_NON_LIST_SOURCE", "SEAT-AVAILABLE"),
    ]


def test_nested_sources_are_checked(rules_copy):
    edit_json(rules_copy / "seat.json", lambda d: d["info_only"][0]["source"].append("BAD-ID"))
    edit_json(rules_copy / "grade.json", lambda d: d["source"].append("BAD-ID"))
    problems = source_problems(rules_copy)
    assert [(p.file, p.rule_id, p.json_path, p.value) for p in problems] == [
        ("grade", None, "source", "BAD-ID"),
        ("seat", None, "info_only[0].source", "BAD-ID"),
    ]


def test_policy_id_match_is_exact(rules_copy):
    edit_json(rules_copy / "seat.json",
              lambda d: rule(d, "SEAT-OPEN-HOURS")["source"].extend(["sku-lib-017", "SKU-LIB-017 "]))
    problems = source_problems(rules_copy)
    assert [(p.kind, p.value) for p in problems] == [
        ("INVALID_SOURCE", "sku-lib-017"), ("INVALID_SOURCE", "SKU-LIB-017 ")]


def test_demo_assumption_is_allowed(rules_copy):
    edit_json(rules_copy / "seat.json", lambda d: rule(d, "SEAT-OPEN-HOURS").update(source=["DEMO_ASSUMPTION"]))
    assert source_problems(rules_copy) == []
    edit_json(rules_copy / "seat.json", lambda d: rule(d, "SEAT-OPEN-HOURS").update(source=["demo_assumption"]))
    assert [(p.kind, p.value) for p in source_problems(rules_copy)] == [("INVALID_SOURCE", "demo_assumption")]


# ---------------------------------------------------------------- US2: rule_id uniqueness, seed match



def test_real_rule_ids_unique():
    files = v.load_rule_files()
    problems = v.find_duplicate_rule_ids(files)
    assert problems == [], "\n".join(map(str, problems))
    assert sum(1 for f in files.values() for _, key, _, _ in v._walk(f) if key == "rule_id") == 47


def test_duplicate_rule_id_across_files(rules_copy):
    edit_json(rules_copy / "return.json", lambda d: d["rules"][0].update(rule_id="LEAVE-STATUS"))
    problems = v.find_duplicate_rule_ids(v.load_rule_files(rules_copy))
    assert len(problems) == 1
    p = problems[0]
    assert (p.kind, p.rule_id, p.value) == ("DUPLICATE_RULE_ID", "LEAVE-STATUS", "LEAVE-STATUS")
    assert "leave" in p.file and "return" in p.file
    assert p.json_path.count(";") == 1


def test_duplicate_rule_id_within_file(rules_copy):
    edit_json(rules_copy / "seat.json", lambda d: rule(d, "SEAT-AVAILABLE").update(rule_id="SEAT-ONE-PER-STUDENT"))
    problems = v.find_duplicate_rule_ids(v.load_rule_files(rules_copy))
    assert [(p.kind, p.file, p.value) for p in problems] == [
        ("DUPLICATE_RULE_ID", "seat; seat", "SEAT-ONE-PER-STUDENT")]


def test_scholarship_rule_ids_match_seed():
    seed.validate_rule_ids()
    rules = {s["rule_id"] for s in v.load_rule_files()["scholarship"]["scholarships"]}
    seeded = {row[-1] for row in seed_data.SCHOLARSHIPS}
    assert len(rules) == len(seeded) == 16
    assert rules == seeded


def test_scholarship_removed_or_renamed_is_reported(rules_copy):
    path = rules_copy / "scholarship.json"
    original = path.read_text(encoding="utf-8")
    edit_json(path, lambda d: d.update(scholarships=[s for s in d["scholarships"] if s["rule_id"] != "SCH-LEESB"]))
    with pytest.raises(seed.SeedValidationError) as info:
        seed.validate_rule_ids(path)
    assert (info.value.missing_rule_ids, info.value.extra_rule_ids) == (set(), {"SCH-LEESB"})

    path.write_text(original, encoding="utf-8")
    edit_json(path, lambda d: rule(d, "SCH-CORP", "scholarships").update(rule_id="SCH-CORP-X"))
    with pytest.raises(seed.SeedValidationError) as info:
        seed.validate_rule_ids(path)
    assert (info.value.missing_rule_ids, info.value.extra_rule_ids) == ({"SCH-CORP-X"}, {"SCH-CORP"})
