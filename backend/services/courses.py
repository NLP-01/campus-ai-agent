"""Course list (S-02): `get_my_courses` for the `get_my_courses(term_id?)` tool and GET /api/me/courses."""
from __future__ import annotations

from sqlalchemy import Connection, text

from backend.services.contracts import CourseRef, ErrorCode, ServiceContext, ServiceError, TermId
from backend.services.students import _get_student


def ensure_term(conn: Connection, term_id: TermId) -> None:
    """Raises `ServiceError(INVALID_PARAMETER)` for a term that is not in `academic_terms`."""
    if conn.execute(text("SELECT 1 FROM academic_terms WHERE term_id = :term_id"),
                    {"term_id": term_id}).one_or_none() is None:
        raise ServiceError({"code": ErrorCode.INVALID_PARAMETER,
                            "message": f"학기 {term_id}을(를) 찾을 수 없습니다. 학기는 'YYYY-N' 형식입니다.",
                            "details": {"term_id": term_id}})


def course_ref(row) -> CourseRef:
    return {"course_id": row.course_id, "term_id": row.term_id, "course_code": row.course_code,
            "course_name": row.course_name, "section": row.section}


def get_my_courses(conn: Connection, ctx: ServiceContext, term_id: TermId | None = None) -> list[CourseRef]:
    """Courses the session student is enrolled in: all terms (oldest first) or only `term_id`.
    An unknown `term_id` raises `ServiceError(INVALID_PARAMETER)`; a term without enrollments gives `[]`."""
    _get_student(conn, ctx)
    if term_id is not None:
        ensure_term(conn, term_id)
    rows = conn.execute(
        text("SELECT c.course_id, c.term_id, c.course_code, c.course_name, c.section FROM enrollments AS e"
             " JOIN courses AS c ON c.course_id = e.course_id"
             " JOIN academic_terms AS t ON t.term_id = c.term_id"
             " WHERE e.student_id = :student_id AND (:term_id IS NULL OR c.term_id = :term_id)"
             " ORDER BY t.start_date, c.course_name, c.section, c.course_id"),
        {"student_id": ctx.student_id, "term_id": term_id},
    ).all()
    return [course_ref(row) for row in rows]
