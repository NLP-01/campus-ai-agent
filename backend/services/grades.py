"""Grade lookup (S-01): `get_grades` for `get_my_grades(term_id?)` and GET /api/me/grades (API_SPEC 4.3).

Calculation rules live in rules/grade.py (grade.json). Grade finalization itself is done by
`applications.apply_term_transitions` (DB_SPEC 3.2); this module only reads.
"""
from __future__ import annotations

from itertools import groupby

from sqlalchemy import Connection, text

from backend.rules import grade
from backend.services.contracts import (CumulativeGrades, ErrorCode, GradeCourse, GradesResponse, ServiceContext,
                                        ServiceError, TermGrades, TermId)
from backend.services.students import _get_student

_RECORDS = text(
    "SELECT t.term_id, t.grade_release_date, c.course_id, c.course_name, c.credits, e.grade_status, e.grade_code,"
    " e.is_retake, e.gpa_excluded_reason FROM enrollments AS e"
    " JOIN courses AS c ON c.course_id = e.course_id"
    " JOIN academic_terms AS t ON t.term_id = c.term_id"
    " WHERE e.student_id = :student_id"
    " ORDER BY t.start_date, c.course_name, c.course_id"
)


def _course(row) -> GradeCourse:
    # RETAKEN shows "N/A" (the original grade stays in the DB); `pending_grade_code` is never read.
    code = "N/A" if row.gpa_excluded_reason == "RETAKEN" else row.grade_code
    return {
        "course_id": row.course_id,
        "course_name": row.course_name,
        "credits": row.credits,
        "grade_status": row.grade_status,
        "grade_code": code,
        "is_retake": bool(row.is_retake),
        "gpa_excluded_reason": row.gpa_excluded_reason,
    }


def _term(term_id: TermId, rows: list, registered_semesters: int) -> TermGrades:
    summary = grade.summarize(rows)
    has_ongoing = any(row.grade_status == "ONGOING" for row in rows)
    return {
        "term_id": term_id,
        "courses": [_course(row) for row in rows],
        "gpa": summary.gpa,
        "attempted_credits": summary.attempted_credits,
        "earned_credits": summary.earned_credits,
        "has_ongoing": has_ongoing,
        # Judged only once the whole term is finalized. Semester history is not stored (DB_SPEC 3.2), so the
        # 9th-semester exception uses the current `registered_semesters` as grade.json writes it.
        "academic_warning": not has_ongoing and grade.academic_warning(
            summary.gpa, summary.attempted_credits, registered_semesters),
        "grade_release_date": rows[0].grade_release_date,
    }


def get_grades(conn: Connection, ctx: ServiceContext, term_id: TermId | None = None) -> GradesResponse:
    """Terms the student has records in (all, or only `term_id`), oldest first, and the cumulative GPA over
    every finalized record. An unknown `term_id` raises `ServiceError(INVALID_PARAMETER)`; a known term
    without records gives `terms: []`."""
    student = _get_student(conn, ctx)
    if term_id is not None and conn.execute(text("SELECT 1 FROM academic_terms WHERE term_id = :term_id"),
                                            {"term_id": term_id}).one_or_none() is None:
        raise ServiceError({"code": ErrorCode.INVALID_PARAMETER,
                            "message": f"학기 {term_id}을(를) 찾을 수 없습니다. 학기는 'YYYY-N' 형식입니다.",
                            "details": {"term_id": term_id}})
    rows = conn.execute(_RECORDS, {"student_id": ctx.student_id}).all()
    terms = [_term(tid, list(group), student.registered_semesters)
             for tid, group in groupby(rows, key=lambda row: row.term_id)
             if term_id is None or tid == term_id]
    total = grade.summarize(rows)
    cumulative: CumulativeGrades = {"gpa": total.gpa, "earned_credits": total.earned_credits}
    return {"terms": terms, "cumulative": cumulative}
