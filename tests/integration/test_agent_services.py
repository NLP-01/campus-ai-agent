"""Exercise the real tool registry and approval preparation against a seeded database."""
import asyncio
import json
from datetime import date

import pytest
from sqlalchemy import text

from agent_fakes import FakeModel, call, message, result
from backend.agent.conversation import BoundaryError, SessionOwner
from backend.agent.orchestrator import create_service_agent
from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.services import applications, scholarships
from backend.services.demo_settings import create_service_context, update_settings


@pytest.fixture
def db(db_path):
    build_database(db_path)
    engine = make_engine(db_path)
    yield engine
    engine.dispose()


@pytest.mark.parametrize(("student", "tool", "args", "action", "warning"), [
    (7, "assign_seat", {"seat_id": 8}, "ASSIGN_SEAT", None),
    (5, "release_seat", {}, "RELEASE_SEAT", None),
    (12, "apply_scholarship", {"scholarship_id": 4}, "APPLY_SCHOLARSHIP", None),
    (1, "apply_academic_application", {"type": "LEAVE", "target_term_id": "2027-1"}, "APPLY_LEAVE", "면담"),
    (3, "apply_academic_application", {"type": "RETURN", "target_term_id": "2027-1"}, "APPLY_RETURN", "등록금"),
    (12, "cancel_application", {"kind": "SCHOLARSHIP"}, "CANCEL_SCHOLARSHIP_APPLICATION", "다시 신청"),
    (4, "cancel_application", {"kind": "ACADEMIC", "application_id": 6}, "CANCEL_ACADEMIC_APPLICATION", None),
])
def test_write_stops_at_draft(db, db_path, tmp_path, dump, student, tool, args, action, warning):
    day = date(2027, 1, 27)
    update_settings(root=tmp_path, demo_date=day, seat_operation_check=False)
    with db.begin() as conn:
        applications.apply_term_transitions(conn, day)
        if action == "CANCEL_SCHOLARSHIP_APPLICATION":
            ctx = create_service_context(student, root=tmp_path)
            args = {**args, "application_id": scholarships.apply(conn, ctx, 4)["id"]}
    before = dump(db_path)
    owner = SessionOwner("demo", student)
    model = FakeModel(result(call(name=tool, arguments=json.dumps(args))))
    agent = create_service_agent(model, db, tmp_path)

    async def run():
        turn = await agent.submit(owner, "요청해 줘")
        assert turn.kind == "awaiting_approval"
        view = await agent.view(owner, turn.conversation_id)
        card = next(m.card for m in view.messages if m.type == "approval_card")
        assert card["status"] == "PREPARED" and card["action_type"] == action
        assert card["fields"] and card["expires_at"].endswith("Z")
        if warning:
            assert warning in card["warning"]
        with pytest.raises(BoundaryError):
            await agent.approval.presentation(SessionOwner("another", 99), turn.conversation_id, card["action_id"])

    asyncio.run(run())
    after = dump(db_path)
    assert len(after.pop("action_drafts")) == 1
    before.pop("action_drafts")
    assert after == before


def test_rejection_returns_service_error_to_model(db, tmp_path):
    model = FakeModel(result(call(name="cancel_application", arguments='{"kind":"ACADEMIC","application_id":6}')),
                      result(message()))
    agent = create_service_agent(model, db, tmp_path)
    assert asyncio.run(agent.submit(SessionOwner("session", 1), "취소해 줘")).kind == "completed"
    reply = next(i for i in model.requests[-1].input_items if i.get("type") == "function_call_output")
    assert json.loads(reply["output"])["error"]["code"] == "NOT_FOUND"
    with db.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM action_drafts")).scalar_one() == 0


def test_session_reads_and_live_context(db, tmp_path):
    owner = SessionOwner("session", 1)
    agent = create_service_agent(FakeModel(), db, tmp_path)

    async def read(name, **args):
        catalog = await agent.tools.snapshot(owner)
        validated = await agent.tools.validate(catalog.find("campus", name), args, owner)
        return (await agent.tools.execute_read(validated, owner)).payload

    async def run():
        assert (await read("get_my_academic_status"))["student_id"] == 1
        enrolled = (await read("get_my_courses"))["courses"]
        course = enrolled[0]
        assert "records" in await read("get_my_attendance", course_id=course["course_id"])
        assert len((await read("list_scholarships"))["scholarships"]) == 16
        assert len((await read("check_scholarship_eligibility"))["results"]) == 15  # one rule hides its summary
        assert (await read("check_scholarship_eligibility", scholarship_id=4))["scholarship_id"] == 4
        assert "checks" in await read("check_academic_application_eligibility", type="RETURN", target_term_id="2027-1")
        assert "terms" in await read("get_my_grades")
        assert "rooms" in await read("list_study_rooms")
        assert all(s["state"] == "AVAILABLE" for s in (await read("get_available_seats", room_id=1))["seats"])
        assert "academic_applications" in await read("get_my_applications")
        assert (await agent.context.current(owner)).current_term_id == "2026-2"
        update_settings(root=tmp_path, demo_date=date(2027, 3, 3))
        assert (await agent.context.current(owner)).current_term_id == "2027-1"

    asyncio.run(run())


def test_search_tool_passes_evidence_and_no_match(db, tmp_path):
    from backend.nlp.hybrid import NoRelevantPolicyError

    class Retriever:
        def search_policy(self, query):
            if query == "휴학":
                return [{"policy_id": "SKU-FAQ-006", "text": "면담"}]
            raise NoRelevantPolicyError(query)

    owner = SessionOwner("session", 1)
    agent = create_service_agent(FakeModel(), db, tmp_path, retriever=Retriever())

    async def lookup(query):
        catalog = await agent.tools.snapshot(owner)
        call = await agent.tools.validate(catalog.find("campus", "search_policy"), {"query": query}, owner)
        return await agent.tools.execute_read(call, owner)

    assert asyncio.run(lookup("휴학")).payload["results"][0]["policy_id"] == "SKU-FAQ-006"
    assert asyncio.run(lookup("날씨")).code == "NO_RELEVANT_POLICY"
