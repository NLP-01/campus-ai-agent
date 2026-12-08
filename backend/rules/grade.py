"""Grade calculation shared by grade lookup (S-01) and scholarship judgements (S-03).

Everything comes from policies/rules/grade.json (DB_SPEC 3.1): grade points (학칙 제50조), GPA = points ÷
attempted credits over FINALIZED records without `gpa_excluded_reason` (GPA-WEIGHTED, GPA-EXCLUDED), F in
attempted but not earned credits (GPA-F), two decimals truncated (GPA-TRUNCATE), academic warning
(ACADEMIC-WARNING).
"""
from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from functools import cache
from typing import Protocol

from backend.rules.validators import RULES_DIR

# The ACADEMIC-WARNING check written in grade.json. Its numbers other than `value` are read here; a change of
# the expression in the JSON fails the tests until this module follows.
WARNING_CHECK = "term_gpa < value AND NOT (registered_semesters >= 9 AND term_attempted_credits < 10)"
WARNING_EXEMPT_SEMESTERS = 9
WARNING_EXEMPT_CREDITS = 10


@cache
def grade_rules() -> dict:
    return json.loads((RULES_DIR / "grade.json").read_text(encoding="utf-8"))


def rule(rule_id: str) -> dict:
    return next(item for item in grade_rules()["rules"] if item["rule_id"] == rule_id)


class GradeRecord(Protocol):
    credits: int
    grade_status: str
    grade_code: str | None
    gpa_excluded_reason: str | None


@dataclass(frozen=True)
class GpaSummary:
    gpa: float | None  # None with no counted credits
    attempted_credits: int  # denominator: FINALIZED records without gpa_excluded_reason, F included
    earned_credits: int  # D0 or better


def truncate(value: Fraction) -> float:
    scale = 10 ** rule("GPA-TRUNCATE")["value"]
    return math.floor(value * scale) / scale


def summarize(records: Iterable[GradeRecord]) -> GpaSummary:
    """GPA of the given records. ONGOING and excluded (RETAKEN, FORFEITED) records are skipped."""
    points = grade_rules()["grade_points"]
    counted = [r for r in records if r.grade_status == "FINALIZED" and r.gpa_excluded_reason is None]
    attempted = sum(r.credits for r in counted)
    earned = sum(r.credits for r in counted if r.grade_code != "F")
    total = sum((Fraction(str(points[r.grade_code])) * r.credits for r in counted), Fraction(0))
    return GpaSummary(truncate(total / attempted) if attempted else None, attempted, earned)


def academic_warning(term_gpa: float | None, term_attempted_credits: int, registered_semesters: int) -> bool:
    """ACADEMIC-WARNING: term GPA below 1.6, except a student registered 9+ semesters with under 10 credits."""
    if term_gpa is None:
        return False
    exempt = registered_semesters >= WARNING_EXEMPT_SEMESTERS and term_attempted_credits < WARNING_EXEMPT_CREDITS
    return term_gpa < rule("ACADEMIC-WARNING")["value"] and not exempt
