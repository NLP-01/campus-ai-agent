"""A-02b: the 16 tools wired to the real service functions (API_SPEC 4.0 대응표, SPEC 6.1).

- Read tools (11): `build_read_handlers()` returns the `ToolRegistry` handlers. Each call opens its own
  connection, builds `ServiceContext` from the login student only (never from tool arguments) and the stored
  demo settings, and returns the service result as the tool payload.
- Write tools (5): `WRITE_TOOLS` maps each tool to its pre-check (`rules.check_*`, as `ErrorBody | None`) and
  its execution function. The approval gate (G-01·G-02) owns the transaction: it runs the pre-check before
  showing a card and calls `execute` inside its `BEGIN IMMEDIATE` (the execution function re-checks).

Errors become `ToolResult({"error": ErrorBody}, code)`: the same `code` as the REST error (API_SPEC 8장).
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import Connection, Engine

from backend import rules
from backend.rules.academic import first_failure
from backend.rules.scholarship import apply_failure
from backend.services import (applications, attendance, courses, grades, scholarships, seats, students)
from backend.services.contracts import ErrorBody, ErrorCode, ServiceContext, ServiceError
from backend.services.demo_settings import create_service_context

from .conversation import SessionOwner, ToolResult, check_owner
from .tool_registry import ReadHandler, ToolRegistry

Arguments = Mapping[str, Any]


# ====================================================================== course alias resolution

class CourseResolver(Protocol):
    """`get_my_attendance(course_query)` → one of the student's courses (backlog 3.2 Resolver 계약).

    Returns `{"status": "RESOLVED", "course_id": int}`, `{"status": "AMBIGUOUS_ENTITY", "candidates": [CourseRef]}`
    or `{"status": "NOT_FOUND"}`. Only the session student's courses are candidates.
    """

    def __call__(self, conn: Connection, ctx: ServiceContext, query: str) -> dict: ...


def _normalize(value: str) -> str:
    return re.sub(r"[\s·\-_()]+", "", value).lower()


def match_course(conn: Connection, ctx: ServiceContext, query: str) -> dict:
    """Name/code matching until the N-04 Entity Resolver replaces it (inject it as `resolver`).

    Exact name or code first, then a name containing the query (or contained in it). Several courses →
    AMBIGUOUS_ENTITY with the candidates, so the model asks the student to choose (SPEC 6.2).
    """
    wanted = _normalize(query)
    mine = courses.get_my_courses(conn, ctx)
    if not wanted:
        return {"status": "NOT_FOUND"}
    exact = [c for c in mine if wanted in (_normalize(c["course_name"]), _normalize(c["course_code"]))]
    found = exact or [c for c in mine if wanted in _normalize(c["course_name"]) or _normalize(c["course_name"]) in wanted]
    if not found:
        return {"status": "NOT_FOUND"}
    if len({c["course_id"] for c in found}) == 1:
        return {"status": "RESOLVED", "course_id": found[0]["course_id"]}
    return {"status": "AMBIGUOUS_ENTITY", "candidates": found}


# ====================================================================== read tools

class PolicySearch(Protocol):
    """N-03 `HybridRetriever.search_policy`; raises an error whose `code` is NO_RELEVANT_POLICY."""

    def search_policy(self, query: str, category: str | None = None) -> list[dict]: ...


def _error(body: ErrorBody) -> ToolResult:
    error = {key: value for key, value in body.items() if value is not None}
    return ToolResult({"error": error}, str(body["code"]))


def _attendance(resolver: CourseResolver) -> Callable[[Connection, ServiceContext, Arguments], dict]:
    def read(conn: Connection, ctx: ServiceContext, args: Arguments) -> dict:
        course_id = args.get("course_id")
        if course_id is None:
            found = resolver(conn, ctx, args["course_query"])
            if found["status"] == "AMBIGUOUS_ENTITY":
                raise ServiceError({"code": ErrorCode.AMBIGUOUS_ENTITY,
                                    "message": "같은 이름으로 찾은 강의가 여러 개입니다. 어느 강의인지 선택해 주세요.",
                                    "details": {"query": args["course_query"], "candidates": found["candidates"]}})
            if found["status"] != "RESOLVED":
                raise ServiceError({"code": ErrorCode.NOT_FOUND,
                                    "message": "수강한 강의 중에서 해당 강의를 찾을 수 없습니다.",
                                    "details": {"query": args["course_query"]}})
            course_id = found["course_id"]
        return attendance.get_attendance(conn, ctx, course_id)
    return read


def _search(search: PolicySearch | Callable[[], PolicySearch] | None):
    state: dict[str, PolicySearch] = {}

    def read(_conn: Connection, _ctx: ServiceContext, args: Arguments) -> dict:
        if "retriever" not in state:
            if search is None:
                raise ServiceError({"code": ErrorCode.NO_RELEVANT_POLICY,
                                    "message": "학칙 검색을 사용할 수 없습니다. 담당 부서에 문의해 주세요."})
            state["retriever"] = search if hasattr(search, "search_policy") else search()
        try:
            return {"results": state["retriever"].search_policy(args["query"])}
        except Exception as exc:
            if getattr(exc, "code", None) != ErrorCode.NO_RELEVANT_POLICY:
                raise
            raise ServiceError({"code": ErrorCode.NO_RELEVANT_POLICY,
                                "message": "관련 학칙 조항을 찾지 못했습니다. 담당 부서에 문의해 주세요."}) from None
    return read


def _readers(resolver: CourseResolver, search) -> dict[str, Callable[[Connection, ServiceContext, Arguments], Any]]:
    return {
        "get_my_grades": lambda c, x, a: grades.get_grades(c, x, a.get("term_id")),
        "list_scholarships": lambda c, x, a: {"scholarships": scholarships.list(c, x)},
        "check_scholarship_eligibility": lambda c, x, a: (
            rules.check_scholarship(c, x, a["scholarship_id"]) if "scholarship_id" in a
            else rules.check_all_scholarships(c, x)),
        "get_my_academic_status": lambda c, x, a: students.get_profile(c, x),
        "check_academic_application_eligibility": lambda c, x, a: rules.check_academic(
            c, x, a["type"], a["target_term_id"]),
        "list_study_rooms": lambda c, x, a: {"rooms": seats.list_rooms(c, x)},
        "get_available_seats": lambda c, x, a: seats.list_seats(
            c, x, a["room_id"], a.get("want_window", False), a.get("want_outlet", False), available_only=True),
        "get_my_courses": lambda c, x, a: {"courses": courses.get_my_courses(c, x, a.get("term_id"))},
        "get_my_attendance": _attendance(resolver),
        "search_policy": _search(search),
        "get_my_applications": lambda c, x, a: applications.list_mine(c, x),
    }


def build_read_handlers(engine: Engine, *, root: Path | None = None, environ: Mapping[str, str] | None = None,
                        resolver: CourseResolver = match_course,
                        search: PolicySearch | Callable[[], PolicySearch] | None = None) -> dict[str, ReadHandler]:
    """Handlers for `ToolRegistry`. `search` is a retriever or a zero-argument factory (built on first use,
    since loading the embedding model is slow); None answers NO_RELEVANT_POLICY."""

    def handler(read) -> ReadHandler:
        def run(student_id: int, arguments: dict) -> ToolResult:
            ctx = create_service_context(student_id, root=root, environ=environ)
            try:
                with engine.connect() as conn:  # read only: never committed
                    return ToolResult(read(conn, ctx, arguments))
            except ServiceError as exc:
                return _error(exc.error)

        async def call(owner: SessionOwner, arguments: dict) -> ToolResult:
            check_owner(owner)
            return await asyncio.to_thread(run, owner.student_id, dict(arguments))
        return call

    return {name: handler(read) for name, read in _readers(resolver, search).items()}


def build_tool_registry(engine: Engine, **options) -> ToolRegistry:
    return ToolRegistry(build_read_handlers(engine, **options))


# ====================================================================== write tools

def _checked(judge: Callable[[], ErrorBody | None]) -> ErrorBody | None:
    try:
        return judge()
    except ServiceError as exc:  # unknown scholarship, bad term id, ...
        return exc.error


@dataclass(frozen=True)
class WriteTool:
    """`precheck` → ErrorBody | None (None = show the approval card). `execute` runs inside the gate's
    transaction and returns `WriteResult`, raising `ServiceError` when the re-check fails."""
    precheck: Callable[[Connection, ServiceContext, Arguments], ErrorBody | None]
    execute: Callable[[Connection, ServiceContext, Arguments], dict]


WRITE_TOOLS: dict[str, WriteTool] = {
    "apply_scholarship": WriteTool(
        lambda c, x, a: _checked(lambda: apply_failure(rules.check_scholarship(c, x, a["scholarship_id"]))),
        lambda c, x, a: scholarships.apply(c, x, a["scholarship_id"])),
    "apply_academic_application": WriteTool(
        lambda c, x, a: _checked(lambda: first_failure(rules.check_academic(c, x, a["type"], a["target_term_id"]))),
        lambda c, x, a: applications.apply_academic(c, x, a["type"], a["target_term_id"], a.get("reason"))),
    "assign_seat": WriteTool(
        lambda c, x, a: _checked(lambda: rules.check_seat_assign(c, x, a["seat_id"])),
        lambda c, x, a: seats.assign(c, x, a["seat_id"])),
    "release_seat": WriteTool(
        lambda c, x, a: _checked(lambda: rules.check_seat_release(c, x)),
        lambda c, x, a: seats.release(c, x)),
    "cancel_application": WriteTool(
        lambda c, x, a: _checked(lambda: rules.check_cancel(c, x, a["kind"], a["application_id"])),
        lambda c, x, a: applications.cancel(c, x, a["kind"], a["application_id"])),
}
