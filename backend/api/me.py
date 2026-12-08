"""Menu lookup API for the logged-in student (P-01, API_SPEC 4장): `/api/me/...` and `/api/terms`.

Every route calls the same service function as the matching GPT tool (API_SPEC 1.1) and returns its result
as is. Lists are wrapped in an object (API_SPEC 2.1).
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import text

from backend import rules
from backend.api.demo import service_context
from backend.services import applications, attendance, courses, grades, seats, students, terms
from backend.services.contracts import ServiceContext

router = APIRouter(prefix="/api", tags=["me"])


def _connect(request: Request):
    return request.app.state.engine.connect()


@router.get("/me")
def get_me(request: Request, ctx: ServiceContext = Depends(service_context)):
    with _connect(request) as conn:
        return students.get_profile(conn, ctx)


@router.get("/terms")
def list_terms(request: Request, ctx: ServiceContext = Depends(service_context)):
    with _connect(request) as conn:
        return terms.list_terms(conn, ctx)


@router.get("/me/dashboard")
def get_dashboard(request: Request, ctx: ServiceContext = Depends(service_context)):
    """Portal home widgets in one response (API_SPEC 4.2). Not part of the service contract (4.0 계층 경계).

    - `current_term`: the term containing `demo_date`, or null between terms; `courses` are its courses.
    - `last_term_gpa`: the latest term with a finalized GPA, or null when there is none yet.
    - `pending_applications`: PENDING scholarship and leave/return applications.
    """
    with _connect(request) as conn:
        profile = students.get_profile(conn, ctx)
        term_list = terms.list_terms(conn, ctx)
        current = next((term for term in term_list["terms"] if term["term_id"] == term_list["current_term_id"]), None)
        current_courses = []
        if current is not None:
            professors = dict(conn.execute(text("SELECT course_id, professor_name FROM courses WHERE term_id = :term_id"),
                                           {"term_id": current["term_id"]}).all())
            current_courses = [{"course_id": course["course_id"], "course_name": course["course_name"],
                                "professor_name": professors[course["course_id"]]}
                               for course in courses.get_my_courses(conn, ctx, current["term_id"])]
        graded = [term for term in grades.get_grades(conn, ctx)["terms"] if term["gpa"] is not None]
        mine = applications.list_mine(conn, ctx)
    pending = sum(item["status"] == "PENDING"
                  for item in (*mine["scholarship_applications"], *mine["academic_applications"]))
    return {
        "student": {"name": profile["name"], "department": profile["department"],
                    "academic_status": profile["academic_status"]},
        "current_term": current,
        "courses": current_courses,
        "last_term_gpa": {"term_id": graded[-1]["term_id"], "gpa": graded[-1]["gpa"],
                          "earned_credits": graded[-1]["earned_credits"]} if graded else None,
        "active_seat": mine["active_seat"],
        "pending_applications": pending,
    }


@router.get("/me/grades")
def get_grades(request: Request, term_id: str | None = None, ctx: ServiceContext = Depends(service_context)):
    with _connect(request) as conn:
        return grades.get_grades(conn, ctx, term_id or None)


@router.get("/me/courses")
def get_courses(request: Request, term_id: str | None = None, ctx: ServiceContext = Depends(service_context)):
    with _connect(request) as conn:
        return {"courses": courses.get_my_courses(conn, ctx, term_id or None)}


@router.get("/me/courses/{course_id}/attendance")
def get_attendance(request: Request, course_id: int, ctx: ServiceContext = Depends(service_context)):
    with _connect(request) as conn:
        return attendance.get_attendance(conn, ctx, course_id)


@router.get("/me/scholarship-eligibility")
def check_all_scholarships(request: Request, ctx: ServiceContext = Depends(service_context)):
    with _connect(request) as conn:
        return rules.check_all_scholarships(conn, ctx)


@router.get("/me/academic-eligibility")
def check_academic(request: Request, application_type: Literal["LEAVE", "RETURN"] = Query(alias="type"),
                   target_term_id: str = Query(), ctx: ServiceContext = Depends(service_context)):
    with _connect(request) as conn:
        return rules.check_academic(conn, ctx, application_type, target_term_id)


@router.get("/me/applications")
def list_applications(request: Request, ctx: ServiceContext = Depends(service_context)):
    with _connect(request) as conn:
        return applications.list_mine(conn, ctx)


@router.get("/me/seat")
def get_active_seat(request: Request, ctx: ServiceContext = Depends(service_context)):
    with _connect(request) as conn:
        return {"active_seat": seats.get_active(conn, ctx)}
