"""S-05: reading-room lookup, seat judgements, assignment and release on the seeded demo database.

Seed (backend/db/seed_data.py): room 1 "8층 제1열람실" seats 186~197 = seat_id 1~12 (window 190~197,
outlet on even numbers and 193, 188 disabled); room 2 "4층 제2열람실" A01~A12 = seat_id 13~24
(window A01~A04, A12 disabled). Student E holds A03 (seat_id 15).
"""
import inspect
import threading
from datetime import date, datetime

import pytest
from sqlalchemy import text

from backend import rules
from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.services import seats
from backend.services.contracts import SERVICE_PROTOCOLS, ErrorCode, ServiceContext, ServiceError
from backend.services.demo_settings import KST

A, C, E, G = 1, 3, 5, 7
SEAT_188, SEAT_193, SEAT_A03 = 3, 8, 15
MONDAY, SATURDAY, EXAM_24H, CHRISTMAS = date(2026, 11, 16), date(2026, 11, 21), date(2026, 12, 14), date(2026, 12, 25)


def context(student_id=G, day=MONDAY, hour=12, minute=0, check=True):
    return ServiceContext(student_id, day, datetime(day.year, day.month, day.day, hour, minute, tzinfo=KST), check)


@pytest.fixture
def engine(db_path):
    build_database(db_path)
    engine = make_engine(db_path)
    yield engine
    engine.dispose()


@pytest.fixture
def conn(engine):
    with engine.connect() as connection:  # never committed: changes roll back on close
        yield connection


def code_of(call):
    with pytest.raises(ServiceError) as caught:
        call()
    return caught.value.error["code"]


@pytest.mark.parametrize("module,name,function", [
    ("seats", "list_rooms", seats.list_rooms), ("seats", "list_seats", seats.list_seats),
    ("seats", "get_active", seats.get_active), ("seats", "assign", seats.assign),
    ("seats", "release", seats.release),
    ("rules", "check_seat_assign", rules.check_seat_assign),
    ("rules", "check_seat_release", rules.check_seat_release),
])
def test_signatures_match_contracts(module, name, function):
    contract = inspect.signature(getattr(SERVICE_PROTOCOLS[module], name))
    actual = inspect.signature(function)
    assert list(actual.parameters.values()) == [p for p in contract.parameters.values() if p.name != "self"]
    assert actual.return_annotation == contract.return_annotation


# ------------------------------------------------------------------ lookup

def test_list_rooms(conn):
    assert seats.list_rooms(conn, context()) == [
        {"room_id": 1, "name": "8층 제1열람실", "location": "학술정보관 8층"},
        {"room_id": 2, "name": "4층 제2열람실", "location": "학술정보관 4층"}]


def test_list_seats_states_and_counts(conn):
    room = seats.list_seats(conn, context(E), 2)
    states = {seat["seat_no"]: seat["state"] for seat in room["seats"]}
    assert (states["A03"], states["A12"], states["A01"]) == ("MINE", "DISABLED", "AVAILABLE")
    assert room["counts"] == {"total": 12, "available": 10, "in_use": 1, "disabled": 1}
    assert room["room"] == {"room_id": 2, "name": "4층 제2열람실", "location": "학술정보관 4층"}
    # Another student sees E's seat as in use.
    assert {s["seat_no"]: s["state"] for s in seats.list_seats(conn, context(G), 2)["seats"]}["A03"] == "IN_USE"


def test_window_seats_for_scenario_7(conn):
    room = seats.list_seats(conn, context(G), 1, want_window=True, available_only=True)
    assert [seat["seat_no"] for seat in room["seats"]] == [str(n) for n in range(190, 198)]
    assert next(s for s in room["seats"] if s["seat_no"] == "193") == {
        "seat_id": SEAT_193, "seat_no": "193", "is_window": True, "has_outlet": True, "state": "AVAILABLE"}
    assert room["counts"] == {"total": 12, "available": 11, "in_use": 0, "disabled": 1}  # whole room


def test_filters_combine(conn):
    room = seats.list_seats(conn, context(G), 1, want_window=True, want_outlet=True)
    assert [seat["seat_no"] for seat in room["seats"]] == ["190", "192", "193", "194", "196"]
    all_seats = seats.list_seats(conn, context(G), 1)["seats"]
    assert len(all_seats) == 12 and any(s["state"] == "DISABLED" for s in all_seats)
    assert all(s["state"] == "AVAILABLE" for s in seats.list_seats(conn, context(G), 1, available_only=True)["seats"])


def test_unknown_room_is_not_found(conn):
    assert code_of(lambda: seats.list_seats(conn, context(), 99)) == ErrorCode.NOT_FOUND


@pytest.mark.parametrize("day,hour,minute,check,mode,hours,open_now", [
    (MONDAY, 12, 0, True, "OPEN", "06:00~23:00", True),
    (MONDAY, 5, 59, True, "OPEN", "06:00~23:00", False),
    (MONDAY, 6, 0, True, "OPEN", "06:00~23:00", True),
    (MONDAY, 22, 59, True, "OPEN", "06:00~23:00", True),
    (MONDAY, 23, 0, True, "OPEN", "06:00~23:00", False),
    (SATURDAY, 12, 0, True, "CLOSED", "휴관", False),
    (CHRISTMAS, 12, 0, True, "CLOSED", "휴관", False),   # weekday with a CLOSED row
    (EXAM_24H, 2, 0, True, "OPEN_24H", "24시간", True),
    (SATURDAY, 12, 0, False, "CLOSED", "휴관", True),    # admin check off: assignment is allowed
    (MONDAY, 23, 30, False, "OPEN", "06:00~23:00", True),
])
def test_operation_status(conn, day, hour, minute, check, mode, hours, open_now):
    operation = seats.list_seats(conn, context(G, day, hour, minute, check), 1)["operation"]
    assert operation == {"date": day.isoformat(), "mode": mode, "hours": hours, "open_now": open_now}


def test_get_active(conn):
    assert seats.get_active(conn, context(E)) == {
        "room_name": "4층 제2열람실", "seat_no": "A03", "assigned_at": "2026-11-16T00:30:00Z"}
    assert seats.get_active(conn, context(G)) is None


# ------------------------------------------------------------------ judgements

@pytest.mark.parametrize("student_id,seat_id,day,hour,check,expected", [
    (G, SEAT_193, MONDAY, 12, True, None),
    (C, SEAT_193, MONDAY, 12, True, None),                       # student on leave may use seats
    (G, SEAT_193, MONDAY, 23, True, ErrorCode.OUT_OF_PERIOD),    # after 23:00
    (G, SEAT_193, MONDAY, 5, True, ErrorCode.OUT_OF_PERIOD),
    (G, SEAT_193, SATURDAY, 12, True, ErrorCode.OUT_OF_PERIOD),  # closed day
    (G, SEAT_193, CHRISTMAS, 12, True, ErrorCode.OUT_OF_PERIOD),
    (G, SEAT_193, EXAM_24H, 2, True, None),                      # OPEN_24H at 02:00
    (G, SEAT_193, SATURDAY, 23, False, None),                    # admin check off
    (G, SEAT_188, MONDAY, 12, True, ErrorCode.SEAT_DISABLED),
    (G, SEAT_A03, MONDAY, 12, True, ErrorCode.SEAT_TAKEN),
    (E, SEAT_193, MONDAY, 12, True, ErrorCode.STUDENT_HAS_SEAT),  # scenario 5
    (E, SEAT_A03, MONDAY, 12, True, ErrorCode.STUDENT_HAS_SEAT),  # own seat: release first
    (G, 999, MONDAY, 12, True, ErrorCode.NOT_FOUND),
    (999, SEAT_193, MONDAY, 12, True, ErrorCode.NOT_FOUND),
])
def test_check_seat_assign(conn, student_id, seat_id, day, hour, check, expected):
    error = rules.check_seat_assign(conn, context(student_id, day, hour, check=check), seat_id)
    assert (error and error["code"]) == expected


def test_failures_carry_rule_and_source(conn):
    closed = rules.check_seat_assign(conn, context(G, SATURDAY), SEAT_193)
    assert closed["details"] == {"rule": "SEAT-OPEN-DAY", "source": ["SKU-LIB-018", "SKU-FAQ-021"]}
    assert "휴관일" in closed["message"]
    late = rules.check_seat_assign(conn, context(G, MONDAY, 23), SEAT_193)
    assert late["details"] == {"rule": "SEAT-OPEN-HOURS", "source": ["SKU-LIB-017", "SKU-FAQ-021"]}


def test_room_disabled_makes_seats_disabled(conn):
    conn.execute(text("UPDATE study_rooms SET enabled = 0 WHERE room_id = 1"))
    assert rules.check_seat_assign(conn, context(G), SEAT_193)["code"] == ErrorCode.SEAT_DISABLED
    assert {s["state"] for s in seats.list_seats(conn, context(G), 1)["seats"]} == {"DISABLED"}
    assert [room["room_id"] for room in seats.list_rooms(conn, context(G))] == [2]


def test_graduated_student_is_not_eligible(conn):
    conn.execute(text("UPDATE students SET academic_status = 'GRADUATED' WHERE student_id = :s"), {"s": G})
    error = rules.check_seat_assign(conn, context(G), SEAT_193)
    assert error["code"] == ErrorCode.NOT_ELIGIBLE and error["details"]["source"] == ["SKU-LIB-016"]


def test_check_seat_release(conn):
    assert rules.check_seat_release(conn, context(E)) is None
    assert rules.check_seat_release(conn, context(E, SATURDAY, 23)) is None  # closed day, late night
    assert rules.check_seat_release(conn, context(G))["code"] == ErrorCode.NO_ACTIVE_SEAT


# ------------------------------------------------------------------ execution (caller owns the transaction)

def active_rows(engine):
    with engine.connect() as c:
        return c.execute(text("SELECT student_id, seat_id FROM seat_assignments WHERE released_at IS NULL"
                              " ORDER BY student_id")).all()


def test_assign_then_release_then_reassign(engine):
    with engine.begin() as conn:
        result = seats.assign(conn, context(G), SEAT_193)
    assert result == {"type": "seat_assignment", "id": result["id"], "status": "ASSIGNED",
                      "message": "8층 제1열람실 193번 좌석이 발급되었습니다.",
                      "room_name": "8층 제1열람실", "seat_no": "193"}
    assert active_rows(engine) == [(E, SEAT_A03), (G, SEAT_193)]

    with engine.begin() as conn:
        released = seats.release(conn, context(G, SATURDAY, 23))  # release is allowed on closed days
    assert released == {"type": "seat_release", "id": result["id"], "status": "RELEASED",
                        "message": "8층 제1열람실 193번 좌석을 반납했습니다."}
    with engine.connect() as c:
        released_at = c.execute(text("SELECT released_at FROM seat_assignments WHERE assignment_id = :i"),
                                {"i": result["id"]}).scalar_one()
    assert released_at is not None

    with engine.begin() as conn:  # the same seat can be assigned again
        assert seats.assign(conn, context(A), SEAT_193)["status"] == "ASSIGNED"
    assert active_rows(engine) == [(A, SEAT_193), (E, SEAT_A03)]


@pytest.mark.parametrize("student_id,seat_id,ctx_args,expected", [
    (E, SEAT_193, {}, ErrorCode.STUDENT_HAS_SEAT),
    (G, SEAT_A03, {}, ErrorCode.SEAT_TAKEN),
    (G, SEAT_188, {}, ErrorCode.SEAT_DISABLED),
    (G, SEAT_193, {"day": SATURDAY}, ErrorCode.OUT_OF_PERIOD),
])
def test_assign_rechecks_and_changes_nothing_on_failure(engine, student_id, seat_id, ctx_args, expected):
    before = active_rows(engine)
    with pytest.raises(ServiceError) as caught, engine.begin() as conn:
        seats.assign(conn, context(student_id, **ctx_args), seat_id)
    assert caught.value.error["code"] == expected
    assert active_rows(engine) == before


def test_release_without_seat_changes_nothing(engine):
    before = active_rows(engine)
    with pytest.raises(ServiceError) as caught, engine.begin() as conn:
        seats.release(conn, context(G))
    assert caught.value.error["code"] == ErrorCode.NO_ACTIVE_SEAT
    assert active_rows(engine) == before


def test_unique_index_violation_becomes_seat_taken(engine, monkeypatch):
    # Simulate a pre-check that missed the active assignment: the partial unique index still refuses it.
    monkeypatch.setattr(rules, "check_seat_assign", lambda conn, ctx, seat_id: None)
    with pytest.raises(ServiceError) as caught, engine.begin() as conn:
        seats.assign(conn, context(G), SEAT_A03)
    assert caught.value.error["code"] == ErrorCode.SEAT_TAKEN
    assert active_rows(engine) == [(E, SEAT_A03)]


def test_simultaneous_assignment_of_one_seat(db_path):
    build_database(db_path)
    engines = [make_engine(db_path) for _ in range(2)]
    barrier, outcomes = threading.Barrier(2), {}

    def attempt(engine, student_id):
        barrier.wait()
        try:
            with engine.begin() as conn:
                outcomes[student_id] = seats.assign(conn, context(student_id), SEAT_193)["status"]
        except ServiceError as error:
            outcomes[student_id] = error.error["code"]

    threads = [threading.Thread(target=attempt, args=(engine, student))
               for engine, student in zip(engines, (A, G))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    for engine in engines:
        engine.dispose()
    assert sorted(outcomes.values()) == sorted(["ASSIGNED", ErrorCode.SEAT_TAKEN])
    check = make_engine(db_path)
    assert len([row for row in active_rows(check) if row.seat_id == SEAT_193]) == 1
    check.dispose()
