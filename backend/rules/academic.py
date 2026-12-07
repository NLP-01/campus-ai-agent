"""Leave and return judgements (S-04): `check_academic` and `check_cancel(kind="ACADEMIC")`.

Rules, messages and sources come from policies/rules/leave.json and return.json (constitution III). Every
date is `ctx.demo_date` (constitution V). The server decides the leave kind from the student's current
academic status (leave.json `kind_resolution`); GPT never chooses it.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from functools import cache

from sqlalchemy import Connection, Row, text

from backend.rules.validators import RULES_DIR
from backend.services.contracts import (AcademicApplicationType, AcademicEligibility, CancelKind, Check, ErrorBody,
                                        ErrorCode, LeaveKind, ServiceContext, ServiceError, TermId)

REQUESTED_SEMESTERS = 1  # fixed by the server (API_SPEC 4.0)
ACTIVE_STATUSES = ("PENDING", "APPROVED")


@cache
def _rule_set(name: str) -> dict:
    return json.loads((RULES_DIR / f"{name}.json").read_text(encoding="utf-8"))


@cache
def _rules(name: str) -> dict[str, dict]:
    return {rule["rule_id"]: rule for rule in _rule_set(name)["rules"]}


def leave_kind_for(academic_status: str) -> LeaveKind | None:
    """leave.json `kind_resolution`: ENROLLED → GENERAL, ON_LEAVE → RE_LEAVE, otherwise None."""
    return {key: value for key, value in _rule_set("leave")["kind_resolution"].items() if key != "note"}.get(
        academic_status)


def _check(rule: dict, required: object, actual: object, passed: bool) -> Check:
    return {"rule": rule["rule_id"], "required": required, "actual": actual, "passed": passed,
            "source": list(rule["source"])}


def _student(conn: Connection, student_id: int) -> Row:
    row = conn.execute(
        text("SELECT academic_status, entry_term_id, leave_semesters_used, consecutive_leave_semesters"
             " FROM students WHERE student_id = :student_id"),
        {"student_id": student_id},
    ).one_or_none()
    if row is None:
        raise ServiceError({"code": ErrorCode.NOT_FOUND, "message": "학생 정보를 찾을 수 없습니다."})
    return row


def _term(conn: Connection, term_id: TermId) -> Row:
    row = conn.execute(
        text("SELECT term_id, start_date, leave_return_apply_start, leave_return_apply_end, quarter_line_date"
             " FROM academic_terms WHERE term_id = :term_id"),
        {"term_id": term_id},
    ).one_or_none()
    if row is None:
        raise ServiceError({"code": ErrorCode.INVALID_PARAMETER,
                            "message": f"학기 {term_id}을(를) 찾을 수 없습니다. 학기는 'YYYY-N' 형식입니다.",
                            "details": {"target_term_id": term_id}})
    return row


def _active_application(conn: Connection, student_id: int, term_id: TermId) -> str | None:
    """Status of the student's PENDING/APPROVED leave or return application for the term, or None."""
    return conn.execute(
        text("SELECT status FROM academic_applications WHERE student_id = :student_id"
             " AND target_term_id = :term_id AND status IN ('PENDING', 'APPROVED') LIMIT 1"),
        {"student_id": student_id, "term_id": term_id},
    ).scalar_one_or_none()


def re_leave_target(conn: Connection, student_id: int) -> TermId | None:
    """Term right after the current leave term: the target of the latest LEAVE already applied to the
    academic status (leave.json LEAVE-RE-LEAVE-TARGET). None when there is no such record or next term."""
    current_start = conn.execute(
        text("SELECT MAX(t.start_date) FROM academic_applications AS app"
             " JOIN academic_terms AS t ON t.term_id = app.target_term_id"
             " WHERE app.student_id = :student_id AND app.application_type = 'LEAVE'"
             " AND app.applied_to_status_at IS NOT NULL"),
        {"student_id": student_id},
    ).scalar_one()
    if current_start is None:
        return None
    return conn.execute(
        text("SELECT term_id FROM academic_terms WHERE start_date > :start ORDER BY start_date LIMIT 1"),
        {"start": current_start},
    ).scalar_one_or_none()


def _leave_checks(conn: Connection, ctx: ServiceContext, student: Row, kind: LeaveKind, term: Row) -> list[Check]:
    rules = _rules("leave")
    today = ctx.demo_date
    checks: list[Check] = []

    def applies(rule_id: str) -> bool:
        return kind in rules[rule_id]["applies_to"]

    if applies("LEAVE-RE-LEAVE-TARGET"):
        expected = re_leave_target(conn, ctx.student_id)
        checks.append(_check(rules["LEAVE-RE-LEAVE-TARGET"], expected, term.term_id, term.term_id == expected))
    rule = rules["LEAVE-SEMESTERS-PER-APPLICATION"]
    checks.append(_check(rule, rule["value"], REQUESTED_SEMESTERS, REQUESTED_SEMESTERS == rule["value"]))
    if applies("LEAVE-CONSECUTIVE-LIMIT"):
        rule = rules["LEAVE-CONSECUTIVE-LIMIT"]
        after = student.consecutive_leave_semesters + 1
        checks.append(_check(rule, f"<= {rule['value']}", after, after <= rule["value"]))
    rule = rules["LEAVE-TOTAL-LIMIT"]
    after = student.leave_semesters_used + 1
    checks.append(_check(rule, f"<= {rule['value']}", after, after <= rule["value"]))
    if applies("LEAVE-NOT-ENTRY-TERM"):
        checks.append(_check(rules["LEAVE-NOT-ENTRY-TERM"], f"!= {student.entry_term_id}", term.term_id,
                             term.term_id != student.entry_term_id))
    apply_start = date.fromisoformat(term.leave_return_apply_start)
    if applies("LEAVE-APPLICATION-WINDOW"):
        rule = rules["LEAVE-APPLICATION-WINDOW"]
        closes = date.fromisoformat(term.start_date) + timedelta(days=rule["value"]["close_offset_days"])
        last_day = closes - timedelta(days=1)  # shown inclusive; the rule is demo_date < start + 90 days
        checks.append(_check(rule, f"{apply_start} ~ {last_day}", today.isoformat(), apply_start <= today < closes))
    if applies("LEAVE-RE-LEAVE-WINDOW"):
        apply_end = date.fromisoformat(term.leave_return_apply_end)
        checks.append(_check(rules["LEAVE-RE-LEAVE-WINDOW"], f"{apply_start} ~ {apply_end}", today.isoformat(),
                             apply_start <= today <= apply_end))
    active = _active_application(conn, ctx.student_id, term.term_id)
    checks.append(_check(rules["LEAVE-NO-ACTIVE-APPLICATION"], None, active, active is None))
    return checks


def _return_checks(conn: Connection, ctx: ServiceContext, term: Row) -> list[Check]:
    rules = _rules("return")
    today = ctx.demo_date
    apply_start, quarter_line = (date.fromisoformat(term.leave_return_apply_start),
                                 date.fromisoformat(term.quarter_line_date))
    active = _active_application(conn, ctx.student_id, term.term_id)
    return [
        _check(rules["RETURN-APPLICATION-WINDOW"], f"{apply_start} ~ {quarter_line}", today.isoformat(),
               apply_start <= today <= quarter_line),
        _check(rules["RETURN-NO-ACTIVE-APPLICATION"], None, active, active is None),
    ]


def check_academic(conn: Connection, ctx: ServiceContext, type: AcademicApplicationType,
                   target_term_id: TermId) -> AcademicEligibility:
    """`check_academic_application_eligibility(type, target_term_id)` (API_SPEC 4.5.1 academic).

    "Not eligible" is a normal result. An unknown type or term raises `ServiceError(INVALID_PARAMETER)`;
    a missing student raises NOT_FOUND. When the academic-status check fails the other checks are not
    listed, because the leave kind (and so the rule set) cannot be decided.
    """
    if type not in ("LEAVE", "RETURN"):
        raise ServiceError({"code": ErrorCode.INVALID_PARAMETER, "message": "type은 LEAVE 또는 RETURN이어야 합니다.",
                            "details": {"type": type}})
    student = _student(conn, ctx.student_id)
    term = _term(conn, target_term_id)
    result: AcademicEligibility = {"type": type, "target_term_id": target_term_id, "eligible": False, "checks": []}

    if type == "LEAVE":
        kind = leave_kind_for(student.academic_status)
        status_rule = _rules("leave")["LEAVE-STATUS"]
        status_check = _check(status_rule, "ENROLLED 또는 ON_LEAVE", student.academic_status, kind is not None)
        if kind is None:
            result["checks"] = [status_check]
            return result
        result["leave_kind"] = kind
        checks = [status_check, *_leave_checks(conn, ctx, student, kind, term)]
    else:
        status_rule = _rules("return")["RETURN-STATUS"]
        on_leave = student.academic_status == "ON_LEAVE"
        status_check = _check(status_rule, "ON_LEAVE", student.academic_status, on_leave)
        checks = [status_check] if not on_leave else [status_check, *_return_checks(conn, ctx, term)]

    result["checks"] = checks
    result["eligible"] = all(check["passed"] for check in checks)
    return result


def first_failure(eligibility: AcademicEligibility) -> ErrorBody | None:
    """The error the execution function raises: parameter errors first, then the first failed check in
    rule order. None when every check passed."""
    rule_sets = (_rules("leave"), _rules("return"))
    failed = [check for check in eligibility["checks"] if check["passed"] is False]
    if not failed:
        return None

    def rule_of(check: Check) -> dict:
        return next(rules[check["rule"]] for rules in rule_sets if check["rule"] in rules)

    failed.sort(key=lambda check: rule_of(check)["reason_code"] != ErrorCode.INVALID_PARAMETER)
    check = failed[0]
    rule = rule_of(check)
    return {"code": ErrorCode(rule["reason_code"]), "message": rule["message"],
            "details": {"rule": check["rule"], "source": list(check["source"]),
                        "required": check["required"], "actual": check["actual"]}}


def check_cancel(conn: Connection, ctx: ServiceContext, kind: CancelKind, application_id: int) -> ErrorBody | None:
    """Pre-check for `applications.cancel`. None = the student's own application in PENDING.
    Not own (or missing) → NOT_FOUND, not PENDING → NOT_CANCELLABLE (DB_SPEC 5.3, API_SPEC 8장).
    kind=SCHOLARSHIP is judged in `backend.rules.scholarship` (S-03)."""
    if kind == "SCHOLARSHIP":
        from backend.rules.scholarship import check_cancel_scholarship
        return check_cancel_scholarship(conn, ctx, application_id)
    if kind != "ACADEMIC":
        return {"code": ErrorCode.INVALID_PARAMETER, "message": "kind는 SCHOLARSHIP 또는 ACADEMIC이어야 합니다.",
                "details": {"kind": kind}}
    status = conn.execute(
        text("SELECT status FROM academic_applications WHERE application_id = :application_id"
             " AND student_id = :student_id"),
        {"application_id": application_id, "student_id": ctx.student_id},
    ).scalar_one_or_none()
    if status is None:
        return {"code": ErrorCode.NOT_FOUND, "message": "해당 휴·복학 신청을 찾을 수 없습니다."}
    if status != "PENDING":
        return {"code": ErrorCode.NOT_CANCELLABLE,
                "message": "접수 대기(PENDING) 중인 신청만 취소할 수 있습니다. 승인·반려·취소된 신청은 취소할 수 없습니다.",
                "details": {"status": status}}
    return None
