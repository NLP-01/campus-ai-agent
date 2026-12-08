"""Attendance lookup (S-02): `get_attendance` for `get_my_attendance` and
GET /api/me/courses/{course_id}/attendance (API_SPEC 4.4, DB_SPEC 5.5).

`attendance_records` is the only source. Dates without a record are never counted as absences, and no
attendance rate is computed (there is no class schedule table). Alias resolution (`course_query`) belongs to
the tool layer; this function takes `course_id` only.
"""
from __future__ import annotations

from typing import get_args

from sqlalchemy import Connection, text

from backend.services.contracts import (AttendanceRecord, AttendanceResponse, AttendanceStatus, ErrorCode,
                                        ServiceContext, ServiceError)
from backend.services.courses import course_ref
from backend.services.students import _get_student

NOTE = "기록이 없는 수업일은 결석으로 처리하지 않습니다."


def get_attendance(conn: Connection, ctx: ServiceContext, course_id: int) -> AttendanceResponse:
    """Counts per status and the record list (date, session order) of a course the student takes.
    Records dated after `demo_date` are left out. A course the student does not take raises NOT_FOUND."""
    _get_student(conn, ctx)
    enrollment = conn.execute(
        text("SELECT e.enrollment_id, c.course_id, c.term_id, c.course_code, c.course_name, c.section FROM enrollments AS e"
             " JOIN courses AS c ON c.course_id = e.course_id"
             " WHERE e.student_id = :student_id AND e.course_id = :course_id"),
        {"student_id": ctx.student_id, "course_id": course_id},
    ).one_or_none()
    if enrollment is None:
        raise ServiceError({"code": ErrorCode.NOT_FOUND, "message": "수강 중인 강의에서 찾을 수 없습니다.",
                            "details": {"course_id": course_id}})
    rows = conn.execute(
        text("SELECT session_date, session_no, status FROM attendance_records"
             " WHERE enrollment_id = :enrollment_id AND session_date <= :demo_date"
             " ORDER BY session_date, session_no"),
        {"enrollment_id": enrollment.enrollment_id, "demo_date": ctx.demo_date.isoformat()},
    ).all()
    summary: dict[AttendanceStatus, int] = dict.fromkeys(get_args(AttendanceStatus), 0)
    records: list[AttendanceRecord] = []
    for row in rows:
        summary[row.status] += 1
        records.append({"session_date": row.session_date, "session_no": row.session_no, "status": row.status})
    return {"course": course_ref(enrollment), "summary": summary, "records": records, "note": NOTE}
