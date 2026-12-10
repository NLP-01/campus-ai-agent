"""Session and durable approval behavior through the public demo endpoints."""
import json
from contextlib import closing
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from agent_fakes import FakeModel, call, message, result
from backend.db.seed import build_database
from backend.main import create_app
from backend.services.demo_settings import update_settings


@pytest.fixture
def runtime(tmp_path, db_path):
    build_database(db_path)
    update_settings(root=tmp_path, demo_date=date(2026, 11, 16), seat_operation_check=False)
    model = FakeModel()
    app = create_app(db_path=db_path, root=tmp_path, model=model)
    with TestClient(app) as client:
        assert client.post("/api/demo/login", json={"student_id": 7}).is_success
        yield app, model, client


def prepare(runtime):
    app, model, client = runtime
    model.replies.append(result(call(name="assign_seat", arguments='{"seat_id":8}')))
    turn = client.post("/api/chat", json={"message": "193번 좌석 신청"}).json()
    assert turn["awaiting_approval"]
    return turn["conversation_id"], next(m["card"]["action_id"] for m in turn["messages"] if "card" in m)


@pytest.mark.parametrize("button,status", [("confirm", "CONFIRMED"), ("decline", "CANCELLED")])
def test_decide_and_repeat(runtime, button, status):
    app, model, client = runtime
    cid, aid = prepare(runtime)
    model.replies.append(result(message()))
    url = f"/api/actions/{aid}/{button}"
    reply = client.post(url)
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["action"]["status"] == status
    assert body["invalidate"] == (["dashboard", "seats", "applications"] if button == "confirm" else [])
    output = next(i for i in model.requests[-1].input_items if i.get("type") == "function_call_output")
    assert output["call_id"] == "call_1"
    assert json.loads(output["output"])["status"] == ("SUCCESS" if button == "confirm" else "CANCELLED")
    assert client.post(url).json() == body
    assert len(model.requests) == 2
    with app.state.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM seat_assignments WHERE student_id=7")).scalar() == (button == "confirm")
    card = client.get("/api/chat/" + cid).json()["messages"][1]["card"]
    assert card["status"] == status
    assert client.get("/api/actions/" + aid).json()["status"] == status
    opposite = "decline" if button == "confirm" else "confirm"
    assert client.post(f"/api/actions/{aid}/{opposite}").status_code == 409


def test_expiry_and_restart(runtime):
    app, model, client = runtime
    cid, aid = prepare(runtime)
    with app.state.engine.begin() as conn:
        conn.execute(text("UPDATE action_drafts SET expires_at='2000-01-01'"))
    assert client.post(f"/api/actions/{aid}/confirm").status_code == 410
    assert not client.get("/api/chat/" + cid).json()["awaiting_approval"]
    _, next_id = prepare(runtime)
    restarted = create_app(db_path=app.state.db_path, root=app.state.root, model=FakeModel())
    with TestClient(restarted) as other:
        other.post("/api/demo/login", json={"student_id": 7})
        assert other.get("/api/actions/" + next_id).json()["status"] == "EXPIRED"


def test_supersede_and_ownership(runtime):
    app, model, client = runtime
    cid, aid = prepare(runtime)
    with closing(TestClient(app)) as other:
        assert other.get("/api/actions/" + aid).status_code == 401
        other.post("/api/demo/login", json={"student_id": 1})
        assert other.post(f"/api/actions/{aid}/confirm").status_code == 404
        assert other.get("/api/chat/" + cid).status_code == 404
    model.replies.append(result(message()))
    assert client.post("/api/chat", json={"conversation_id": cid, "message": "다른 질문"}).is_success
    assert client.get("/api/actions/" + aid).json()["status"] == "SUPERSEDED"
    assert client.post(f"/api/actions/{aid}/confirm").status_code == 409
    assert client.delete("/api/chat/" + cid).status_code == 204
    assert client.get("/api/chat/" + cid).status_code == 404


def test_service_failure_rolls_back_and_closes_call(runtime):
    app, model, client = runtime
    cid, aid = prepare(runtime)
    with app.state.engine.begin() as conn:
        conn.execute(text("INSERT INTO seat_assignments(student_id,seat_id) VALUES(1,8)"))
    model.replies.append(result(message()))
    response = client.post(f"/api/actions/{aid}/confirm").json()
    assert response["action"]["status"] == "FAILED" and response["action"]["error_code"] == "SEAT_TAKEN"
    assert response["invalidate"] == []
    assert client.get("/api/actions/" + aid).json()["error_code"] == "SEAT_TAKEN"
    with app.state.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM seat_assignments WHERE student_id=7")).scalar() == 0


def test_serves_portal_routes_and_assets(tmp_path, db_path):
    dist = tmp_path / "frontend" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("campus portal")
    (dist / "main.js").write_text("app()")
    with TestClient(create_app(root=tmp_path, db_path=db_path, model=FakeModel())) as client:
        assert client.get("/").text == "campus portal"
        assert client.get("/portal/grades").text == "campus portal"
        assert client.get("/main.js").text == "app()"
        assert client.get("/missing.js").status_code == 404
        assert client.get("/api/missing").status_code == 404


@pytest.mark.parametrize(("student", "tool", "args", "result_type"), [
    (12, "apply_scholarship", {"scholarship_id": 4}, "scholarship_application"),
    (1, "apply_academic_application", {"type": "LEAVE", "target_term_id": "2027-1"}, "academic_application"),
    (3, "apply_academic_application", {"type": "RETURN", "target_term_id": "2027-1"}, "academic_application"),
    (4, "cancel_application", {"kind": "ACADEMIC", "application_id": 6}, "application_cancel"),
    (12, "cancel_application", {"kind": "SCHOLARSHIP"}, "application_cancel"),
    (5, "release_seat", {}, "seat_release"),
])
def test_other_write_services_through_confirm(runtime, student, tool, args, result_type):
    from backend.services import applications, scholarships
    from backend.services.demo_settings import create_service_context

    app, model, client = runtime
    root = app.state.root
    day = date(2027, 1, 27)
    update_settings(root=root, demo_date=day)
    with app.state.engine.begin() as conn:
        applications.apply_term_transitions(conn, day)
        if args.get("kind") == "SCHOLARSHIP":
            ctx = create_service_context(student, root=root)
            args = {**args, "application_id": scholarships.apply(conn, ctx, 4)["id"]}
    client.post("/api/demo/login", json={"student_id": student})
    model.replies.extend([result(call(name=tool, arguments=json.dumps(args))), result(message())])
    turn = client.post("/api/chat", json={"message": "처리해 줘"}).json()
    card = next(msg["card"] for msg in turn["messages"] if "card" in msg)
    reply = client.post("/api/actions/" + card["action_id"] + "/confirm").json()
    assert reply["action"]["status"] == "CONFIRMED"
    assert reply["action"]["result"]["type"] == result_type
    output = next(i for i in model.requests[-1].input_items if i.get("type") == "function_call_output")
    assert json.loads(output["output"])["record"]



def test_other_conversation_cannot_open_second_pending_card(runtime):
    app, model, client = runtime
    cid, first = prepare(runtime)
    model.replies.extend([result(call(name="assign_seat", arguments='{"seat_id":9}')), result(message())])
    second = client.post("/api/chat", json={"message": "다른 좌석 신청"}).json()
    assert not second["awaiting_approval"]
    rejected = next(i for i in model.requests[-1].input_items if i.get("type") == "function_call_output")
    assert json.loads(rejected["output"])["error"]["code"] == "ONE_APPROVAL_AT_A_TIME"
    assert client.delete("/api/chat/" + cid).is_success
    assert client.get("/api/actions/" + first).json()["status"] == "SUPERSEDED"


def test_parallel_confirm_during_followup_does_not_repeat_write(runtime):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    import asyncio

    app, model, client = runtime
    _, aid = prepare(runtime)
    entered, release = threading.Event(), threading.Event()
    real_complete = model.complete

    async def delayed(request):
        entered.set()
        await asyncio.to_thread(release.wait, 5)
        return await real_complete(request)

    model.complete = delayed
    model.replies.append(result(message()))
    url = f"/api/actions/{aid}/confirm"
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, url)
        try:
            assert entered.wait(5)
            replay = client.post(url)
        finally:
            release.set()
        assert first.result().json()["action"] == replay.json()["action"]
    assert len(model.requests) == 2
    with app.state.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM seat_assignments WHERE student_id=7")).scalar() == 1
