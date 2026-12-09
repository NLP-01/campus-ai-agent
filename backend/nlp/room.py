"""Natural-language resolution for study rooms and seat preferences.

Room resolution deliberately stays separate from the course/scholarship
resolver.  Study rooms are a small, structured data set, so normalization,
explicit floor/room-number constraints, and derived aliases are sufficient.
No embedding or lexical retrieval is used here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Sequence, TypedDict

from backend.services import seats as seat_service
from backend.services.contracts import RoomRef, ServiceContext

from .entity import ResolutionStatus, compact_text, normalize_text


class ConditionKind(StrEnum):
    NONE = "NONE"
    REQUIRED = "REQUIRED"
    IRRELEVANT = "IRRELEVANT"
    EXCLUDED = "EXCLUDED"
    OR = "OR"
    CONFLICT = "CONFLICT"


class ConditionResolutionStatus(StrEnum):
    SUPPORTED = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    CONFLICT = "CONFLICT"


@dataclass(frozen=True)
class SeatConditionResult:
    """Independent interpretation of seat-condition language."""

    want_window: bool = False
    want_outlet: bool = False
    window: ConditionKind = ConditionKind.NONE
    outlet: ConditionKind = ConditionKind.NONE
    status: ConditionResolutionStatus = ConditionResolutionStatus.SUPPORTED
    reason: str | None = None

    @property
    def can_query(self) -> bool:
        return self.status is ConditionResolutionStatus.SUPPORTED

    def __post_init__(self) -> None:
        kinds = (self.window, self.outlet)
        if self.status is ConditionResolutionStatus.SUPPORTED:
            if any(kind in (ConditionKind.EXCLUDED, ConditionKind.OR, ConditionKind.CONFLICT)
                   for kind in kinds):
                raise ValueError("unsupported condition kinds require UNSUPPORTED or CONFLICT status")
        elif self.status is ConditionResolutionStatus.UNSUPPORTED:
            if not any(kind in (ConditionKind.EXCLUDED, ConditionKind.OR) for kind in kinds):
                raise ValueError("UNSUPPORTED requires an excluded or OR condition")
        elif self.status is ConditionResolutionStatus.CONFLICT:
            if ConditionKind.CONFLICT not in kinds:
                raise ValueError("CONFLICT requires a conflicting condition")
        else:
            raise ValueError("unknown condition resolution status")

    def to_dict(self) -> dict[str, object]:
        return {
            "want_window": self.want_window,
            "want_outlet": self.want_outlet,
            "window": self.window.value,
            "outlet": self.outlet.value,
            "status": self.status.value,
            "can_query": self.can_query,
            **({"reason": self.reason} if self.reason is not None else {}),
        }


class _ConditionFields(TypedDict):
    want_window: bool
    want_outlet: bool
    window_condition: ConditionKind
    outlet_condition: ConditionKind
    condition_status: ConditionResolutionStatus
    condition_reason: str | None


@dataclass(frozen=True)
class RoomCandidate:
    room_id: int
    room_name: str
    location: str
    match_method: str

    def to_dict(self) -> dict[str, object]:
        return {
            "room_id": self.room_id,
            "room_name": self.room_name,
            "location": self.location,
            "match_method": self.match_method,
        }


@dataclass(frozen=True)
class RoomResolutionResult:
    """Room identity and seat-condition resolution with explicit invariants."""

    status: ResolutionStatus
    room_id: int | None = None
    room_name: str | None = None
    location: str | None = None
    candidates: tuple[RoomCandidate, ...] = ()
    want_window: bool = False
    want_outlet: bool = False
    window_condition: ConditionKind = ConditionKind.NONE
    outlet_condition: ConditionKind = ConditionKind.NONE
    condition_status: ConditionResolutionStatus = ConditionResolutionStatus.SUPPORTED
    condition_reason: str | None = None
    reason: str | None = None

    @property
    def can_query(self) -> bool:
        return self.status is ResolutionStatus.RESOLVED and self.condition_status is ConditionResolutionStatus.SUPPORTED

    def __post_init__(self) -> None:
        if self.status is ResolutionStatus.RESOLVED:
            if self.room_id is None or self.room_name is None or self.location is None or self.candidates:
                raise ValueError("RESOLVED requires one room and no candidates")
        elif self.status is ResolutionStatus.AMBIGUOUS_ENTITY:
            if self.room_id is not None or self.room_name is not None or self.location is not None:
                raise ValueError("AMBIGUOUS_ENTITY cannot contain a resolved room")
            if len(self.candidates) < 2:
                raise ValueError("AMBIGUOUS_ENTITY requires multiple candidates")
        elif self.status is ResolutionStatus.NOT_FOUND:
            if self.room_id is not None or self.room_name is not None or self.location is not None or self.candidates:
                raise ValueError("NOT_FOUND cannot contain a resolved room or candidates")
        else:
            raise ValueError("unknown room resolution status")

    def to_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "status": self.status.value,
            "room_id": self.room_id,
            "room_name": self.room_name,
            "location": self.location,
            "candidates": [candidate.to_dict() for candidate in self.candidates],
            "want_window": self.want_window,
            "want_outlet": self.want_outlet,
            "conditions": {
                "window": self.window_condition.value,
                "outlet": self.outlet_condition.value,
                "status": self.condition_status.value,
                "can_query": self.condition_status is ConditionResolutionStatus.SUPPORTED,
            },
            "can_query": self.can_query,
        }
        if self.reason is not None:
            result["reason"] = self.reason
        if self.condition_reason is not None:
            result["conditions"]["reason"] = self.condition_reason  # type: ignore[index]
        if self.status is ResolutionStatus.AMBIGUOUS_ENTITY:
            result["requires_user_selection"] = True
        return result


@dataclass(frozen=True)
class _RoomFeatures:
    room: RoomRef
    floor: int | None
    number: int | None
    name: str
    location: str


_FLOOR_RE = re.compile(r"(?<!\d)(\d{1,3})\s*층")
_ROOM_NUMBER_RE = re.compile(r"(?:제\s*)?(\d{1,3})\s*열람실")

_WINDOW_RE = re.compile(r"창가|창문\s*(?:쪽|옆)")
_OUTLET_RE = re.compile(r"콘센트|전원|충전\s*(?:가능|할\s*수)")
_IRRELEVANT_WINDOW_RE = re.compile(r"창가(?:\s*자리)?(?:는|을)?\s*(?:상관없(?:어|습니다)|무관|아니어도\s*(?:돼|됩니다)|괜찮아)")
_IRRELEVANT_OUTLET_RE = re.compile(r"(?:콘센트|전원)(?:는|을)?\s*(?:상관없(?:어|습니다)|무관|아니어도\s*(?:돼|됩니다)|괜찮아)")
_EXCLUDED_WINDOW_RE = re.compile(r"창가(?:\s*자리)?\s*(?:말고|아닌|아니(?!어도)|없는)")
_EXCLUDED_OUTLET_RE = re.compile(r"(?:콘센트|전원)(?:\s*자리)?\s*(?:말고|아닌|아니|없는)")
_OR_RE = re.compile(r"(?:창가|창문\s*(?:쪽|옆)|콘센트|전원|충전\s*(?:가능|할\s*수))(?:\s*자리)?\s*(?:또는|이나|나)\s*")


def _condition_kind(query: str, feature: str) -> ConditionKind:
    if feature == "window":
        irrelevant, excluded, positive = _IRRELEVANT_WINDOW_RE, _EXCLUDED_WINDOW_RE, _WINDOW_RE
    else:
        irrelevant, excluded, positive = _IRRELEVANT_OUTLET_RE, _EXCLUDED_OUTLET_RE, _OUTLET_RE
    has_irrelevant = bool(irrelevant.search(query))
    has_excluded = bool(excluded.search(query))
    # Do not count the keyword inside "창가 상관없어" or "창가 말고" as
    # a positive requirement.  A second occurrence outside that phrase is
    # still detected, e.g. "창가인데 창가 말고".
    residual = irrelevant.sub("", query)
    residual = excluded.sub("", residual)
    has_positive = bool(positive.search(residual))
    if has_excluded and (has_positive or has_irrelevant):
        return ConditionKind.CONFLICT
    if has_excluded:
        return ConditionKind.EXCLUDED
    if has_irrelevant and has_positive:
        return ConditionKind.CONFLICT
    if has_irrelevant:
        return ConditionKind.IRRELEVANT
    if has_positive:
        return ConditionKind.REQUIRED
    return ConditionKind.NONE


def extract_seat_conditions(query: str) -> SeatConditionResult:
    """Extract only conditions representable by get_available_seats."""
    if not isinstance(query, str):
        raise TypeError("query must be a string")
    normalized = normalize_text(query)
    window = _condition_kind(normalized, "window")
    outlet = _condition_kind(normalized, "outlet")
    if _OR_RE.search(normalized):
        return SeatConditionResult(
            want_window=False,
            want_outlet=False,
            window=ConditionKind.OR if window is not ConditionKind.NONE else ConditionKind.NONE,
            outlet=ConditionKind.OR if outlet is not ConditionKind.NONE else ConditionKind.NONE,
            status=ConditionResolutionStatus.UNSUPPORTED,
            reason="OR_CONDITION_NOT_SUPPORTED",
        )
    if ConditionKind.CONFLICT in (window, outlet):
        return SeatConditionResult(
            window=window,
            outlet=outlet,
            status=ConditionResolutionStatus.CONFLICT,
            reason="CONFLICTING_CONDITION",
        )
    if ConditionKind.EXCLUDED in (window, outlet):
        return SeatConditionResult(
            window=window,
            outlet=outlet,
            status=ConditionResolutionStatus.UNSUPPORTED,
            reason="EXCLUDED_CONDITION_NOT_SUPPORTED",
        )
    return SeatConditionResult(
        want_window=window is ConditionKind.REQUIRED,
        want_outlet=outlet is ConditionKind.REQUIRED,
        window=window,
        outlet=outlet,
    )


def _features(rooms: Sequence[RoomRef]) -> tuple[_RoomFeatures, ...]:
    result = []
    for room in rooms:
        name = normalize_text(room["name"])
        location = normalize_text(room["location"])
        floor_match = _FLOOR_RE.search(f"{name} {location}")
        number_match = _ROOM_NUMBER_RE.search(name)
        result.append(_RoomFeatures(
            room=room,
            floor=int(floor_match.group(1)) if floor_match else None,
            number=int(number_match.group(1)) if number_match else None,
            name=compact_text(name),
            location=compact_text(location),
        ))
    return tuple(result)


def _room_constraints(query: str) -> tuple[int | None, int | None]:
    floors, numbers = _room_constraint_values(query)
    return (
        floors[0] if floors else None,
        numbers[0] if numbers else None,
    )


def _room_constraint_values(query: str) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Return all explicit floor and room-number constraints in query order."""
    floors = tuple(int(match.group(1)) for match in _FLOOR_RE.finditer(query))
    numbers = tuple(int(match.group(1)) for match in _ROOM_NUMBER_RE.finditer(query))
    return floors, numbers


def _has_conflicting_room_constraints(query: str) -> bool:
    floors, numbers = _room_constraint_values(query)
    return len(set(floors)) > 1 or len(set(numbers)) > 1


def _room_matches(query: str, feature: _RoomFeatures) -> tuple[bool, str]:
    floor, number = _room_constraints(query)
    if floor is not None and feature.floor != floor:
        return False, ""
    if number is not None and feature.number != number:
        return False, ""
    if floor is not None or number is not None:
        return True, "explicit_constraint"

    compact_query = compact_text(query)
    if compact_query == feature.name:
        return True, "canonical_exact"
    if compact_query == feature.location:
        return True, "location_exact"
    if "열람실" in compact_query and "열람실" in feature.name:
        return True, "room_generic"
    if compact_query and compact_query in feature.name + feature.location:
        return True, "name_or_location_contains"
    return False, ""


def _condition_fields(condition: SeatConditionResult) -> _ConditionFields:
    return {
        "want_window": condition.want_window,
        "want_outlet": condition.want_outlet,
        "window_condition": condition.window,
        "outlet_condition": condition.outlet,
        "condition_status": condition.status,
        "condition_reason": condition.reason,
    }


class RoomResolver:
    """Resolve an enabled study room without semantic retrieval."""

    def resolve_room(self, conn, ctx: ServiceContext, query: str) -> RoomResolutionResult:
        if not isinstance(query, str) or not query.strip():
            condition = extract_seat_conditions(query if isinstance(query, str) else "")
            return RoomResolutionResult(
                status=ResolutionStatus.NOT_FOUND,
                reason="EMPTY_QUERY",
                **_condition_fields(condition),
            )
        rooms = seat_service.list_rooms(conn, ctx)
        return self.resolve(query, rooms)

    def resolve(self, query: str, rooms: Sequence[RoomRef]) -> RoomResolutionResult:
        if not isinstance(query, str) or not query.strip():
            condition = extract_seat_conditions(query if isinstance(query, str) else "")
            return RoomResolutionResult(status=ResolutionStatus.NOT_FOUND, reason="EMPTY_QUERY",
                                        **_condition_fields(condition))
        normalized = normalize_text(query)
        condition = extract_seat_conditions(normalized)
        condition_fields = _condition_fields(condition)
        if _has_conflicting_room_constraints(normalized):
            return RoomResolutionResult(
                status=ResolutionStatus.NOT_FOUND,
                reason="CONFLICTING_ROOM_CONSTRAINTS",
                **condition_fields,
            )
        features = _features(rooms)
        matched: list[tuple[_RoomFeatures, str]] = [
            (feature, method) for feature in features
            for is_match, method in [_room_matches(normalized, feature)] if is_match
        ]
        if not matched:
            reason = "NO_ROOM_CANDIDATE"
            if not _room_constraints(normalized)[0] and not _room_constraints(normalized)[1]:
                if condition.window is not ConditionKind.NONE or condition.outlet is not ConditionKind.NONE:
                    reason = "ROOM_QUERY_REQUIRED"
            return RoomResolutionResult(status=ResolutionStatus.NOT_FOUND, reason=reason, **condition_fields)

        candidates = tuple(
            RoomCandidate(feature.room["room_id"], feature.room["name"], feature.room["location"], method)
            for feature, method in matched
        )
        if len(candidates) > 1:
            return RoomResolutionResult(status=ResolutionStatus.AMBIGUOUS_ENTITY,
                                        candidates=candidates, **condition_fields)
        candidate = candidates[0]
        return RoomResolutionResult(
            status=ResolutionStatus.RESOLVED,
            room_id=candidate.room_id,
            room_name=candidate.room_name,
            location=candidate.location,
            **condition_fields,
        )


def resolve_room(conn, ctx: ServiceContext, query: str) -> RoomResolutionResult:
    """Convenience entry point for the future tool-layer integration."""
    return RoomResolver().resolve_room(conn, ctx, query)


__all__ = [
    "ConditionKind", "ConditionResolutionStatus", "RoomCandidate", "RoomResolutionResult",
    "RoomResolver", "SeatConditionResult", "extract_seat_conditions", "resolve_room",
]
