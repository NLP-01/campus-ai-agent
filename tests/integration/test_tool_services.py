"""A-02b: the 16 tools on the real services and the demo runtime context, on the seeded DB.

Seed: A(1) takes 자연어처리(10); B(2) takes 인공지능개론(8) and 인공지능프로그래밍(9); M(13) retakes
데이터베이스 (2026-1 course 2, 2026-2 course 17); L(12) is the only 면학A(4) candidate. demo_date 2026-11-16.
"""
import asyncio
import json
from datetime import date, datetime

import pytest
from sqlalchemy import text

from agent_fakes import call, message, result
from backend import rules
from backend.agent.conversation import RuntimeContext, SessionOwner, ToolResult
from backend.agent.orchestrator import AgentEngine
from backend.agent.runtime_context import DemoRuntimeContext
from backend.agent.system_prompt import SYSTEM_PROMPT
from backend.agent.tool_registry import ToolRegistry
from backend.agent.tool_services import WRITE_TOOLS, build_read_handlers, build_tool_registry, match_course
from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.nlp.hybrid import NoRelevantPolicyError
from backend.services import applications, attendance, courses, grades, scholarships, seats, students
from backend.services.contracts import ServiceContext
from backend.services.demo_settings import KST, update_settings

A, B, L, M = 1, 2, 12, 13
DEMO = date(2026, 11, 16)
ENV = {}  # no DEMO_DATE_DEFAULT from the developer's environment


def owner(student_id):
    return SessionOwner(f"session-{student_id}", student_id)


def context(student_id, day=DEMO):
    return ServiceContext(student_id, day, datetime(day.year, day.month, day.day, 12, tzinfo=KST))


@pytest.fixture
def engine(db_path):
    build_database(db_path)
    engine = make_engine(db_path)
    yield engine
    engine.dispose()


@pytest.fixture
def handlers(engine, tmp_path):
    return build_read_handlers(engine, root=tmp_path, environ=ENV)


def read(handlers, name, student_id, arguments=None):
    return asyncio.run(handlers[name](owner(student_id), arguments or {}))


def direct(engine, fn, student_id=A):
    with engine.connect() as conn:
        return json.loads(json.dumps(fn(conn, context(student_id))))


# ------------------------------------------------------------------ read tools = service results

@pytest.mark.parametrize("name,arguments,expected", [
    ("get_my_grades", {}, lambda c, x: grades.get_grades(c, x)),
    ("get_my_grades", {"term_id": "2026-1"}, lambda c, x: grades.get_grades(c, x, "2026-1")),
    ("list_scholarships", {}, lambda c, x: {"scholarships": scholarships.list(c, x)}),
    ("check_scholarship_eligibility", {}, lambda c, x: rules.check_all_scholarships(c, x)),
    ("check_scholarship_eligibility", {"scholarship_id": 4}, lambda c, x: rules.check_scholarship(c, x, 4)),
    ("get_my_academic_status", {}, lambda c, x: students.get_profile(c, x)),
    ("check_academic_application_eligibility", {"type": "LEAVE", "target_term_id": "2027-1"},
     lambda c, x: rules.check_academic(c, x, "LEAVE", "2027-1")),
    ("list_study_rooms", {}, lambda c, x: {"rooms": seats.list_rooms(c, x)}),
    ("get_available_seats", {"room_id": 1, "want_window": True},
     lambda c, x: seats.list_seats(c, x, 1, True, False, available_only=True)),
    ("get_my_courses", {"term_id": "2026-2"}, lambda c, x: {"courses": courses.get_my_courses(c, x, "2026-2")}),
    ("get_my_attendance", {"course_id": 10}, lambda c, x: attendance.get_attendance(c, x, 10)),
    ("get_my_applications", {}, lambda c, x: applications.list_mine(c, x)),
])
def test_read_tool_returns_the_service_result(engine, handlers, name, arguments, expected):
    outcome = read(handlers, name, A, arguments)
    assert outcome.code is None
    assert outcome.payload == direct(engine, expected)


def test_every_read_tool_has_a_handler(engine, tmp_path):
    registry = build_tool_registry(engine, root=tmp_path, environ=ENV)
    assert isinstance(registry, ToolRegistry)
    assert set(build_read_handlers(engine).keys()) | set(WRITE_TOOLS) == {
        schema["name"] for schema in asyncio.run(registry.snapshot(owner(A))).schemas}


def test_available_seats_lists_only_free_seats_but_counts_the_whole_room(engine, handlers):
    payload = read(handlers, "get_available_seats", A, {"room_id": 1}).payload
    assert payload["seats"] and {seat["state"] for seat in payload["seats"]} == {"AVAILABLE"}
    assert payload["counts"]["total"] > len(payload["seats"])


def test_settings_change_applies_to_the_next_call(engine, handlers, tmp_path):
    before = read(handlers, "get_my_academic_status", A).payload["demo_date"]
    update_settings(demo_date=date(2027, 1, 5), root=tmp_path, environ=ENV)
    assert (before, read(handlers, "get_my_academic_status", A).payload["demo_date"]) == ("2026-11-16", "2027-01-05")


# ------------------------------------------------------------------ errors keep the shared code

def test_service_error_becomes_an_error_payload_with_the_same_code(handlers):
    outcome = read(handlers, "get_available_seats", A, {"room_id": 999})
    assert outcome.code == "NOT_FOUND"
    assert outcome.payload["error"]["code"] == "NOT_FOUND" and outcome.payload["error"]["message"]


def test_another_students_course_is_not_found(handlers):
    outcome = read(handlers, "get_my_attendance", A, {"course_id": 9})  # B's course
    assert outcome.code == "NOT_FOUND" and outcome.payload["error"]["details"] == {"course_id": 9}


def test_tool_arguments_never_choose_the_student(handlers):
    assert read(handlers, "get_my_academic_status", B).payload["student_id"] == B
    assert read(handlers, "get_my_academic_status", A).payload["student_id"] == A


# ------------------------------------------------------------------ course_query resolution

@pytest.mark.parametrize("student_id,query,course_id", [
    (A, "자연어처리", 10), (A, "자연어 처리", 10), (A, "ai301", 10), (A, "머신", 15), (B, "인공지능 개론", 8)])
def test_course_query_resolves_to_one_of_the_students_courses(engine, handlers, student_id, query, course_id):
    outcome = read(handlers, "get_my_attendance", student_id, {"course_query": query})
    assert outcome.code is None and outcome.payload["course"]["course_id"] == course_id


@pytest.mark.parametrize("student_id,query,candidates", [(B, "인공지능", {8, 9}), (M, "데이터베이스", {2, 17})])
def test_several_matching_courses_are_ambiguous(handlers, student_id, query, candidates):
    outcome = read(handlers, "get_my_attendance", student_id, {"course_query": query})
    assert outcome.code == "AMBIGUOUS_ENTITY"
    found = outcome.payload["error"]["details"]["candidates"]
    assert {c["course_id"] for c in found} == candidates and all("term_id" in c for c in found)


@pytest.mark.parametrize("query", ["자료구조", "없는과목"])  # 자료구조 is another student's course
def test_unmatched_course_query_is_not_found(handlers, query):
    outcome = read(handlers, "get_my_attendance", A, {"course_query": query})
    assert outcome.code == "NOT_FOUND" and outcome.payload["error"]["details"] == {"query": query}


def test_injected_resolver_replaces_the_name_matching(engine, tmp_path):
    seen = []

    def resolver(conn, ctx, query):
        seen.append((ctx.student_id, query))
        return {"status": "RESOLVED", "course_id": 13}

    handlers = build_read_handlers(engine, root=tmp_path, environ=ENV, resolver=resolver)
    outcome = read(handlers, "get_my_attendance", A, {"course_query": "알고"})
    assert seen == [(A, "알고")] and outcome.payload["course"]["course_id"] == 13


def test_match_course_skips_blank_queries(engine):
    with engine.connect() as conn:
        assert match_course(conn, context(A), " · ") == {"status": "NOT_FOUND"}


# ------------------------------------------------------------------ search_policy

class Retriever:
    def __init__(self, results=None):
        self.results, self.queries = results, []

    def search_policy(self, query, category=None):
        self.queries.append(query)
        if self.results is None:
            raise NoRelevantPolicyError(query)
        return self.results


def test_search_policy_wraps_the_retriever_results(engine, tmp_path):
    hits = [{"policy_id": "SKU-FAQ-006", "section": "휴학", "text": "가상", "version": "2026"}]
    retriever = Retriever(hits)
    handlers = build_read_handlers(engine, root=tmp_path, environ=ENV, search=retriever)
    assert read(handlers, "search_policy", A, {"query": "휴학"}).payload == {"results": hits}
    assert retriever.queries == ["휴학"]


def test_search_factory_is_built_once_on_first_use(engine, tmp_path):
    built = []

    def factory():
        built.append(1)
        return Retriever([])

    handlers = build_read_handlers(engine, root=tmp_path, environ=ENV, search=factory)
    assert built == []
    read(handlers, "search_policy", A, {"query": "휴학"})
    read(handlers, "search_policy", A, {"query": "복학"})
    assert built == [1]


@pytest.mark.parametrize("search", [None, Retriever(None)])
def test_no_evidence_is_no_relevant_policy(engine, tmp_path, search):
    handlers = build_read_handlers(engine, root=tmp_path, environ=ENV, search=search)
    outcome = read(handlers, "search_policy", A, {"query": "기숙사 식단"})
    assert outcome.code == "NO_RELEVANT_POLICY" and outcome.payload["error"]["code"] == "NO_RELEVANT_POLICY"


def test_other_retriever_errors_are_not_hidden(engine, tmp_path):
    class Broken:
        def search_policy(self, query, category=None):
            raise RuntimeError("index missing")

    handlers = build_read_handlers(engine, root=tmp_path, environ=ENV, search=Broken())
    with pytest.raises(RuntimeError):
        read(handlers, "search_policy", A, {"query": "휴학"})


# ------------------------------------------------------------------ write tools: pre-check and execution

def write_cases():
    return [
        ("assign_seat", A, {"seat_id": 8}, DEMO, None),
        ("assign_seat", A, {"seat_id": 9999}, DEMO, "NOT_FOUND"),
        ("release_seat", A, {}, DEMO, "NO_ACTIVE_SEAT"),
        ("apply_scholarship", L, {"scholarship_id": 4}, date(2027, 1, 27), None),
        ("apply_scholarship", A, {"scholarship_id": 999}, DEMO, "NOT_FOUND"),
        ("apply_scholarship", A, {"scholarship_id": 1}, DEMO, "APPLY_NOT_SUPPORTED"),
        ("apply_academic_application", A, {"type": "LEAVE", "target_term_id": "2026-3"}, DEMO, "INVALID_PARAMETER"),
        ("cancel_application", 4, {"kind": "ACADEMIC", "application_id": 6}, DEMO, None),
        ("cancel_application", A, {"kind": "ACADEMIC", "application_id": 6}, DEMO, "NOT_FOUND"),
    ]


@pytest.mark.parametrize("name,student_id,arguments,day,code", write_cases())
def test_precheck_returns_the_error_body_or_none(engine, name, student_id, arguments, day, code):
    with engine.connect() as conn:
        if day != DEMO:
            applications.apply_term_transitions(conn, day)
        failure = WRITE_TOOLS[name].precheck(conn, context(student_id, day), arguments)
    assert (failure if failure is None else failure["code"]) == code


@pytest.mark.parametrize("name,student_id,arguments,day,status", [
    ("assign_seat", A, {"seat_id": 8}, DEMO, "ASSIGNED"),
    ("apply_scholarship", L, {"scholarship_id": 4}, date(2027, 1, 27), "PENDING"),
    ("cancel_application", 4, {"kind": "ACADEMIC", "application_id": 6}, DEMO, "CANCELLED"),
])
def test_execute_runs_the_service_inside_the_callers_transaction(engine, name, student_id, arguments, day, status):
    with engine.begin() as conn:  # the approval gate's BEGIN IMMEDIATE
        if day != DEMO:
            applications.apply_term_transitions(conn, day)
        outcome = WRITE_TOOLS[name].execute(conn, context(student_id, day), arguments)
    assert outcome["status"] == status


def test_seat_release_after_assignment(engine):
    with engine.begin() as conn:
        WRITE_TOOLS["assign_seat"].execute(conn, context(A), {"seat_id": 8})
        assert WRITE_TOOLS["release_seat"].precheck(conn, context(A), {}) is None
        assert WRITE_TOOLS["release_seat"].execute(conn, context(A), {})["status"] == "RELEASED"


def test_academic_application_passes_the_reason(engine):
    with engine.begin() as conn:
        args = {"type": "LEAVE", "target_term_id": "2026-2", "reason": "가상 사유"}
        assert WRITE_TOOLS["apply_academic_application"].precheck(conn, context(A), args) is None
        application_id = WRITE_TOOLS["apply_academic_application"].execute(conn, context(A), args)["id"]
        reason = conn.execute(text("SELECT reason FROM academic_applications WHERE application_id = :id"),
                              {"id": application_id}).scalar_one()
    assert reason == "가상 사유"


# ------------------------------------------------------------------ runtime context

def test_runtime_context_follows_the_stored_demo_date(engine, tmp_path):
    provider = DemoRuntimeContext(engine, root=tmp_path, environ=ENV)
    first = asyncio.run(provider.current(owner(A)))
    assert (first.demo_date, first.current_term_id, first.next_term_id) == ("2026-11-16", "2026-2", "2027-1")
    assert first.instructions().startswith(SYSTEM_PROMPT)
    update_settings(demo_date=date(2027, 4, 1), root=tmp_path, environ=ENV)
    later = asyncio.run(provider.current(owner(A)))
    assert (later.demo_date, later.current_term_id, later.next_term_id) == ("2027-04-01", "2027-1", None)


def test_runtime_context_between_terms_has_no_current_term(engine, tmp_path):
    """DEMO_DATE_DEFAULT 2027-03-01: 2026-2 ended 02-28 and 2027-1 starts 03-02 (RuntimeContext allows None)."""
    provider = DemoRuntimeContext(engine, root=tmp_path, environ={"DEMO_DATE_DEFAULT": "2027-03-01"})
    context_ = asyncio.run(provider.current(owner(A)))
    assert (context_.demo_date, context_.current_term_id, context_.next_term_id) == ("2027-03-01", None, "2027-1")
    assert '"current_term_id": null' in context_.instructions()


# ------------------------------------------------------------------ engine end to end (fake model)

def test_engine_reads_real_services_and_returns_their_results(engine, tmp_path, agent_parts):
    _, model, _, gate, _ = agent_parts
    student = owner(A)
    agent = AgentEngine(model, build_tool_registry(engine, root=tmp_path, environ=ENV),
                        DemoRuntimeContext(engine, root=tmp_path, environ=ENV), gate)
    model.replies.extend([
        result(call("c1", "get_my_attendance", '{"course_query":"자연어처리"}'),
               call("c2", "get_my_academic_status", "{}")),
        result(message("출결과 학적을 확인했습니다.")),
    ])
    completed = asyncio.run(agent.submit(student, "자연어처리 출결이랑 학적 알려줘"))
    assert completed.kind == "completed"
    assert '"demo_date": "2026-11-16"' in model.requests[0].instructions
    outputs = {item["call_id"]: json.loads(item["output"]) for item in model.requests[1].input_items
               if item.get("type") == "function_call_output"}
    assert outputs["c1"]["course"]["course_id"] == 10
    assert outputs["c2"]["student_id"] == A and outputs["c2"]["academic_status"] == "ENROLLED"


def test_engine_stops_for_a_choice_when_the_course_is_ambiguous(engine, tmp_path, agent_parts):
    _, model, _, gate, _ = agent_parts
    agent = AgentEngine(model, build_tool_registry(engine, root=tmp_path, environ=ENV),
                        DemoRuntimeContext(engine, root=tmp_path, environ=ENV), gate)
    model.replies.extend([
        result(call("c1", "get_my_attendance", '{"course_query":"인공지능"}')),
        result(message("인공지능개론과 인공지능프로그래밍 중 어느 강의인가요?")),
    ])
    outcome = asyncio.run(agent.submit(owner(B), "인공지능 출결 알려줘"))
    output = next(json.loads(item["output"]) for item in model.requests[1].input_items
                  if item.get("type") == "function_call_output")
    assert output["error"]["code"] == "AMBIGUOUS_ENTITY"
    assert {c["course_id"] for c in output["error"]["details"]["candidates"]} == {8, 9}
    assert outcome.kind in {"completed", "needs_input"}
