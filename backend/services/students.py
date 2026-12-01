"""Student profile and the student's semester number in a target term (B-05)."""
from __future__ import annotations

from sqlalchemy import Connection, Row, text

from backend.services.contracts import ErrorCode, ServiceContext, ServiceError, StudentProfile, TermId
from backend.services.terms import current_term_id


def _get_student(conn: Connection, ctx: ServiceContext) -> Row:
    row = conn.execute(
        text("SELECT student_id, student_no, name, department, admission_term_id, academic_status,"
             " registered_semesters, leave_semesters_used FROM students WHERE student_id = :student_id"),
        {"student_id": ctx.student_id},
    ).one_or_none()
    if row is None:
        raise ServiceError({"code": ErrorCode.NOT_FOUND, "message": "학생 정보를 찾을 수 없습니다."})
    return row


def get_profile(conn: Connection, ctx: ServiceContext) -> StudentProfile:
    """Session student's profile (API_SPEC 4.1)."""
    student = _get_student(conn, ctx)
    return {
        "student_id": student.student_id,
        "student_no": student.student_no,
        "name": student.name,
        "department": student.department,
        "admission_term_id": student.admission_term_id,
        "academic_status": student.academic_status,
        "leave_semesters_used": student.leave_semesters_used,
        "demo_date": ctx.demo_date.isoformat(),
    }


def target_semester_no(conn: Connection, ctx: ServiceContext, target_term_id: TermId) -> int:
    """Which registered semester the current or next term is for the student (DB_SPEC 3.2).

    Enrolled in the current term → `registered_semesters`; otherwise (next term, or returning from
    leave) → `registered_semesters + 1`. Matches `derived_values` in rules/scholarship.json.
    """
    student = _get_student(conn, ctx)
    if student.academic_status == "ENROLLED" and target_term_id == current_term_id(conn, ctx.demo_date):
        return student.registered_semesters
    return student.registered_semesters + 1
