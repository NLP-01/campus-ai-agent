"""Scholarship judgements (S-03): `check_scholarship`, `check_all_scholarships` and the SCHOLARSHIP branch of
`check_cancel`.

Rules, messages and sources come from policies/rules/scholarship.json (constitution III); grade points and
truncation from grade.json. Every date is `ctx.demo_date` (constitution V). The result follows the JSON
`status_resolution` order: non-grade failure → no basis term → grades not finalized → grade failure →
extra requirements.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from fractions import Fraction
from functools import cache

from sqlalchemy import Connection, Row, text

from backend.rules.validators import RULES_DIR
from backend.services.contracts import (AllScholarshipEligibility, Check, EligibilityStatus, ErrorBody, ErrorCode,
                                        ScholarshipBasis, ScholarshipEligibility, ScholarshipResultItem,
                                        ServiceContext, ServiceError, TermId)
from backend.services.students import target_semester_no
from backend.services.terms import next_term_id

STATUS_ORDER: tuple[EligibilityStatus, ...] = ("ELIGIBLE", "NEEDS_VERIFICATION", "PENDING_GRADES", "NOT_ELIGIBLE")
APPLICABLE: tuple[EligibilityStatus, ...] = ("ELIGIBLE", "NEEDS_VERIFICATION")

# Check expressions used in scholarship.json → (check name, fact key, comparison). A new expression in the
# JSON must be added here; tests fail on an unknown one.
EXPRESSIONS: dict[str, tuple[str, str, str]] = {
    "basis_term_gpa >= value": ("gpa", "gpa", ">="),
    "basis_term_earned_credits >= value": ("earned_credits", "earned_credits", ">="),
    "income_bracket == value": ("income_bracket", "income_bracket", "=="),
    "income_bracket IN value": ("income_bracket", "income_bracket", "in"),
    "basis_term_gpa - prior_term_gpa >= value": ("gpa_improvement", "gpa_improvement", ">="),
    "prior_term_gpa >= value": ("prior_gpa", "prior_gpa", ">="),
}

# Texts the JSON states as rules but not as user messages (status_resolution 2, SCH-STATUS·SCH-REGULAR-TERM
# notes, SCH-MYEONHAK-A note / DB_SPEC 5.2 주의).
FIRST_TERM_MESSAGE = "입학 첫 학기는 직전학기 성적이 없어 대상이 아닙니다. 신입생 장학은 입학 성적으로 별도 선발합니다."
FIRST_TERM_WAIVED = "입학 첫 학기는 성적기준 없이 판정했습니다."
RETURN_PENDING_NOTE = "복학 신청이 승인된다는 전제로 한 판정입니다."
REGULAR_TERM_NOTE = "장학위원회 결정에 따른 정규학기 초과 지급 예외는 판정하지 않습니다. 장학과에 문의하세요."
SCHOLARSHIP_NOTES = {
    "SCH-MYEONHAK-A": "등록금 전액 장학이므로 다른 장학금과 이중수혜할 수 없습니다(생활비성 장학 제외).",
}
METHOD_GUIDE = {
    "AUTO_SELECTION": "신청 없이 학교가 선발합니다",
    "PORTAL": "서경포탈 장학신청에서 직접 신청합니다",
    "EMAIL": "증빙서류를 장학과 메일로 제출합니다",
    "NOTICE": "학기별 공지를 확인해 신청합니다",
}
PORTAL_SUPPORTED_GUIDE = "대신 신청할 수 있습니다"


# ---------------------------------------------------------------- rule JSON


@cache
def _rule_file(name: str) -> dict:
    return json.loads((RULES_DIR / f"{name}.json").read_text(encoding="utf-8"))


@cache
def _common_rules() -> dict[str, dict]:
    return {rule["rule_id"]: rule for rule in _rule_file("scholarship")["common_rules"]}


@cache
def scholarship_rules() -> dict[str, dict]:
    """rule_id → scholarship entry of scholarship.json."""
    return {rule["rule_id"]: rule for rule in _rule_file("scholarship")["scholarships"]}


def apply_supported(rule_id: str) -> bool:
    return bool(scholarship_rules()[rule_id]["apply_supported"])


# ---------------------------------------------------------------- student facts


@dataclass(frozen=True)
class TermGrades:
    term_id: TermId
    grade_release_date: str
    finalized: bool
    gpa: float | None  # None while not finalized or with no counted credits
    earned_credits: int | None


@dataclass(frozen=True)
class Facts:
    """Everything a judgement needs about the student, read once per (target, basis) term pair."""

    target_term_id: TermId
    target_semester_no: int
    target_term_status: str
    return_pending: bool
    income_bracket: str | None
    basis: TermGrades | None  # None = NO_BASIS_TERM (entry term is the target)
    prior: TermGrades | None

    def value(self, key: str) -> object:
        basis, prior = self.basis, self.prior
        if key == "income_bracket":
            return self.income_bracket
        if key == "gpa":
            return basis.gpa if basis else None
        if key == "earned_credits":
            return basis.earned_credits if basis else None
        if key == "prior_gpa":
            return prior.gpa if prior else None
        if key == "gpa_improvement":
            if not basis or not prior or basis.gpa is None or prior.gpa is None:
                return None
            return float(Fraction(str(basis.gpa)) - Fraction(str(prior.gpa)))
        raise KeyError(key)


def _truncate(value: Fraction, digits: int) -> float:
    scale = 10 ** digits
    return math.floor(value * scale) / scale


def term_grades(conn: Connection, ctx: ServiceContext, term_id: TermId) -> TermGrades:
    """GPA and earned credits of one term (grade.json): FINALIZED records only, excluded records skipped,
    F counts in attempted but not earned credits, GPA truncated at two decimals. Not finalized before the
    grade release date or while any record of the term is still ONGOING."""
    release = conn.execute(text("SELECT grade_release_date FROM academic_terms WHERE term_id = :term_id"),
                           {"term_id": term_id}).scalar_one()
    rows = conn.execute(
        text("SELECT e.grade_status, e.grade_code, e.gpa_excluded_reason, c.credits FROM enrollments AS e"
             " JOIN courses AS c ON c.course_id = e.course_id"
             " WHERE e.student_id = :student_id AND c.term_id = :term_id"),
        {"student_id": ctx.student_id, "term_id": term_id},
    ).all()
    finalized = ctx.demo_date.isoformat() >= release and all(row.grade_status == "FINALIZED" for row in rows)
    if not finalized:
        return TermGrades(term_id, release, False, None, None)
    grade_file = _rule_file("grade")
    points = grade_file["grade_points"]
    digits = next(rule["value"] for rule in grade_file["rules"] if rule["rule_id"] == "GPA-TRUNCATE")
    counted = [row for row in rows if row.gpa_excluded_reason is None]
    attempted = sum(row.credits for row in counted)
    earned = sum(row.credits for row in counted if row.grade_code != "F")
    total = sum(Fraction(str(points[row.grade_code])) * row.credits for row in counted)
    gpa = _truncate(total / attempted, digits) if attempted else None
    return TermGrades(term_id, release, True, gpa, earned)


def _last_term_with_records(conn: Connection, student_id: int, before_start: str, inclusive: bool) -> TermId | None:
    op = "<=" if inclusive else "<"
    return conn.execute(
        text("SELECT t.term_id FROM enrollments AS e JOIN courses AS c ON c.course_id = e.course_id"
             " JOIN academic_terms AS t ON t.term_id = c.term_id"
             f" WHERE e.student_id = :student_id AND t.start_date {op} :start"
             " ORDER BY t.start_date DESC LIMIT 1"),
        {"student_id": student_id, "start": before_start},
    ).scalar_one_or_none()


def _target_status(conn: Connection, student_id: int, academic_status: str,
                   target_term_id: TermId) -> tuple[str, bool]:
    """derived_values.target_term_status: (expected status in the target term, return still PENDING)."""
    def active(app_type: str) -> str | None:
        return conn.execute(
            text("SELECT status FROM academic_applications WHERE student_id = :student_id"
                 " AND target_term_id = :term_id AND application_type = :type"
                 " AND status IN ('PENDING', 'APPROVED') LIMIT 1"),
            {"student_id": student_id, "term_id": target_term_id, "type": app_type},
        ).scalar_one_or_none()

    if academic_status == "ENROLLED":
        return ("ON_LEAVE" if active("LEAVE") else "ENROLLED"), False
    if academic_status == "ON_LEAVE":
        returning = active("RETURN")
        if returning:
            return "ENROLLED", returning == "PENDING"
    return academic_status, False


def student_facts(conn: Connection, ctx: ServiceContext, target_term_id: TermId, basis_term_id: TermId) -> Facts:
    student = conn.execute(
        text("SELECT academic_status, income_bracket FROM students WHERE student_id = :student_id"),
        {"student_id": ctx.student_id},
    ).one_or_none()
    if student is None:
        raise ServiceError({"code": ErrorCode.NOT_FOUND, "message": "학생 정보를 찾을 수 없습니다."})
    status, return_pending = _target_status(conn, ctx.student_id, student.academic_status, target_term_id)
    basis_start = conn.execute(text("SELECT start_date FROM academic_terms WHERE term_id = :term_id"),
                               {"term_id": basis_term_id}).scalar_one()
    basis_id = _last_term_with_records(conn, ctx.student_id, basis_start, inclusive=True)
    basis = prior = None
    if basis_id is not None:
        basis = term_grades(conn, ctx, basis_id)
        own_start = conn.execute(text("SELECT start_date FROM academic_terms WHERE term_id = :term_id"),
                                 {"term_id": basis_id}).scalar_one()
        prior_id = _last_term_with_records(conn, ctx.student_id, own_start, inclusive=False)
        prior = term_grades(conn, ctx, prior_id) if prior_id else None
    return Facts(target_term_id, target_semester_no(conn, ctx, target_term_id), status, return_pending,
                 student.income_bracket, basis, prior)


# ---------------------------------------------------------------- one judgement


@dataclass
class _Item:
    check: Check
    grade_based: bool
    message: str
    reason_code: ErrorCode


@dataclass
class Judgement:
    status: EligibilityStatus
    items: list[_Item]
    notes: list[str]
    first_term: bool  # NO_BASIS_TERM with NOT_APPLICABLE

    @property
    def failed(self) -> list[_Item]:
        return [item for item in self.items if item.check["passed"] is False]


def _threshold(value: object, facts: Facts) -> object:
    """Resolves a value keyed by income bracket (SCH-MYEONHAK-B: {"Q1~Q9": 2.0, "A|B": 1.6})."""
    if not isinstance(value, dict):
        return value
    bracket = facts.income_bracket
    for key, threshold in value.items():
        if "~" in key:
            low, high = (int(part.lstrip("Q")) for part in key.split("~"))
            names = {f"Q{n}" for n in range(low, high + 1)}
        else:
            names = set(key.split("|"))
        if bracket in names:
            return threshold
    return None


def _exception_value(check: dict, facts: Facts) -> object:
    exception = check.get("exception")
    if exception:
        match = re.fullmatch(r"target_semester_no == (\d+)", exception["if"])
        if match is None:
            raise ValueError(f"unsupported exception: {exception['if']}")
        if facts.target_semester_no == int(match.group(1)):
            return exception["value"]
    return check["value"]


def _compare(op: str, actual: object, required: object) -> bool:
    if actual is None or required is None:
        return False
    if op == ">=":
        return actual >= required
    if op == "==":
        return actual == required
    return actual in required  # "in"


def _required_text(op: str, value: object) -> object:
    return f">= {value}" if op == ">=" else value


def judge(row: Row, facts: Facts, applied_status: str | None, demo_day: str) -> Judgement:
    """Applies the common rules and the scholarship's own checks to the student facts."""
    rule = scholarship_rules()[row.rule_id]
    common = _common_rules()
    items: list[_Item] = []

    def add(rule_id: str, required: object, actual: object, passed: bool, source: list[str], grade_based: bool,
            message: str, reason_code: str = ErrorCode.NOT_ELIGIBLE) -> None:
        items.append(_Item({"rule": rule_id, "required": required, "actual": actual, "passed": passed,
                            "source": list(source)}, grade_based, message, ErrorCode(reason_code)))

    def add_common(rule_id: str, required: object, actual: object, passed: bool) -> None:
        r = common[rule_id]
        add(rule_id, required, actual, passed, r["source"], r["grade_based"], r["message"], r["reason_code"])

    warning = common["SCH-NOT-ACADEMIC-WARNING"]
    add_common("SCH-NOT-ACADEMIC-WARNING", f">= {warning['value']}", facts.value("gpa"),
               _compare(">=", facts.value("gpa"), warning["value"]))
    add_common("SCH-STATUS", "ENROLLED (대상 학기)", facts.target_term_status, facts.target_term_status == "ENROLLED")
    regular = common["SCH-REGULAR-TERM"]
    add_common("SCH-REGULAR-TERM", f"<= {regular['value']}", facts.target_semester_no,
               facts.target_semester_no <= regular["value"])
    if common["SCH-APPLICATION-WINDOW"]["applies_to"] == row.application_method:
        add_common("SCH-APPLICATION-WINDOW", f"{row.application_start}~{row.application_end}", demo_day,
                   row.application_start <= demo_day <= row.application_end)
    if common["SCH-NO-DUPLICATE"]["applies_to"] == row.application_method:
        add_common("SCH-NO-DUPLICATE", None, applied_status, applied_status is None)
    for check in rule["checks"]:
        name, key, op = EXPRESSIONS[check["check"]]
        value = _threshold(_exception_value(check, facts), facts)
        actual = facts.value(key)
        add(f"{row.rule_id}.{name}", _required_text(op, value), actual, _compare(op, actual, value),
            check["source"], check["grade_based"], check["message"])

    notes: list[str] = []
    first_term = False
    grade_items = [item for item in items if item.grade_based]
    if facts.basis is None:
        policy = rule.get("first_term_policy", _rule_file("scholarship")["first_term_policy_default"])
        if policy == "WAIVE_GRADE_CHECKS":
            items = [item for item in items if not item.grade_based]
            notes.append(FIRST_TERM_WAIVED)
        else:
            first_term = True
            notes.append(FIRST_TERM_MESSAGE)
    elif not facts.basis.finalized:
        for item in grade_items:
            item.check["actual"], item.check["passed"] = None, None

    non_grade_failed = any(item.check["passed"] is False for item in items if not item.grade_based)
    if non_grade_failed or first_term:
        status: EligibilityStatus = "NOT_ELIGIBLE"
    elif facts.basis is not None and not facts.basis.finalized:
        status = "PENDING_GRADES"
        notes.append(f"{facts.basis.term_id} 성적 확정({facts.basis.grade_release_date}) 후 성적 조건을 판정합니다.")
    elif any(item.check["passed"] is False for item in items):
        status = "NOT_ELIGIBLE"
    else:
        status = "NEEDS_VERIFICATION" if rule["extra_requirements"] else "ELIGIBLE"

    if facts.return_pending:
        notes.append(RETURN_PENDING_NOTE)
    if any(item.check["rule"] == "SCH-REGULAR-TERM" and item.check["passed"] is False for item in items):
        notes.append(REGULAR_TERM_NOTE)
    if row.rule_id in SCHOLARSHIP_NOTES:
        notes.append(SCHOLARSHIP_NOTES[row.rule_id])
    return Judgement(status, items, notes, first_term)


def _basis(facts: Facts) -> ScholarshipBasis:
    basis = facts.basis
    return {"target_term_id": facts.target_term_id, "target_semester_no": facts.target_semester_no,
            "term_id": basis.term_id if basis else None, "finalized": basis.finalized if basis else False,
            "grade_release_date": basis.grade_release_date if basis else None}


def _scholarship_row(conn: Connection, scholarship_id: int) -> Row:
    row = conn.execute(
        text("SELECT scholarship_id, name, target_term_id, basis_term_id, application_method, application_start,"
             " application_end, rule_id FROM scholarships WHERE scholarship_id = :id"),
        {"id": scholarship_id},
    ).one_or_none()
    if row is None:
        raise ServiceError({"code": ErrorCode.NOT_FOUND, "message": f"장학금 {scholarship_id}번을 찾을 수 없습니다.",
                            "details": {"scholarship_id": scholarship_id}})
    return row


def _applied_statuses(conn: Connection, student_id: int) -> dict[int, str]:
    rows = conn.execute(text("SELECT scholarship_id, status FROM scholarship_applications"
                             " WHERE student_id = :student_id"), {"student_id": student_id})
    return {row.scholarship_id: row.status for row in rows}


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


# ---------------------------------------------------------------- public judgements


def check_scholarship(conn: Connection, ctx: ServiceContext, scholarship_id: int) -> ScholarshipEligibility:
    """`check_scholarship_eligibility(scholarship_id)` (API_SPEC 4.5). Unknown id → ServiceError(NOT_FOUND)."""
    row = _scholarship_row(conn, scholarship_id)
    rule = scholarship_rules()[row.rule_id]
    facts = student_facts(conn, ctx, row.target_term_id, row.basis_term_id)
    result = judge(row, facts, _applied_statuses(conn, ctx.student_id).get(row.scholarship_id),
                   ctx.demo_date.isoformat())
    eligibility: ScholarshipEligibility = {
        "scholarship_id": row.scholarship_id, "name": row.name, "rule_id": row.rule_id,
        "application_method": row.application_method, "apply_supported": bool(rule["apply_supported"]),
        "status": result.status, "basis": _basis(facts), "checks": [item.check for item in result.items],
        "extra_requirements": list(rule["extra_requirements"]), "notes": result.notes,
    }
    if rule["selection"]:
        eligibility["selection"] = list(rule["selection"])
    return eligibility


def _summary_item(row: Row, result: Judgement, facts: Facts) -> ScholarshipResultItem:
    rule = scholarship_rules()[row.rule_id]
    supported = bool(rule["apply_supported"])
    item: ScholarshipResultItem = {
        "scholarship_id": row.scholarship_id, "rule_id": row.rule_id, "name": row.name, "status": result.status,
        "application_method": row.application_method, "apply_supported": supported,
        "source": list(rule["source"]),
    }
    if result.status == "ELIGIBLE":
        guide = PORTAL_SUPPORTED_GUIDE if supported else METHOD_GUIDE[row.application_method]
        item["summary"] = f"기준 충족. {guide}"
    elif result.status == "PENDING_GRADES":
        item["summary"] = f"{facts.basis.term_id} 성적 확정({facts.basis.grade_release_date}) 후 판정"
    elif result.status == "NEEDS_VERIFICATION":
        item["extra_requirements"] = list(rule["extra_requirements"])
    else:
        failed = result.failed
        if result.first_term:
            failed = [i for i in failed if not i.grade_based]
        item["failed"] = _unique([i.message for i in failed] + ([FIRST_TERM_MESSAGE] if result.first_term else []))
        item["source"] = _unique([s for i in failed for s in i.check["source"]]) or list(rule["source"])
    if result.status in APPLICABLE and rule["selection"]:
        item["selection"] = list(rule["selection"])
    return item


def check_all_scholarships(conn: Connection, ctx: ServiceContext) -> AllScholarshipEligibility:
    """`check_scholarship_eligibility()` without arguments (API_SPEC 4.5.1): every scholarship whose target is
    the nearest term not started by `demo_date`, `hide_in_summary` ones omitted, sorted by status."""
    target = next_term_id(conn, ctx.demo_date)
    if target is None:
        raise ServiceError({"code": ErrorCode.NOT_FOUND, "message": "판정할 다음 학기가 없습니다."})
    rows = conn.execute(
        text("SELECT scholarship_id, name, target_term_id, basis_term_id, application_method, application_start,"
             " application_end, rule_id FROM scholarships WHERE target_term_id = :term ORDER BY scholarship_id"),
        {"term": target},
    ).all()
    applied = _applied_statuses(conn, ctx.student_id)
    facts_by_basis: dict[TermId, Facts] = {}
    results: list[ScholarshipResultItem] = []
    candidates: list[int] = []
    for row in rows:
        if row.basis_term_id not in facts_by_basis:
            facts_by_basis[row.basis_term_id] = student_facts(conn, ctx, target, row.basis_term_id)
        facts = facts_by_basis[row.basis_term_id]
        result = judge(row, facts, applied.get(row.scholarship_id), ctx.demo_date.isoformat())
        rule = scholarship_rules()[row.rule_id]
        if result.status == "ELIGIBLE" and row.application_method == "PORTAL" and rule["apply_supported"]:
            candidates.append(row.scholarship_id)
        if not rule["hide_in_summary"]:
            results.append(_summary_item(row, result, facts))
    results.sort(key=lambda item: STATUS_ORDER.index(item["status"]))

    facts = facts_by_basis[rows[0].basis_term_id] if rows else student_facts(conn, ctx, target, target)
    basis = _basis(facts)
    if facts.basis is not None and facts.basis.finalized:
        basis["gpa"], basis["earned_credits"] = facts.basis.gpa, facts.basis.earned_credits
    basis["target_term_status"] = facts.target_term_status
    basis["income_bracket"] = facts.income_bracket
    return {"basis": basis, "results": results, "apply_candidates": candidates}


def apply_failure(eligibility: ScholarshipEligibility) -> ErrorBody | None:
    """The error `scholarships.apply` raises, or None when the student can apply.

    Not a PORTAL scholarship the agent applies for → APPLY_NOT_SUPPORTED. Otherwise the first failed
    non-grade check (rule order, its reason_code), then PENDING_GRADES, then the first failed grade check.
    """
    method = eligibility["application_method"]
    if method != "PORTAL" or not eligibility["apply_supported"]:
        faq = _rule_file("scholarship")["application_methods"][method]
        return {"code": ErrorCode.APPLY_NOT_SUPPORTED,
                "message": f"{eligibility['name']}은(는) 대신 신청할 수 없습니다. {METHOD_GUIDE[method]}.",
                "details": {"application_method": method, "apply_supported": eligibility["apply_supported"],
                            "guide": faq, "source": ["SKU-FAQ-016"]}}
    if eligibility["status"] in APPLICABLE:
        return None
    rule_messages = {rule_id: (r["message"], r["reason_code"]) for rule_id, r in _common_rules().items()}
    own = scholarship_rules()[eligibility["rule_id"]]["checks"]
    for check in own:
        rule_messages[f"{eligibility['rule_id']}.{EXPRESSIONS[check['check']][0]}"] = (check["message"],
                                                                                       ErrorCode.NOT_ELIGIBLE)
    failed = [check for check in eligibility["checks"] if check["passed"] is False]
    grade_rules = {rule_id for rule_id, r in _common_rules().items() if r["grade_based"]} | {
        f"{eligibility['rule_id']}.{EXPRESSIONS[c['check']][0]}" for c in own if c["grade_based"]}
    non_grade = [check for check in failed if check["rule"] not in grade_rules]
    basis = eligibility["basis"]
    if non_grade:
        check = non_grade[0]
    elif eligibility["status"] == "PENDING_GRADES":
        return {"code": ErrorCode.NOT_ELIGIBLE,
                "message": f"{basis['term_id']} 성적이 확정({basis['grade_release_date']})된 뒤 신청할 수 있습니다.",
                "details": {"status": "PENDING_GRADES", "grade_release_date": basis["grade_release_date"]}}
    elif basis["term_id"] is None:
        return {"code": ErrorCode.NOT_ELIGIBLE, "message": FIRST_TERM_MESSAGE, "details": {"status": "NOT_ELIGIBLE"}}
    else:
        check = failed[0]
    message, code = rule_messages[check["rule"]]
    return {"code": ErrorCode(code), "message": message,
            "details": {"rule": check["rule"], "source": list(check["source"]),
                        "required": check["required"], "actual": check["actual"]}}


def check_cancel_scholarship(conn: Connection, ctx: ServiceContext, application_id: int) -> ErrorBody | None:
    """`check_cancel(kind="SCHOLARSHIP")`: None = own application in PENDING (DB_SPEC 5.2 취소)."""
    status = conn.execute(
        text("SELECT status FROM scholarship_applications WHERE application_id = :application_id"
             " AND student_id = :student_id"),
        {"application_id": application_id, "student_id": ctx.student_id},
    ).scalar_one_or_none()
    if status is None:
        return {"code": ErrorCode.NOT_FOUND, "message": "해당 장학금 신청을 찾을 수 없습니다."}
    if status != "PENDING":
        return {"code": ErrorCode.NOT_CANCELLABLE,
                "message": "접수 대기(PENDING) 중인 신청만 취소할 수 있습니다. 승인·반려·취소된 신청은 취소할 수 없습니다.",
                "details": {"status": status}}
    return None
