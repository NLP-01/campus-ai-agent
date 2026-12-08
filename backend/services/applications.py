"""Leave and return applications: apply, cancel and term transitions (S-04, API_SPEC 4.0·4.6, DB_SPEC 3.2·5.3).
`cancel(kind="SCHOLARSHIP")` cancels a scholarship application (S-03, DB_SPEC 5.2).

`list_for_admin` and `decide` are the Mock approval panel's functions (P-03, API_SPEC 7장).
`list_mine` (GET /api/me/applications) belongs to P-01 and is not implemented here.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import Connection, text

from backend import rules
from backend.rules.academic import REQUESTED_SEMESTERS, first_failure
from backend.services import seats
from backend.services.contracts import (AcademicApplicationType, CancelKind, ErrorCode, MyApplications, ServiceContext,
                                        ServiceError, TermId, TermTransition, WriteResult)
from backend.services.students import _get_student

TYPE_LABEL = {("LEAVE", "GENERAL"): "일반휴학", ("LEAVE", "RE_LEAVE"): "재휴학", ("RETURN", None): "복학"}


def apply_academic(conn: Connection, ctx: ServiceContext, type: AcademicApplicationType,
                   target_term_id: TermId, reason: str | None = None) -> WriteResult:
    """Execution of `apply_academic_application`, inside the caller's `BEGIN IMMEDIATE` transaction.

    Re-runs `rules.check_academic`, then inserts a PENDING application. The leave kind comes from the
    judgement (server-decided) and the number of semesters is fixed at 1. The academic status is unchanged.
    """
    eligibility = rules.check_academic(conn, ctx, type, target_term_id)
    error = first_failure(eligibility)
    if error is not None:
        raise ServiceError(error)
    kind = eligibility.get("leave_kind")
    application_id = conn.execute(
        text("INSERT INTO academic_applications"
             " (student_id, target_term_id, application_type, leave_kind, requested_semesters, reason)"
             " VALUES (:student_id, :term_id, :type, :kind, :semesters, :reason)"),
        {"student_id": ctx.student_id, "term_id": target_term_id, "type": type, "kind": kind,
         "semesters": REQUESTED_SEMESTERS if type == "LEAVE" else None, "reason": reason},
    ).lastrowid
    label = TYPE_LABEL[(type, kind)]
    return {"type": "academic_application", "id": application_id, "status": "PENDING",
            "message": f"{target_term_id}학기 {label} 신청이 접수되었습니다. 지도교수·학과장 승인 후 처리됩니다."}


def cancel(conn: Connection, ctx: ServiceContext, kind: CancelKind, application_id: int) -> WriteResult:
    """Execution of `cancel_application` (both kinds), inside the caller's transaction. Only PENDING is
    cancellable."""
    error = rules.check_cancel(conn, ctx, kind, application_id)
    if error is not None:
        raise ServiceError(error)
    if kind == "SCHOLARSHIP":
        name = conn.execute(
            text("UPDATE scholarship_applications SET status = 'CANCELLED', decided_at = CURRENT_TIMESTAMP"
                 " WHERE application_id = :application_id AND status = 'PENDING'"
                 " RETURNING (SELECT name FROM scholarships AS s"
                 "  WHERE s.scholarship_id = scholarship_applications.scholarship_id)"),
            {"application_id": application_id},
        ).scalar_one()
        return {"type": "application_cancel", "id": application_id, "status": "CANCELLED",
                "message": f"{name} 신청을 취소했습니다. 취소 후에는 같은 장학금에 다시 신청할 수 없습니다."}
    row = conn.execute(
        text("UPDATE academic_applications SET status = 'CANCELLED', decided_at = CURRENT_TIMESTAMP"
             " WHERE application_id = :application_id AND status = 'PENDING'"
             " RETURNING target_term_id, application_type, leave_kind"),
        {"application_id": application_id},
    ).one()
    label = TYPE_LABEL[(row.application_type, row.leave_kind)]
    return {"type": "application_cancel", "id": application_id, "status": "CANCELLED",
            "message": f"{row.target_term_id}학기 {label} 신청을 취소했습니다."}


def list_mine(conn: Connection, ctx: ServiceContext) -> MyApplications:
    """`get_my_applications` / GET /api/me/applications (P-01, API_SPEC 4.6): the session student's
    scholarship and leave/return applications, newest first, and the active seat.

    `cancellable` is the cancel pre-check (`rules.check_cancel`) passing, so the menu and the
    `cancel_application` tool always agree.
    """
    _get_student(conn, ctx)
    scholarship_rows = conn.execute(
        text("SELECT a.application_id, s.name, a.status, a.applied_at FROM scholarship_applications AS a"
             " JOIN scholarships AS s ON s.scholarship_id = a.scholarship_id"
             " WHERE a.student_id = :student_id ORDER BY a.applied_at DESC, a.application_id DESC"),
        {"student_id": ctx.student_id},
    ).all()
    academic_rows = conn.execute(
        text("SELECT application_id, application_type, target_term_id, leave_kind, requested_semesters, status,"
             " applied_at, applied_to_status_at FROM academic_applications WHERE student_id = :student_id"
             " ORDER BY applied_at DESC, application_id DESC"),
        {"student_id": ctx.student_id},
    ).all()
    return {
        "scholarship_applications": [
            {"application_id": row.application_id, "scholarship_name": row.name, "status": row.status,
             "applied_at": _utc_iso(row.applied_at),
             "cancellable": rules.check_cancel(conn, ctx, "SCHOLARSHIP", row.application_id) is None}
            for row in scholarship_rows],
        "academic_applications": [
            {"application_id": row.application_id, "type": row.application_type,
             "target_term_id": row.target_term_id, "leave_kind": row.leave_kind,
             "requested_semesters": row.requested_semesters, "status": row.status,
             "applied_to_status_at": _utc_iso(row.applied_to_status_at),
             "cancellable": rules.check_cancel(conn, ctx, "ACADEMIC", row.application_id) is None}
            for row in academic_rows],
        "active_seat": seats.get_active(conn, ctx),
    }


def _counted_through(conn: Connection) -> str:
    """Start date of the last term whose start already added 1 to `registered_semesters`.

    Kept in the SQLite header (`PRAGMA user_version`, YYYYMMDD) so it is part of the caller's transaction and
    goes back to 0 when the database is rebuilt. 0 means the seed state: the seed counts semesters through
    the latest term that has course records (DB_SPEC 7장, 2026-2).
    """
    stored = conn.execute(text("PRAGMA user_version")).scalar_one()
    if stored:
        return date(stored // 10000, stored // 100 % 100, stored % 100).isoformat()
    return conn.execute(text("SELECT MAX(t.start_date) FROM courses AS c"
                             " JOIN academic_terms AS t ON t.term_id = c.term_id")).scalar_one()


def _set_counted_through(conn: Connection, start_date: str) -> None:
    conn.execute(text(f"PRAGMA user_version = {int(date.fromisoformat(start_date).strftime('%Y%m%d'))}"))


def apply_term_transitions(conn: Connection, demo_date: date) -> list[TermTransition]:
    """Applies APPROVED leave/return applications whose target term has started, adds 1 to
    `registered_semesters` of students who start a new term enrolled, and finalizes grades of terms whose
    grade release date has passed (DB_SPEC 3.2). Idempotent; runs in the caller's transaction.

    Terms that started since the last run are handled oldest first: the applications for that term are
    applied, then students enrolled at its start are counted, so a student returning that term is counted
    and one taking leave is not. Returns only academic-status changes (RE_LEAVE keeps ON_LEAVE and is still
    listed: it was applied).
    """
    day = demo_date.isoformat()
    transitions: list[TermTransition] = []
    new_terms = conn.execute(
        text("SELECT start_date FROM academic_terms WHERE start_date > :counted AND start_date <= :day"
             " ORDER BY start_date"),
        {"counted": _counted_through(conn), "day": day},
    ).scalars().all()
    for start_date in new_terms:
        transitions += _apply_applications(conn, start_date)
        conn.execute(text("UPDATE students SET registered_semesters = registered_semesters + 1"
                          " WHERE academic_status = 'ENROLLED'"))
        _set_counted_through(conn, start_date)
    transitions += _apply_applications(conn, day)

    conn.execute(
        text("UPDATE enrollments SET grade_status = 'FINALIZED', grade_code = pending_grade_code"
             " WHERE grade_status = 'ONGOING' AND pending_grade_code IS NOT NULL AND course_id IN"
             " (SELECT c.course_id FROM courses AS c JOIN academic_terms AS t ON t.term_id = c.term_id"
             "  WHERE t.grade_release_date <= :day)"),
        {"day": day},
    )
    return transitions


def _apply_applications(conn: Connection, day: str) -> list[TermTransition]:
    """Applies APPROVED, not yet applied applications whose target term starts on or before `day`."""
    pending = conn.execute(
        text("SELECT app.application_id, app.student_id, app.application_type, app.leave_kind, s.academic_status"
             " FROM academic_applications AS app"
             " JOIN academic_terms AS t ON t.term_id = app.target_term_id"
             " JOIN students AS s ON s.student_id = app.student_id"
             " WHERE app.status = 'APPROVED' AND app.applied_to_status_at IS NULL AND t.start_date <= :day"
             " ORDER BY t.start_date, app.application_id"),
        {"day": day},
    ).all()

    transitions: list[TermTransition] = []
    status_now: dict[int, str] = {}
    for app in pending:
        before = status_now.get(app.student_id, app.academic_status)
        if app.application_type == "RETURN":
            after, change = "ENROLLED", "consecutive_leave_semesters = 0"
        elif app.leave_kind == "GENERAL":
            after, change = "ON_LEAVE", "leave_semesters_used = leave_semesters_used + 1, consecutive_leave_semesters = 1"
        else:  # RE_LEAVE
            after, change = "ON_LEAVE", ("leave_semesters_used = leave_semesters_used + 1,"
                                         " consecutive_leave_semesters = consecutive_leave_semesters + 1")
        conn.execute(text(f"UPDATE students SET academic_status = :after, {change} WHERE student_id = :student_id"),
                     {"after": after, "student_id": app.student_id})
        conn.execute(text("UPDATE academic_applications SET applied_to_status_at = CURRENT_TIMESTAMP"
                          " WHERE application_id = :application_id"), {"application_id": app.application_id})
        status_now[app.student_id] = after
        transitions.append({"student_id": app.student_id, "application_id": app.application_id,
                            "from": before, "to": after})
    return transitions


# ---------------------------------------------------------------- Mock approval panel (P-03, API_SPEC 7장)

APPLICATION_STATUSES = ("PENDING", "APPROVED", "REJECTED", "CANCELLED")
DECISIONS = ("APPROVED", "REJECTED")


def _utc_iso(timestamp: str | None) -> str | None:
    """SQLite CURRENT_TIMESTAMP ('YYYY-MM-DD HH:MM:SS', UTC) → API_SPEC 2.1 ISO 8601 UTC."""
    return None if timestamp is None else timestamp.replace(" ", "T") + "Z"


def list_for_admin(conn: Connection, status: str | None = None) -> list[dict]:
    """GET /api/admin/applications: every student's leave/return applications, oldest first.

    Admin-only, so it takes no `ctx` (no session student). `status=None` lists all of them.
    """
    if status is not None and status not in APPLICATION_STATUSES:
        raise ServiceError({"code": ErrorCode.INVALID_PARAMETER, "message": f"알 수 없는 신청 상태입니다: {status}",
                            "details": {"status": status, "allowed": list(APPLICATION_STATUSES)}})
    rows = conn.execute(
        text("SELECT app.*, s.name AS student_name FROM academic_applications AS app"
             " JOIN students AS s ON s.student_id = app.student_id"
             " WHERE :status IS NULL OR app.status = :status ORDER BY app.application_id"),
        {"status": status},
    ).all()
    return [{"application_id": row.application_id, "student_id": row.student_id, "student_name": row.student_name,
             "type": row.application_type, "leave_kind": row.leave_kind, "target_term_id": row.target_term_id,
             "reason": row.reason, "status": row.status, "applied_at": _utc_iso(row.applied_at),
             "decided_at": _utc_iso(row.decided_at), "applied_to_status_at": _utc_iso(row.applied_to_status_at)}
            for row in rows]


def decide(conn: Connection, application_id: int, decision: str, demo_date: date) -> dict:
    """POST /api/admin/applications/{id}/decide, in the caller's `BEGIN IMMEDIATE` transaction.

    The Mock advisor/department head approves or rejects a PENDING application (DB_SPEC 5.3 step 5).
    Right after an approval `apply_term_transitions` runs, so a target term that has already started is
    applied at once; a rejection returns no transitions.
    """
    if decision not in DECISIONS:
        raise ServiceError({"code": ErrorCode.INVALID_PARAMETER, "message": f"decision은 APPROVED 또는 REJECTED여야 합니다: {decision}",
                            "details": {"decision": decision}})
    status = conn.execute(text("SELECT status FROM academic_applications WHERE application_id = :id"),
                          {"id": application_id}).scalar_one_or_none()
    if status is None:
        raise ServiceError({"code": ErrorCode.NOT_FOUND, "message": "휴·복학 신청을 찾을 수 없습니다.",
                            "details": {"application_id": application_id}})
    if status != "PENDING":
        raise ServiceError({"code": ErrorCode.DRAFT_NOT_PENDING, "message": f"이미 처리된 신청입니다(현재 상태: {status}).",
                            "details": {"application_id": application_id, "status": status}})
    decided_at = conn.execute(
        text("UPDATE academic_applications SET status = :decision, decided_at = CURRENT_TIMESTAMP"
             " WHERE application_id = :id AND status = 'PENDING' RETURNING decided_at"),
        {"decision": decision, "id": application_id},
    ).scalar_one()
    transitions = apply_term_transitions(conn, demo_date) if decision == "APPROVED" else []
    return {"application_id": application_id, "status": decision, "decided_at": _utc_iso(decided_at),
            "transitions": transitions}
