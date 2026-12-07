"""Immutable policy corpus records and JSONL loading."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping


_REQUIRED = ("policy_id", "version", "regulation", "section", "categories", "text")
POLICY_CATEGORIES = frozenset({
    "leave", "return", "grade", "attendance", "scholarship", "seat", "enrollment", "general",
})


def validate_category(category: str | None) -> str | None:
    """Validate the optional policy category used by the search indexes."""
    if category is not None and (not isinstance(category, str) or category not in POLICY_CATEGORIES):
        allowed = ", ".join(sorted(POLICY_CATEGORIES))
        raise ValueError(f"category must be one of: {allowed}")
    return category


@dataclass(frozen=True)
class PolicyChunk:
    """A corpus record with an immutable field container.

    ``metadata`` is immutable at its top level. Nested JSON values retain their
    native types; the current corpus only uses ``source_url`` lists there, and
    the NLP index treats metadata as read-only.
    """

    policy_id: str
    version: str
    regulation: str
    section: str
    categories: tuple[str, ...]
    text: str
    metadata: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not isinstance(self.categories, tuple):
            object.__setattr__(self, "categories", tuple(self.categories))
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))


def _invalid(path: Path, line_no: int, message: str) -> ValueError:
    return ValueError(f"{path}: line {line_no}: {message}")


def load_corpus(path: Path) -> list[PolicyChunk]:
    """Load and validate a UTF-8 JSONL policy corpus without mutating its source."""
    path = Path(path)
    chunks: list[PolicyChunk] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8") as stream:
        for line_no, raw_line in enumerate(stream, 1):
            if not raw_line.strip():
                continue
            try:
                value = json.loads(raw_line)
            except json.JSONDecodeError as error:
                raise _invalid(path, line_no, f"invalid JSON ({error.msg})") from error
            if not isinstance(value, dict):
                raise _invalid(path, line_no, "JSON line must be an object")
            missing = [key for key in _REQUIRED if key not in value]
            if missing:
                raise _invalid(path, line_no, f"missing fields: {', '.join(missing)}")
            for key in _REQUIRED:
                if key == "categories":
                    if (not isinstance(value[key], list) or not value[key]
                            or not all(isinstance(item, str) and item.strip() for item in value[key])):
                        raise _invalid(path, line_no, "categories must be a non-empty list of strings")
                elif not isinstance(value[key], str) or not value[key].strip():
                    raise _invalid(path, line_no, f"{key} must be a non-empty string")
            policy_id = value["policy_id"]
            if policy_id in seen:
                raise _invalid(path, line_no, f"duplicate policy_id: {policy_id}")
            seen.add(policy_id)
            metadata = {key: item for key, item in value.items() if key not in _REQUIRED}
            chunks.append(PolicyChunk(policy_id, value["version"], value["regulation"], value["section"],
                                      tuple(value["categories"]), value["text"], metadata))
    return chunks
