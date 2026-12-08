"""P-01: demo login/session (API_SPEC 3장) and the menu lookup API (API_SPEC 4장) through FastAPI's TestClient.

Seed (backend/db/seed_data.py), default demo_date 2026-11-16 (2026-2 in progress, 2027-1 next):
A(1) and F(6) take 인공지능개론 01 (course 7), D(4) does not; D has a PENDING 2026-2 leave (application 6);
E(5) holds seat A03 in room 2; K(11) has four APPROVED leaves; N(14) has finalized 2026-1 grades.
"""
import base64
import json
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend import rules
from backend.agent.conversation import SessionOwner
from backend.db.seed import build_database
from backend.db.seed_data import SCENARIOS, STUDENTS
from backend.main import _session_secret, create_app
from backend.services import applications, attendance, courses, grades, scholarships, seats, students, terms
from backend.services.contracts import ServiceContext
from backend.services.demo_settings import KST, update_settings

A, D, E, F, K, N = 1, 4, 5, 6, 11, 14

LOOKUPS = ["/api/me", "/api/terms", "/api/me/dashboard", "/api/me/grades", "/api/me/courses",
           "/api/me/courses/7/attendance", "/api/scholarships", "/api/scholarships/4/eligibility",
           "/api/me/scholarship-eligibility", "/api/me/academic-eligibility?type=LEAVE&target_term_id=2027-1",
           "/api/me/applications", "/api/study-rooms", "/api/study-rooms/1/seats", "/api/me/seat"]


@pytest.fixture
def app(db_path, tmp_path, monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "fictional-session-secret")
    monkeypatch.delenv("DEMO_DATE_DEFAULT", raising=False)
    build_database(db_path)
    app = create_app(db_path=db_path, root=tmp_path)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def login(client, student_id):
    response = client.post("/api/demo/login", json={"student_id": student_id})
    assert response.status_code == 200
    return response


def ctx(app, student_id, demo_date=date(2026, 11, 16)):
    return ServiceContext(student_id=student_id, demo_date=demo_date, now_kst=datetime.now(KST))


def service(app, function, *args, **kwargs):
    with app.state.engine.connect() as conn:
        return json.loads(json.dumps(function(conn, *args, **kwargs)))


def session_key(client):
    """The unsigned payload of Starlette's session cookie (base64 JSON before the first dot)."""
    return json.loads(base64.b64decode(client.cookies["session"].split(".")[0]))["session_key"]


def error_code(response):
    return response.json()["error"]["code"]


def add_draft(app, action_id, student_id, status="PREPARED"):
    with app.state.engine.begin() as conn:
        conn.execute(text("INSERT INTO action_drafts (action_id, student_id, conversation_id, call_id, action_type,"
                          " payload_json, status, expires_at) VALUES (:a, :s, 'c_1', :a, 'RELEASE_SEAT', '{}', :st,"
                          " '2099-01-01 00:00:00')"), {"a": action_id, "s": student_id, "st": status})


def draft_status(app, action_id):
    with app.state.engine.connect() as conn:
        return conn.execute(text("SELECT status FROM action_drafts WHERE action_id = :a"), {"a": action_id}).scalar_one()


# ---------------------------------------------------------------- demo login (API_SPEC 3장)

def test_demo_students_lists_every_seed_student_with_a_scenario(client):
    response = client.get("/api/demo/students")
    assert response.status_code == 200
    listed = response.json()["students"]
    assert [item["student_id"] for item in listed] == [row[0] for row in STUDENTS]
    assert set(listed[0]) == {"student_id", "name", "department", "academic_status", "scenario"}
    assert all(item["scenario"] for item in listed)
    assert listed[2] == {"student_id": 3, "name": "가상학생C", "department": "인공지능학과",
                         "academic_status": "ON_LEAVE", "scenario": SCENARIOS[3]}


def test_scenarios_cover_exactly_the_seed_students():
    assert set(SCENARIOS) == {row[0] for row in STUDENTS}


def test_login_sets_an_http_only_lax_session_cookie(client):
    response = login(client, A)
    assert response.json() == {"student": {"student_id": A, "name": "가상학생A"}}
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/api/me").json()["student_id"] == A


@pytest.mark.parametrize("body", [{}, {"student_id": "1"}, {"student_id": 1.5}, {"student_id": True}])
def test_login_rejects_malformed_bodies(client, body):
    response = client.post("/api/demo/login", json=body)
    assert response.status_code == 400 and error_code(response) == "INVALID_PARAMETER"


def test_login_with_unknown_student_is_404_and_keeps_the_current_session(client):
    login(client, A)
    response = client.post("/api/demo/login", json={"student_id": 999})
    assert response.status_code == 404 and error_code(response) == "NOT_FOUND"
    assert client.get("/api/me").json()["student_id"] == A


@pytest.mark.parametrize("path", LOOKUPS)
def test_every_lookup_needs_login(client, path):
    response = client.get(path)
    assert response.status_code == 401 and error_code(response) == "UNAUTHENTICATED"


def test_logout_ends_the_session(client):
    login(client, A)
    response = client.post("/api/demo/logout")
    assert response.status_code == 204 and response.content == b""
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/demo/logout").status_code == 204  # logging out twice is fine


def test_logout_supersedes_only_the_students_prepared_drafts(app, client):
    add_draft(app, "d_mine", A)
    add_draft(app, "d_done", A, status="CONFIRMED")
    add_draft(app, "d_other", D)
    login(client, A)
    client.post("/api/demo/logout")
    assert draft_status(app, "d_mine") == "SUPERSEDED"
    assert draft_status(app, "d_done") == "CONFIRMED"
    assert draft_status(app, "d_other") == "PREPARED"


def test_switching_student_ends_the_previous_session(app, client):
    add_draft(app, "d_a", A)
    login(client, A)
    login(client, D)
    assert draft_status(app, "d_a") == "SUPERSEDED"
    assert client.get("/api/me").json()["student_id"] == D


class RecordingConversations:
    def __init__(self):
        self.calls = []

    async def invalidate(self, scope, owner=None, conversation_id=None):
        self.calls.append((scope, owner))


def test_logout_invalidates_the_session_conversations_when_the_chat_store_is_registered(app, client):
    app.state.conversations = RecordingConversations()
    login(client, A)
    key = session_key(client)
    client.post("/api/demo/logout")
    assert app.state.conversations.calls == [("session", SessionOwner(key, A))]


def test_each_login_gets_a_new_session_key(client):
    login(client, A)
    first = session_key(client)
    login(client, A)
    assert session_key(client) != first


def test_a_cookie_signed_with_another_secret_is_ignored(app, db_path, tmp_path, monkeypatch, client):
    login(client, A)
    monkeypatch.setenv("SESSION_SECRET", "another-secret")
    other = create_app(db_path=db_path, root=tmp_path)
    try:
        with TestClient(other, cookies=dict(client.cookies), raise_server_exceptions=False) as stranger:
            assert stranger.get("/api/me").status_code == 401
    finally:
        other.state.engine.dispose()


def test_session_secret_prefers_the_environment_then_dotenv_then_random(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("SESSION_SECRET=from-dotenv\n", encoding="utf-8")
    monkeypatch.setenv("SESSION_SECRET", "from-env")
    assert _session_secret(tmp_path) == "from-env"
    monkeypatch.delenv("SESSION_SECRET")
    assert _session_secret(tmp_path) == "from-dotenv"
    (tmp_path / ".env").write_text("SESSION_SECRET=\n", encoding="utf-8")
    first, second = _session_secret(tmp_path), _session_secret(tmp_path)
    assert first and second and first != second


# ---------------------------------------------------------------- lookups equal the service results (API_SPEC 1.1)

@pytest.mark.parametrize("student_id", [A, D, E, F, K, N])
def test_lookups_return_the_service_results(app, client, student_id):
    login(client, student_id)
    c = ctx(app, student_id)
    expected = {
        "/api/me": service(app, students.get_profile, c),
        "/api/terms": service(app, terms.list_terms, c),
        "/api/me/grades": service(app, grades.get_grades, c),
        "/api/me/grades?term_id=2026-1": service(app, grades.get_grades, c, "2026-1"),
        "/api/me/courses": {"courses": service(app, courses.get_my_courses, c)},
        "/api/me/courses?term_id=2026-2": {"courses": service(app, courses.get_my_courses, c, "2026-2")},
        "/api/scholarships": {"scholarships": service(app, scholarships.list, c)},
        "/api/scholarships?target_term_id=2027-1": {"scholarships": service(app, scholarships.list, c, "2027-1")},
        "/api/scholarships/4/eligibility": service(app, rules.check_scholarship, c, 4),
        "/api/me/scholarship-eligibility": service(app, rules.check_all_scholarships, c),
        "/api/me/academic-eligibility?type=LEAVE&target_term_id=2027-1":
            service(app, rules.check_academic, c, "LEAVE", "2027-1"),
        "/api/me/academic-eligibility?type=RETURN&target_term_id=2027-1":
            service(app, rules.check_academic, c, "RETURN", "2027-1"),
        "/api/me/applications": service(app, applications.list_mine, c),
        "/api/study-rooms": {"rooms": service(app, seats.list_rooms, c)},
        "/api/me/seat": {"active_seat": service(app, seats.get_active, c)},
    }
    for path, body in expected.items():
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.json() == body, path


def test_attendance_returns_the_service_result_and_hides_other_students_courses(app, client):
    login(client, F)
    response = client.get("/api/me/courses/7/attendance")
    assert response.status_code == 200
    assert response.json() == service(app, attendance.get_attendance, ctx(app, F), 7)
    login(client, D)
    response = client.get("/api/me/courses/7/attendance")
    assert response.status_code == 404 and error_code(response) == "NOT_FOUND"


def test_seat_query_names_map_to_the_service_filters(app, client):
    login(client, E)
    response = client.get("/api/study-rooms/2/seats?window=true&outlet=1&available_only=true")
    assert response.status_code == 200
    body = response.json()
    expected = service(app, seats.list_seats, ctx(app, E), 2, want_window=True, want_outlet=True, available_only=True)
    del body["operation"]["open_now"], expected["operation"]["open_now"]  # depends on the wall clock
    assert body == expected
    assert body["seats"] and all(seat["is_window"] and seat["has_outlet"] and seat["state"] == "AVAILABLE"
                                 for seat in body["seats"])
    mine = client.get("/api/study-rooms/2/seats").json()["seats"]
    assert [seat["seat_no"] for seat in mine if seat["state"] == "MINE"] == ["A03"]


@pytest.mark.parametrize("path, code, status", [
    ("/api/me/grades?term_id=2099-1", "INVALID_PARAMETER", 400),
    ("/api/me/courses?term_id=nope", "INVALID_PARAMETER", 400),
    ("/api/me/courses/abc/attendance", "INVALID_PARAMETER", 400),
    ("/api/me/courses/999/attendance", "NOT_FOUND", 404),
    ("/api/scholarships/999/eligibility", "NOT_FOUND", 404),
    ("/api/me/academic-eligibility?target_term_id=2027-1", "INVALID_PARAMETER", 400),
    ("/api/me/academic-eligibility?type=MILITARY&target_term_id=2027-1", "INVALID_PARAMETER", 400),
    ("/api/me/academic-eligibility?type=LEAVE", "INVALID_PARAMETER", 400),
    ("/api/me/academic-eligibility?type=LEAVE&target_term_id=2099-1", "INVALID_PARAMETER", 400),
    ("/api/study-rooms/999/seats", "NOT_FOUND", 404),
    ("/api/study-rooms/1/seats?window=maybe", "INVALID_PARAMETER", 400),
])
def test_lookup_errors_use_the_shared_codes(client, path, code, status):
    login(client, A)
    response = client.get(path)
    assert response.status_code == status and error_code(response) == code, response.json()


def test_student_id_in_the_query_is_ignored(client):
    login(client, A)
    assert client.get("/api/me?student_id=4").json()["student_id"] == A


def test_lookups_use_the_current_demo_date(app, client):
    login(client, A)
    assert client.get("/api/me").json()["demo_date"] == "2026-11-16"
    update_settings(demo_date=date(2027, 1, 27), root=app.state.root)
    assert client.get("/api/me").json()["demo_date"] == "2027-01-27"
    assert client.get("/api/terms").json()["current_term_id"] == "2026-2"


# ---------------------------------------------------------------- dashboard (API_SPEC 4.2)

def test_dashboard_combines_profile_term_courses_seat_and_pending_count(app, client):
    login(client, E)
    body = client.get("/api/me/dashboard").json()
    assert set(body) == {"student", "current_term", "courses", "last_term_gpa", "active_seat", "pending_applications"}
    assert body["student"] == {"name": "가상학생E", "department": "소프트웨어학과", "academic_status": "ENROLLED"}
    assert body["current_term"] == {"term_id": "2026-2", "label": "2026학년도 2학기"}
    expected_courses = service(app, courses.get_my_courses, ctx(app, E), "2026-2")
    assert [c["course_id"] for c in body["courses"]] == [c["course_id"] for c in expected_courses]
    assert all(set(c) == {"course_id", "course_name", "professor_name"} and c["professor_name"]
               for c in body["courses"])
    assert body["active_seat"] == service(app, seats.get_active, ctx(app, E))
    assert body["pending_applications"] == 0


def test_dashboard_counts_pending_applications_of_both_kinds(app, client):
    with app.state.engine.begin() as conn:
        conn.execute(text("INSERT INTO scholarship_applications (student_id, scholarship_id) VALUES (:s, 4)"), {"s": D})
    login(client, D)
    assert client.get("/api/me/dashboard").json()["pending_applications"] == 2


def test_dashboard_last_term_gpa_is_the_latest_finalized_term(app, client):
    login(client, N)
    graded = [t for t in service(app, grades.get_grades, ctx(app, N))["terms"] if t["gpa"] is not None]
    assert [t["term_id"] for t in graded] == ["2026-1"]
    assert client.get("/api/me/dashboard").json()["last_term_gpa"] == {
        "term_id": graded[-1]["term_id"], "gpa": graded[-1]["gpa"], "earned_credits": graded[-1]["earned_credits"]}


def test_dashboard_without_finalized_grades_has_no_last_term_gpa(client):
    login(client, 8)  # H: 2026-2 freshman, only ONGOING records
    assert client.get("/api/me/dashboard").json()["last_term_gpa"] is None


def test_dashboard_between_terms_has_no_current_term_or_courses(app, client):
    update_settings(demo_date=date(2027, 3, 1), root=app.state.root)  # 2026-2 ended 02-28, 2027-1 starts 03-02
    login(client, A)
    body = client.get("/api/me/dashboard").json()
    assert body["current_term"] is None and body["courses"] == []


# ---------------------------------------------------------------- applications.list_mine (API_SPEC 4.6)

def test_list_mine_shows_pending_academic_application_as_cancellable(app):
    mine = service(app, applications.list_mine, ctx(app, D))
    assert mine == {"scholarship_applications": [], "active_seat": None, "academic_applications": [
        {"application_id": 6, "type": "LEAVE", "target_term_id": "2026-2", "leave_kind": "GENERAL",
         "requested_semesters": 1, "status": "PENDING", "applied_to_status_at": None, "cancellable": True}]}


def test_list_mine_orders_newest_first_and_only_pending_is_cancellable(app):
    mine = service(app, applications.list_mine, ctx(app, K))["academic_applications"]
    assert [item["application_id"] for item in mine] == [5, 4, 3, 2]
    assert all(item["status"] == "APPROVED" and not item["cancellable"] for item in mine)
    assert mine[0]["applied_to_status_at"] == "2026-09-01T00:00:00Z"


def test_list_mine_lists_scholarship_applications_with_names_and_utc_times(app):
    with app.state.engine.begin() as conn:
        conn.execute(text("INSERT INTO scholarship_applications (student_id, scholarship_id, status, applied_at)"
                          " VALUES (:s, 4, 'PENDING', '2027-01-27 01:00:00'), (:s, 11, 'CANCELLED', '2027-01-26 01:00:00')"),
                     {"s": A})
    items = service(app, applications.list_mine, ctx(app, A))["scholarship_applications"]
    assert [(i["scholarship_name"], i["status"], i["applied_at"], i["cancellable"]) for i in items] == [
        ("면학A장학금", "PENDING", "2027-01-27T01:00:00Z", True),
        ("가족사랑(형제)장학금", "CANCELLED", "2027-01-26T01:00:00Z", False)]
    assert set(items[0]) == {"application_id", "scholarship_name", "status", "applied_at", "cancellable"}


def test_list_mine_includes_the_active_seat_and_never_other_students(app):
    assert service(app, applications.list_mine, ctx(app, E))["active_seat"]["seat_no"] == "A03"
    assert service(app, applications.list_mine, ctx(app, A)) == {
        "scholarship_applications": [], "academic_applications": [], "active_seat": None}


def test_list_mine_for_a_missing_student_is_not_found(app):
    from backend.services.contracts import ServiceError
    with pytest.raises(ServiceError) as raised:
        service(app, applications.list_mine, ctx(app, 999))
    assert raised.value.error["code"] == "NOT_FOUND"
