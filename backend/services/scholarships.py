"""Scholarship list and application (S-03, API_SPEC 4.0·4.5, DB_SPEC 5.2).

Judgements live in `backend.rules.scholarship`; cancellation is `applications.cancel(kind="SCHOLARSHIP")`.
"""
from __future__ import annotations

from sqlalchemy import Connection, text

from backend import rules
from backend.rules.scholarship import apply_failure, apply_supported
from backend.services.contracts import ScholarshipSummary, ServiceContext, ServiceError, TermId, WriteResult


def list(conn: Connection, ctx: ServiceContext, target_term_id: TermId | None = None) -> list[ScholarshipSummary]:
    """`list_scholarships` / GET /api/scholarships: every scholarship (or those of one target term) by id,
    with the application method, whether the agent can apply, and the application window."""
    rows = conn.execute(
        text("SELECT scholarship_id, name, target_term_id, application_method, application_start, application_end,"
             " rule_id FROM scholarships WHERE :term IS NULL OR target_term_id = :term ORDER BY scholarship_id"),
        {"term": target_term_id},
    )
    return [{"scholarship_id": row.scholarship_id, "name": row.name, "target_term_id": row.target_term_id,
             "application_method": row.application_method,
             "apply_supported": row.application_method == "PORTAL" and apply_supported(row.rule_id),
             "application_start": row.application_start, "application_end": row.application_end}
            for row in rows]


def apply(conn: Connection, ctx: ServiceContext, scholarship_id: int) -> WriteResult:
    """Execution of `apply_scholarship`, inside the caller's `BEGIN IMMEDIATE` transaction.

    Re-runs `rules.check_scholarship` (eligibility, application window, duplicate); only a PORTAL scholarship
    the agent applies for is accepted (others APPLY_NOT_SUPPORTED). Inserts a PENDING application.
    """
    eligibility = rules.check_scholarship(conn, ctx, scholarship_id)
    error = apply_failure(eligibility)
    if error is not None:
        raise ServiceError(error)
    application_id = conn.execute(
        text("INSERT INTO scholarship_applications (student_id, scholarship_id) VALUES (:student_id, :id)"),
        {"student_id": ctx.student_id, "id": scholarship_id},
    ).lastrowid
    return {"type": "scholarship_application", "id": application_id, "status": "PENDING",
            "message": f"{eligibility['name']} 신청이 접수되었습니다. 자격 충족이 수혜를 보장하지는 않으며,"
                       " 심사 결과는 장학과에서 안내합니다."}
