"""Integrity checks for policies/rules/*.json (B-03, SPEC 4.4, constitution VI).

Pure functions: read files, never write. No DB, no network.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parents[2]
RULES_DIR = ROOT / "policies" / "rules"
CHUNKS_PATH = ROOT / "policies" / "chunks.jsonl"
RULE_FILE_NAMES = ("grade", "leave", "return", "scholarship", "seat")
DEMO_ASSUMPTION = "DEMO_ASSUMPTION"


@dataclass(frozen=True)
class Problem:
    kind: str  # INVALID_SOURCE / EMPTY_OR_NON_LIST_SOURCE / DUPLICATE_RULE_ID
    file: str
    rule_id: str | None
    json_path: str
    value: object

    def __str__(self) -> str:
        return f"{self.kind} {self.file} {self.rule_id or '-'} {self.json_path} {self.value!r}"


def load_rule_files(rules_dir: Path = RULES_DIR) -> dict[str, object]:
    """Parse the five rule files. Missing or broken files raise; they never count as passing."""
    rules_dir = Path(rules_dir)
    return {name: json.loads((rules_dir / f"{name}.json").read_text(encoding="utf-8"))
            for name in RULE_FILE_NAMES}


def load_policy_ids(chunks_path: Path = CHUNKS_PATH) -> set[str]:
    """policy_id of every non-blank line in chunks.jsonl. Broken lines raise."""
    ids = set()
    for line in Path(chunks_path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            ids.add(json.loads(line)["policy_id"])
    return ids


def _walk(node: object, path: str = "", rule_id: str | None = None) -> Iterator[tuple[str, str, object, str | None]]:
    """Yield (json_path, key, value, nearest_rule_id) for every dict entry at any depth."""
    if isinstance(node, dict):
        if isinstance(node.get("rule_id"), str):
            rule_id = node["rule_id"]
        for key, value in node.items():
            child = f"{path}.{key}" if path else key
            yield child, key, value, rule_id
            yield from _walk(value, child, rule_id)
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from _walk(item, f"{path}[{index}]", rule_id)


def find_source_problems(rule_files: dict[str, object], policy_ids: set[str]) -> list[Problem]:
    """Every `source` must be a non-empty list of chunks.jsonl policy_ids or DEMO_ASSUMPTION."""
    problems = []
    for name, data in rule_files.items():
        for path, key, value, rule_id in _walk(data):
            if key != "source":
                continue
            if not isinstance(value, list) or not value:
                problems.append(Problem("EMPTY_OR_NON_LIST_SOURCE", name, rule_id, path, value))
                continue
            for item in value:
                if item != DEMO_ASSUMPTION and item not in policy_ids:
                    problems.append(Problem("INVALID_SOURCE", name, rule_id, path, item))
    return problems


def find_duplicate_rule_ids(rule_files: dict[str, object]) -> list[Problem]:
    """A rule_id may appear only once across all rule files (inside a file and between files)."""
    seen: dict[str, list[tuple[str, str]]] = {}
    for name, data in rule_files.items():
        for path, key, value, _ in _walk(data):
            if key == "rule_id":
                seen.setdefault(value, []).append((name, path))
    return [Problem("DUPLICATE_RULE_ID", "; ".join(f for f, _ in where), rule_id,
                    "; ".join(p for _, p in where), rule_id)
            for rule_id, where in seen.items() if len(where) > 1]
