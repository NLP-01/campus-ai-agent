import pytest

from backend.nlp.entity import ResolutionStatus
from backend.nlp.room import (
    ConditionKind,
    ConditionResolutionStatus,
    RoomResolutionResult,
    RoomResolver,
    extract_seat_conditions,
)


ROOMS = (
    {"room_id": 1, "name": "8층 제1열람실", "location": "학술정보관 8층"},
    {"room_id": 2, "name": "4층 제2열람실", "location": "학술정보관 4층"},
)


@pytest.mark.parametrize("query, room_id", [
    ("8층 도서관", 1),
    ("도서관 8층", 1),
    ("８ 층 제１열람실", 1),
    ("학술정보관 4층", 2),
    ("제2열람실", 2),
])
def test_room_resolution_uses_dynamic_room_data(query, room_id):
    result = RoomResolver().resolve(query, ROOMS)
    assert result.status is ResolutionStatus.RESOLVED
    assert result.room_id == room_id
    assert result.can_query


@pytest.mark.parametrize("query, reason", [
    ("8층 제2열람실", "NO_ROOM_CANDIDATE"),
    ("18층 도서관", "NO_ROOM_CANDIDATE"),
    ("제11열람실", "NO_ROOM_CANDIDATE"),
    ("9층 열람실", "NO_ROOM_CANDIDATE"),
])
def test_explicit_constraints_must_match_exactly(query, reason):
    result = RoomResolver().resolve(query, ROOMS)
    assert result.status is ResolutionStatus.NOT_FOUND
    assert result.reason == reason
    assert result.room_id is None


@pytest.mark.parametrize("query", [
    "8층 말고 4층",
    "4층 제외하고 8층",
    "8층이 아닌 4층",
    "제1열람실 말고 제2열람실",
])
def test_multiple_explicit_room_constraints_never_confirm_first_match(query):
    result = RoomResolver().resolve(query, ROOMS)
    assert result.status is ResolutionStatus.NOT_FOUND
    assert result.reason == "CONFLICTING_ROOM_CONSTRAINTS"
    assert result.room_id is None
    assert result.can_query is False


def test_room_only_condition_does_not_choose_a_room():
    result = RoomResolver().resolve("창가 자리", ROOMS)
    assert result.status is ResolutionStatus.NOT_FOUND
    assert result.reason == "ROOM_QUERY_REQUIRED"
    assert result.want_window is True
    assert result.room_id is None
    assert result.can_query is False


@pytest.mark.parametrize("query, window, outlet", [
    ("창가 자리", True, False),
    ("창가 콘센트 자리", True, True),
    ("8층 창가는 상관없어", False, False),
    ("창가 아니어도 돼", False, False),
    ("콘센트", False, True),
    ("전원 충전 가능", False, True),
])
def test_supported_seat_conditions(query, window, outlet):
    result = extract_seat_conditions(query)
    assert result.status is ConditionResolutionStatus.SUPPORTED
    assert result.want_window is window
    assert result.want_outlet is outlet
    assert result.can_query


@pytest.mark.parametrize("query, reason", [
    ("창가 말고", "EXCLUDED_CONDITION_NOT_SUPPORTED"),
    ("콘센트 없는 자리", "EXCLUDED_CONDITION_NOT_SUPPORTED"),
    ("창가 또는 콘센트", "OR_CONDITION_NOT_SUPPORTED"),
])
def test_unrepresentable_conditions_are_not_silently_coerced(query, reason):
    result = extract_seat_conditions(query)
    assert result.status is ConditionResolutionStatus.UNSUPPORTED
    assert result.reason == reason
    assert not result.can_query


def test_conflicting_conditions_are_distinct_from_exclusions():
    result = extract_seat_conditions("창가 자리인데 창가 말고")
    assert result.status is ConditionResolutionStatus.CONFLICT
    assert result.window is ConditionKind.CONFLICT
    assert result.reason == "CONFLICTING_CONDITION"
    assert not result.can_query


def test_unsupported_condition_blocks_query_even_when_room_is_resolved():
    result = RoomResolver().resolve("4층 콘센트 없는 자리", ROOMS)
    assert result.status is ResolutionStatus.RESOLVED
    assert result.room_id == 2
    assert result.condition_status is ConditionResolutionStatus.UNSUPPORTED
    assert result.can_query is False
    assert result.to_dict()["can_query"] is False


def test_ambiguous_result_invariant_and_serialization():
    rooms = ROOMS + ({"room_id": 3, "name": "4층 제3열람실", "location": "학술정보관 4층"},)
    result = RoomResolver().resolve("4층 열람실", rooms)
    assert result.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert {candidate.room_id for candidate in result.candidates} == {2, 3}
    assert result.to_dict()["requires_user_selection"] is True


def test_result_invariants_reject_invalid_states():
    with pytest.raises(ValueError):
        RoomResolutionResult(ResolutionStatus.RESOLVED)
    with pytest.raises(ValueError):
        RoomResolutionResult(ResolutionStatus.AMBIGUOUS_ENTITY)
    with pytest.raises(ValueError):
        RoomResolutionResult(ResolutionStatus.NOT_FOUND, room_id=1)
