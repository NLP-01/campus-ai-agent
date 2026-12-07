"""Leave and return applications: apply, cancel and term transitions (S-04, API_SPEC 4.0·4.6, DB_SPEC 3.2·5.3).
`cancel(kind="SCHOLARSHIP")` cancels a scholarship application (S-03, DB_SPEC 5.2).

`list_mine` (GET /api/me/applications) belongs to P-01 and is not implemented here.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import Connection, text

from backend import rules
from backend.rules.academic import REQUESTED_SEMESTERS, first_failure
from backend.services.contracts import (AcademicApplicationType, CancelKind, ServiceContext, ServiceError, TermId,
                                        TermTransition, WriteResult)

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
