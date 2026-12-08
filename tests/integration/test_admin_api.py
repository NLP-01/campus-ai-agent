"""P-03: Mock approval and admin API (API_SPEC 7장) on the seeded database, through FastAPI's TestClient.

Seed (backend/db/seed_data.py): D(4) has a PENDING 2026-2 general leave (application 6); C(3) is on leave
for 2026-2; I(9) has a REJECTED application (7); 9 library operating-day exceptions, 6 of them in 2026-12.
Terms: 2026-2 started 2026-09-01 (grades released 2027-01-04); 2027-1 starts 2027-03-02.
"""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.api import admin
from backend.db.seed import build_database
from backend.main import create_app
from backend.rules.seat import operation_mode
from backend.services.demo_settings import load_settings

TOKEN = "fictional-admin-token"
C, D = 3, 4


@pytest.fixture
def app(db_path, tmp_path, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    monkeypatch.delenv("DEMO_DATE_DEFAULT", raising=False)
    build_database(db_path)
    app = create_app(db_path=db_path, root=tmp_path)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app, headers={"X-Admin-Token": TOKEN}, raise_server_exceptions=False) as client:
        yield client


def query(app, sql, **params):
    with app.state.engine.connect() as conn:
        return conn.execute(text(sql), params).all()


def student_status(app, student_id):
    return query(app, "SELECT academic_status FROM students WHERE student_id = :s", s=student_id)[0][0]


def add_pending_return(app, student_id, term_id="2027-1"):
    with app.state.engine.begin() as conn:
        return conn.execute(text("INSERT INTO academic_applications (student_id, target_term_id, application_type,"
                                 " status) VALUES (:s, :t, 'RETURN', 'PENDING')"),
                            {"s": student_id, "t": term_id}).lastrowid


def error_code(response):
    return response.json()["error"]["code"]


# ---------------------------------------------------------------- admin token

@pytest.mark.parametrize("headers", [{}, {"X-Admin-Token": "wrong"}, {"X-Admin-Token": ""}])
def test_requests_without_the_right_token_are_forbidden(app, headers):
    with TestClient(app, raise_server_exceptions=False) as plain:
        for method, path in [("GET", "/api/admin/applications"), ("POST", "/api/admin/reset"),
                             ("GET", "/api/admin/demo-date")]:
            response = plain.request(method, path, headers=headers)
            assert response.status_code == 403 and error_code(response) == "FORBIDDEN"
    assert query(app, "SELECT status FROM academic_applications WHERE application_id = 6")[0][0] == "PENDING"


def test_unset_admin_token_refuses_every_request(app, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "")
    with TestClient(app, raise_server_exceptions=False) as plain:
        response = plain.get("/api/admin/demo-date", headers={"X-Admin-Token": ""})
    assert response.status_code == 403


def test_token_is_read_from_dotenv(app, tmp_path, monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN")
    (tmp_path / ".env").write_text("ADMIN_TOKEN=from-dotenv\n", encoding="utf-8")
    with TestClient(app, raise_server_exceptions=False) as plain:
        assert plain.get("/api/admin/demo-date", headers={"X-Admin-Token": "from-dotenv"}).status_code == 200
        assert plain.get("/api/admin/demo-date", headers={"X-Admin-Token": TOKEN}).status_code == 403


# ---------------------------------------------------------------- application list

def test_pending_list_matches_api_spec_shape(client):
    body = client.get("/api/admin/applications", params={"status": "PENDING"}).json()
    assert body == {"applications": [{
        "application_id": 6, "student_id": D, "student_name": body["applications"][0]["student_name"],
        "type": "LEAVE", "leave_kind": "GENERAL", "target_term_id": "2026-2", "reason": "개인 사정",
        "status": "PENDING", "applied_at": "2026-11-10T03:00:00Z", "decided_at": None,
        "applied_to_status_at": None}]}
    assert body["applications"][0]["student_name"]


def test_list_without_status_returns_every_application_in_order(client):
    apps = client.get("/api/admin/applications").json()["applications"]
    assert [a["application_id"] for a in apps] == [1, 2, 3, 4, 5, 6, 7]
    assert apps[0]["decided_at"] == "2026-07-28T02:00:00Z" and apps[0]["applied_to_status_at"] == "2026-09-01T00:00:00Z"
    assert client.get("/api/admin/applications", params={"status": ""}).json()["applications"] == apps


def test_unknown_status_is_invalid_parameter(client):
    response = client.get("/api/admin/applications", params={"status": "DONE"})
    assert response.status_code == 400 and error_code(response) == "INVALID_PARAMETER"


# ---------------------------------------------------------------- decide

def test_approving_a_started_term_applies_the_leave_at_once(app, client):
    """DB_SPEC 시나리오 8: Mock 승인 → 즉시 ON_LEAVE."""
    body = client.post("/api/admin/applications/6/decide", json={"decision": "APPROVED"}).json()
    assert body["application_id"] == 6 and body["status"] == "APPROVED"
    assert body["decided_at"].endswith("Z") and "T" in body["decided_at"]
    assert body["transitions"] == [{"student_id": D, "application_id": 6, "from": "ENROLLED", "to": "ON_LEAVE"}]
    assert student_status(app, D) == "ON_LEAVE"
    row = query(app, "SELECT status, decided_at, applied_to_status_at FROM academic_applications"
                     " WHERE application_id = 6")[0]
    assert row.status == "APPROVED" and row.decided_at and row.applied_to_status_at


def test_approving_a_future_term_keeps_the_status_until_it_starts(app, client):
    application_id = add_pending_return(app, C)
    body = client.post(f"/api/admin/applications/{application_id}/decide", json={"decision": "APPROVED"}).json()
    assert body["status"] == "APPROVED" and body["transitions"] == []
    assert student_status(app, C) == "ON_LEAVE"


def test_rejection_changes_nothing_but_the_application(app, client):
    body = client.post("/api/admin/applications/6/decide", json={"decision": "REJECTED"}).json()
    assert body["status"] == "REJECTED" and body["transitions"] == []
    assert student_status(app, D) == "ENROLLED"
    assert query(app, "SELECT applied_to_status_at FROM academic_applications WHERE application_id = 6")[0][0] is None


@pytest.mark.parametrize("application_id", [6, 7, 1])
def test_only_pending_applications_can_be_decided(client, application_id):
    if application_id == 6:
        client.post("/api/admin/applications/6/decide", json={"decision": "REJECTED"})
    response = client.post(f"/api/admin/applications/{application_id}/decide", json={"decision": "APPROVED"})
    assert response.status_code == 409 and error_code(response) == "DRAFT_NOT_PENDING"
    assert response.json()["error"]["details"]["application_id"] == application_id


def test_cancelled_application_cannot_be_approved(app, client):
    with app.state.engine.begin() as conn:
        conn.execute(text("UPDATE academic_applications SET status = 'CANCELLED' WHERE application_id = 6"))
    response = client.post("/api/admin/applications/6/decide", json={"decision": "APPROVED"})
    assert response.status_code == 409
    assert student_status(app, D) == "ENROLLED"


def test_missing_application_is_not_found(client):
    response = client.post("/api/admin/applications/999/decide", json={"decision": "APPROVED"})
    assert response.status_code == 404 and error_code(response) == "NOT_FOUND"


@pytest.mark.parametrize("body", [{"decision": "MAYBE"}, {"decision": "approved"}, {}, {"decision": 1}])
def test_bad_decision_is_invalid_parameter(app, client, body):
    response = client.post("/api/admin/applications/6/decide", json=body)
    assert response.status_code == 400 and error_code(response) == "INVALID_PARAMETER"
    assert query(app, "SELECT status FROM academic_applications WHERE application_id = 6")[0][0] == "PENDING"


def test_decision_uses_the_stored_demo_date(app, client):
    client.post("/api/admin/demo-date", json={"demo_date": "2026-08-20"})  # before 2026-2 starts
    body = client.post("/api/admin/applications/6/decide", json={"decision": "APPROVED"}).json()
    assert body["transitions"] == [] and student_status(app, D) == "ENROLLED"


# ---------------------------------------------------------------- demo_date

def test_demo_date_defaults_and_changes(client, tmp_path):
    assert client.get("/api/admin/demo-date").json() == {"demo_date": "2026-11-16"}
    assert client.post("/api/admin/demo-date", json={"demo_date": "2026-12-01"}).json() == {
        "demo_date": "2026-12-01", "transitions": []}
    assert client.get("/api/admin/demo-date").json() == {"demo_date": "2026-12-01"}
    assert load_settings(root=tmp_path).demo_date == date(2026, 12, 1)


def test_moving_into_a_new_term_applies_approved_returns_and_finalizes_grades(app, client):
    application_id = add_pending_return(app, C)
    client.post(f"/api/admin/applications/{application_id}/decide", json={"decision": "APPROVED"})
    assert query(app, "SELECT COUNT(*) FROM enrollments WHERE grade_status = 'ONGOING'"
                      " AND pending_grade_code IS NOT NULL")[0][0] > 0

    body = client.post("/api/admin/demo-date", json={"demo_date": "2027-03-02"}).json()
    assert body == {"demo_date": "2027-03-02", "transitions": [
        {"student_id": C, "application_id": application_id, "from": "ON_LEAVE", "to": "ENROLLED"}]}
    assert student_status(app, C) == "ENROLLED"
    assert query(app, "SELECT COUNT(*) FROM enrollments WHERE grade_status = 'ONGOING'"
                      " AND pending_grade_code IS NOT NULL")[0][0] == 0
    # idempotent: the same date again changes nothing more
    assert client.post("/api/admin/demo-date", json={"demo_date": "2027-03-02"}).json()["transitions"] == []


@pytest.mark.parametrize("value", ["2027-3-2", "20270302", "2027-02-30", "", 20270302, None])
def test_bad_demo_date_is_invalid_parameter(client, tmp_path, value):
    response = client.post("/api/admin/demo-date", json={"demo_date": value})
    assert response.status_code == 400 and error_code(response) == "INVALID_PARAMETER"
    assert not (tmp_path / "var" / "demo_settings.json").exists()


def test_failed_settings_write_rolls_back_the_transitions(app, client, tmp_path, monkeypatch):
    application_id = add_pending_return(app, C)
    client.post(f"/api/admin/applications/{application_id}/decide", json={"decision": "APPROVED"})

    def broken(**_kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(admin, "update_settings", broken)
    assert client.post("/api/admin/demo-date", json={"demo_date": "2027-03-02"}).status_code == 500
    assert student_status(app, C) == "ON_LEAVE"
    assert load_settings(root=tmp_path).demo_date == date(2026, 11, 16)


# ---------------------------------------------------------------- seat operation check

def test_seat_hours_check_toggle(client, tmp_path):
    assert client.get("/api/admin/seat-hours-check").json() == {"enabled": True}
    assert client.post("/api/admin/seat-hours-check", json={"enabled": False}).json() == {"enabled": False}
    assert client.get("/api/admin/seat-hours-check").json() == {"enabled": False}
    assert load_settings(root=tmp_path).seat_operation_check is False
    assert load_settings(root=tmp_path).demo_date == date(2026, 11, 16)  # the other setting is kept


@pytest.mark.parametrize("value", ["false", 0, None])
def test_seat_hours_check_needs_a_boolean(client, value):
    response = client.post("/api/admin/seat-hours-check", json={"enabled": value})
    assert response.status_code == 400 and error_code(response) == "INVALID_PARAMETER"


# ---------------------------------------------------------------- library operating days

def test_library_days_list_by_range(client):
    days = client.get("/api/admin/library-days", params={"from": "2026-12-01", "to": "2026-12-31"}).json()["days"]
    assert [d["date"] for d in days] == [f"2026-12-{n}" for n in (14, 15, 16, 17, 18, 25)]
    assert days[0] == {"date": "2026-12-14", "mode": "OPEN_24H", "note": "2학기 기말고사 24시간 개방"}
    assert len(client.get("/api/admin/library-days").json()["days"]) == 9
    assert len(client.get("/api/admin/library-days?from=&to=").json()["days"]) == 9
    assert [d["date"] for d in client.get("/api/admin/library-days", params={"from": "2027-01-01"}).json()["days"]] == [
        "2027-01-01", "2027-02-08", "2027-02-09"]


@pytest.mark.parametrize("params", [{"from": "2026-12-31", "to": "2026-12-01"}, {"from": "2026/12/01"},
                                    {"to": "2026-13-01"}])
def test_library_days_bad_range_is_invalid_parameter(client, params):
    response = client.get("/api/admin/library-days", params=params)
    assert response.status_code == 400 and error_code(response) == "INVALID_PARAMETER"


def test_put_registers_and_replaces_a_day_and_delete_restores_the_default(app, client):
    saturday = date(2026, 11, 21)
    body = client.put("/api/admin/library-days/2026-11-21", json={"mode": "OPEN", "note": "주말 임시 개방"})
    assert body.status_code == 200 and body.json() == {"date": "2026-11-21", "mode": "OPEN", "note": "주말 임시 개방"}
    with app.state.engine.connect() as conn:
        assert operation_mode(conn, saturday) == "OPEN"

    assert client.put("/api/admin/library-days/2026-11-21", json={"mode": "OPEN_24H"}).json() == {
        "date": "2026-11-21", "mode": "OPEN_24H", "note": None}

    assert client.delete("/api/admin/library-days/2026-11-21").status_code == 204
    with app.state.engine.connect() as conn:
        assert operation_mode(conn, saturday) == "CLOSED"
    assert client.delete("/api/admin/library-days/2026-11-21").status_code == 204  # nothing left: still 204


@pytest.mark.parametrize("path, body", [("2026-11-21", {"mode": "HALF"}), ("2026-11-21", {}),
                                        ("2026-11-31", {"mode": "OPEN"}), ("tomorrow", {"mode": "OPEN"})])
def test_put_rejects_bad_mode_or_date(app, client, path, body):
    response = client.put(f"/api/admin/library-days/{path}", json=body)
    assert response.status_code == 400 and error_code(response) == "INVALID_PARAMETER"
    assert len(query(app, "SELECT * FROM library_operation_days")) == 9


def test_delete_rejects_a_bad_date(client):
    response = client.delete("/api/admin/library-days/2026-02-30")
    assert response.status_code == 400 and error_code(response) == "INVALID_PARAMETER"


# ---------------------------------------------------------------- reset

class RecordingConversations:
    def __init__(self):
        self.scopes = []

    async def invalidate(self, scope, owner=None, conversation_id=None):
        self.scopes.append(scope)


def test_reset_restores_seed_settings_memory_and_logs(app, client, db_path, tmp_path, dump):
    fresh = tmp_path / "fresh.db"
    build_database(fresh)
    client.post("/api/admin/applications/6/decide", json={"decision": "APPROVED"})
    client.post("/api/admin/demo-date", json={"demo_date": "2027-03-02"})
    client.post("/api/admin/seat-hours-check", json={"enabled": False})
    client.put("/api/admin/library-days/2026-11-21", json={"mode": "OPEN"})
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "agent-20261116.jsonl").write_text("{}\n", encoding="utf-8")
    (logs / "keep.txt").write_text("not an agent log\n", encoding="utf-8")
    app.state.conversations = RecordingConversations()

    response = client.post("/api/admin/reset")
    assert response.status_code == 200
    assert response.json() == {"demo_date": "2026-11-16", "seat_operation_check": True}
    assert dump(db_path) == dump(fresh)
    assert not (tmp_path / "var" / "demo_settings.json").exists()
    assert app.state.conversations.scopes == ["runtime"]
    assert sorted(p.name for p in logs.iterdir()) == ["keep.txt"]

    # the server keeps working on the rebuilt file
    assert client.get("/api/admin/applications", params={"status": "PENDING"}).json()["applications"][0][
        "application_id"] == 6
    assert client.get("/api/admin/demo-date").json() == {"demo_date": "2026-11-16"}


def test_reset_without_chat_memory_or_logs(client):
    assert client.post("/api/admin/reset").json() == {"demo_date": "2026-11-16", "seat_operation_check": True}
