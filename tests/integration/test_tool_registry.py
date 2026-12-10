import asyncio
import json

import pytest

from agent_fakes import call, message, result
from backend.agent.conversation import (
    BoundaryError,
    RuntimeContext,
    ToolResult,
    ValidatedCall,
    ValidationFailure,
)
from backend.agent.orchestrator import AgentEngine
from backend.agent.system_prompt import SYSTEM_PROMPT
from backend.agent.tool_registry import ToolRegistry


def registry_with_fixtures(**handlers):
    async def unexpected_read(owner, arguments):
        pytest.fail("Unexpected service call")

    return ToolRegistry({
        "get_my_grades": unexpected_read,
        "list_scholarships": unexpected_read,
        "check_scholarship_eligibility": unexpected_read,
        "get_my_academic_status": unexpected_read,
        "check_academic_application_eligibility": unexpected_read,
        "list_study_rooms": unexpected_read,
        "get_available_seats": unexpected_read,
        "get_my_courses": unexpected_read,
        "get_my_attendance": unexpected_read,
        "search_policy": unexpected_read,
        "get_my_applications": unexpected_read,
        **handlers,
    })


def test_read_tools_have_activity_labels_and_writes_do_not(agent_parts):
    owner, *_ = agent_parts

    catalog = asyncio.run(registry_with_fixtures().snapshot(owner))
    labels = {tool.name: tool.activity_label for tool in catalog.descriptors}
    reads = {tool.name for tool in catalog.descriptors if not tool.requires_approval}
    assert len(reads) == 11
    assert all(labels[name] for name in reads)
    assert all(labels[name] is None for name in labels.keys() - reads)
    assert labels["get_available_seats"] == "빈 좌석 조회"  # API_SPEC 5.2 예시


def test_catalog_validates_model_input_and_separates_writes(agent_parts):
    owner, *_ = agent_parts

    registry = registry_with_fixtures()

    async def run():
        catalog = await registry.snapshot(owner)
        assert len(catalog.schemas) == 16
        writes = {tool.name for tool in catalog.descriptors if tool.requires_approval}
        assert writes == {
            "apply_scholarship", "apply_academic_application", "assign_seat",
            "release_seat", "cancel_application",
        }
        for schema in catalog.schemas:
            if schema["name"] in writes:
                assert "버튼 승인" in schema["description"]
            if schema["name"] == "assign_seat":
                # 1인 1좌석(SEAT-ONE-PER-STUDENT)은 근거가 DEMO_ASSUMPTION이라 규정 검색에 없다.
                assert "학생당 활성 좌석은 하나" in schema["description"]

        for name, arguments, valid in [
            ("get_my_grades", {}, True),
            ("get_my_grades", {"term_id": "2026-2"}, True),
            ("get_my_grades", {"term_id": "2026-3"}, False),
            ("get_my_grades", {"student_id": owner.student_id}, False),
            ("get_my_attendance", {}, False),
            ("get_my_attendance", {"course_query": " "}, False),
            ("get_my_attendance", {"course_id": True}, False),
            ("get_my_attendance", {"course_id": 1}, True),
            ("get_available_seats", {"room_id": 2, "want_window": True}, True),
            ("get_available_seats", {"room_id": 2, "want_window": 1}, False),
            ("cancel_application", {"kind": "ACADEMIC", "application_id": 1}, True),
        ]:
            descriptor = catalog.find("campus", name)
            outcome = await registry.validate(descriptor, arguments, owner)
            assert isinstance(outcome, ValidatedCall if valid else ValidationFailure)

        write = catalog.find("campus", "assign_seat")
        outcome = await registry.validate(write, {"seat_id": 193}, owner)
        with pytest.raises(BoundaryError):
            await registry.execute_read(outcome, owner)

    asyncio.run(run())


def test_engine_uses_catalog_prompt_and_read_fixture_before_holding_write(agent_parts):
    owner, model, _, gate, _ = agent_parts
    reads = []

    async def read_grades(student, arguments):
        reads.append((student, arguments))
        return ToolResult({"terms": [], "cumulative": {"gpa": 0.0, "earned_credits": 0}})

    class FixtureContext:
        async def current(self, student):
            assert student == owner
            return RuntimeContext(SYSTEM_PROMPT, "2026-11-19", "2026-2", "2027-1")

    async def run():
        engine = AgentEngine(model, registry_with_fixtures(get_my_grades=read_grades), FixtureContext(), gate)
        model.replies.extend([
            result(call("read", arguments='{"term_id":"2026-2"}'),
                   call("write", "assign_seat", '{"seat_id":193}')),
            result(message("좌석이 발급됐습니다.")),
        ])
        held = await engine.submit(owner, "성적 조회하고 193번 자리 신청해 줘")
        assert held.awaiting_approval
        assert reads == [(owner, {"term_id": "2026-2"})]
        # 실제 레지스트리의 읽기 툴은 채팅창 tool_activity로 표시된다(API_SPEC 5.2).
        activity = [m for m in held.messages if m.type == "tool_activity"]
        assert [(m.tool, m.label) for m in activity] == [("get_my_grades", "성적 조회")]
        assert len(model.requests[0].tools) == 16
        assert model.requests[0].instructions.startswith(SYSTEM_PROMPT)
        assert '"current_term_id": "2026-2"' in model.requests[0].instructions
        assert len(gate.prepares) == 1

        gate.decide("a_write")
        completed = await engine.resume(owner, held.conversation_id, "a_write")
        assert completed.kind == "completed"
        outputs = [item for item in model.requests[1].input_items
                   if item.get("type") == "function_call_output"]
        assert [item["call_id"] for item in outputs] == ["read", "write"]
        assert json.loads(outputs[0]["output"])["cumulative"]["earned_credits"] == 0

    asyncio.run(run())


@pytest.mark.parametrize(("name", "arguments", "payload"), [
    ("list_scholarships", {}, {"scholarships": []}),
    ("check_scholarship_eligibility", {}, {
        "basis": {"target_term_id": "2027-1", "target_semester_no": 4, "term_id": "2026-2",
                  "finalized": False, "grade_release_date": "2027-01-04"},
        "results": [], "apply_candidates": [],
    }),
    ("check_scholarship_eligibility", {"scholarship_id": 2}, {
        "scholarship_id": 2, "name": "면학A", "rule_id": "SCH-A",
        "application_method": "PORTAL", "apply_supported": True, "status": "PENDING_GRADES",
        "basis": {"target_term_id": "2027-1", "target_semester_no": 4, "term_id": "2026-2",
                  "finalized": False, "grade_release_date": "2027-01-04"},
        "checks": [], "extra_requirements": [], "notes": [],
    }),
    ("get_my_academic_status", {}, {
        "student_id": 1, "student_no": "DEMO-1", "name": "가상 학생", "department": "소프트웨어학과",
        "admission_term_id": "2025-1", "academic_status": "ENROLLED",
        "leave_semesters_used": 0, "demo_date": "2026-11-19",
    }),
    ("check_academic_application_eligibility", {"type": "LEAVE", "target_term_id": "2027-1"},
     {"type": "LEAVE", "target_term_id": "2027-1", "leave_kind": "GENERAL",
      "eligible": False, "checks": []}),
    ("list_study_rooms", {}, {
        "rooms": [{"room_id": 2, "name": "제1열람실", "location": "도서관 8층"}],
    }),
    ("get_available_seats", {"room_id": 2, "want_window": True, "want_outlet": False}, {
        "room": {"room_id": 2, "name": "제1열람실", "location": "도서관 8층"},
        "seats": [], "counts": {"total": 0, "available": 0, "in_use": 0, "disabled": 0},
        "operation": {"date": "2026-11-19", "mode": "OPEN", "hours": "06:00~23:00",
                      "open_now": True},
    }),
    ("get_my_courses", {"term_id": "2026-2"}, {
        "courses": [{"course_id": 3, "course_code": "CS101", "course_name": "인공지능개론",
                     "section": "01"}],
    }),
    ("get_my_attendance", {"course_id": 3}, {
        "course": {"course_id": 3, "course_code": "CS101", "course_name": "인공지능개론",
                   "section": "01"},
        "summary": {"PRESENT": 1, "ABSENT": 0},
        "records": [{"session_date": "2026-11-19", "session_no": 1, "status": "PRESENT"}],
        "note": "기록이 없는 수업일은 결석으로 처리하지 않습니다.",
    }),
    ("search_policy", {"query": "휴학 신청"}, {
        "results": [{"policy_id": "FIXTURE-LEAVE", "section": "제1조", "text": "가상 규정",
                     "score": 1.0}],
    }),
    ("get_my_applications", {}, {
        "scholarship_applications": [], "academic_applications": [], "active_seat": None,
    }),
])
def test_engine_returns_read_fixture_to_model(agent_parts, name, arguments, payload):
    owner, model, _, gate, context = agent_parts
    reads = []

    async def read_fixture(student, received):
        reads.append((student, received))
        return ToolResult(payload)

    async def run():
        engine = AgentEngine(model, registry_with_fixtures(**{name: read_fixture}), context, gate)
        model.replies.extend([
            result(call("read", name, json.dumps(arguments))),
            result(message()),
        ])

        completed = await engine.submit(owner, "조회해 줘")
        assert completed.kind == "completed"
        assert reads == [(owner, arguments)]
        assert gate.prepares == []
        outputs = [item for item in model.requests[1].input_items
                   if item.get("type") == "function_call_output"]
        assert len(outputs) == 1
        assert outputs[0]["call_id"] == "read"
        assert json.loads(outputs[0]["output"]) == payload

    asyncio.run(run())
