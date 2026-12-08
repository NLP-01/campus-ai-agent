from datetime import date, datetime

import pytest
from sqlalchemy import text

from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.nlp.entity import ResolutionStatus
from backend.nlp.room import ConditionResolutionStatus, resolve_room
from backend.services import seats
from backend.services.contracts import ServiceContext
from backend.services.demo_settings import KST


DEMO = date(2026, 11, 16)


def context(student_id=7):
    return ServiceContext(student_id, DEMO, datetime(2026, 11, 16, 12, tzinfo=KST))


@pytest.fixture
def engine(db_path):
    build_database(db_path)
    engine = make_engine(db_path)
    yield engine
    engine.dispose()


def test_resolver_uses_active_seed_rooms_and_extracts_conditions(engine):
    with engine.connect() as conn:
        result = resolve_room(conn, context(), "8층 도서관 창가 콘센트 자리")
    assert result.status is ResolutionStatus.RESOLVED
    assert result.room_id == 1
    assert result.room_name == "8층 제1열람실"
    assert result.location == "학술정보관 8층"
    assert result.want_window is True
    assert result.want_outlet is True
    assert result.can_query is True


def test_resolver_does_not_expose_disabled_room(engine):
    with engine.begin() as conn:
        conn.execute(text("UPDATE study_rooms SET enabled = 0 WHERE room_id = 1"))
        result = resolve_room(conn, context(), "8층 도서관")
    assert result.status is ResolutionStatus.NOT_FOUND
    assert result.room_id is None


def test_resolver_handles_runtime_room_id_changes_and_new_rooms(engine):
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM study_seats WHERE room_id = 1"))
        conn.execute(text("DELETE FROM study_rooms WHERE room_id = 1"))
        conn.execute(text(
            "INSERT INTO study_rooms(room_id, name, location, enabled) "
            "VALUES (10, '8층 제1열람실', '학술정보관 8층', 1)"
        ))
        conn.execute(text(
            "INSERT INTO study_rooms(room_id, name, location, enabled) "
            "VALUES (30, '12층 제3열람실', '학술정보관 12층', 1)"
        ))
        changed = resolve_room(conn, context(), "8층 도서관")
        added = resolve_room(conn, context(), "12층 도서관")
    assert changed.status is ResolutionStatus.RESOLVED
    assert changed.room_id == 10
    assert added.status is ResolutionStatus.RESOLVED
    assert added.room_id == 30


def test_same_floor_is_ambiguous_and_conflicting_conditions_block_query(engine):
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO study_rooms(room_id, name, location, enabled) "
            "VALUES (30, '4층 제3열람실', '학술정보관 4층', 1)"
        ))
        ambiguous = resolve_room(conn, context(), "4층 열람실")
        unsupported = resolve_room(conn, context(), "4층 콘센트 없는 자리")
    assert ambiguous.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert {candidate.room_id for candidate in ambiguous.candidates} == {2, 30}
    assert unsupported.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert unsupported.condition_status is ConditionResolutionStatus.UNSUPPORTED
    assert unsupported.can_query is False


@pytest.mark.parametrize("query", [
    "8층 말고 4층",
    "4층 제외하고 8층",
    "8층이 아닌 4층",
    "제1열람실 말고 제2열람실",
])
def test_seed_room_exclusion_queries_do_not_confirm_a_room(engine, query):
    with engine.connect() as conn:
        result = resolve_room(conn, context(), query)
    assert result.status is ResolutionStatus.NOT_FOUND
    assert result.reason == "CONFLICTING_ROOM_CONSTRAINTS"
    assert result.can_query is False


def test_seed_room_one_conditions_are_delegated_to_s05(engine):
    with engine.connect() as conn:
        all_available = seats.list_seats(conn, context(), 1, available_only=True)["seats"]
        window = seats.list_seats(conn, context(), 1, want_window=True, available_only=True)["seats"]
        outlet = seats.list_seats(conn, context(), 1, want_outlet=True, available_only=True)["seats"]
        window_outlet = seats.list_seats(
            conn, context(), 1, want_window=True, want_outlet=True, available_only=True
        )["seats"]
    assert len(all_available) == 11
    assert [seat["seat_no"] for seat in window] == [str(number) for number in range(190, 198)]
    assert [seat["seat_no"] for seat in outlet] == ["186", "190", "192", "193", "194", "196"]
    assert [seat["seat_no"] for seat in window_outlet] == ["190", "192", "193", "194", "196"]
