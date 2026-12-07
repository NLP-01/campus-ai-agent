"""Reading-room judgements (S-05): operating status, seat assignment and release pre-checks.

Rules, messages and sources come from policies/rules/seat.json (constitution III). The business date is
`ctx.demo_date`; only the operating-hours check uses `ctx.now_kst` (constitution V).
"""
from __future__ import annotations

import json
from datetime import date, time
from functools import cache

from sqlalchemy import Connection, text

from backend.rules.validators import RULES_DIR
from backend.services.contracts import ErrorBody, ErrorCode, OperationMode, OperationStatus, ServiceContext

SEAT_USERS = ("ENROLLED", "ON_LEAVE")
HOURS_TEXT = {"OPEN": None, "OPEN_24H": "24시간", "CLOSED": "휴관"}  # None: filled from seat.json


@cache
def _rules() -> dict[str, dict]:
    data = json.loads((RULES_DIR / "seat.json").read_text(encoding="utf-8"))
    return {rule["rule_id"]: rule for rule in data["rules"]}


def _opening_hours() -> tuple[time, time]:
    value = _rules()["SEAT-OPEN-HOURS"]["value"]
    return time.fromisoformat(value["open"]), time.fromisoformat(value["close"])


def _failure(rule_id: str) -> ErrorBody:
    rule = _rules()[rule_id]
    return {"code": ErrorCode(rule["reason_code"]), "message": rule["message"],
            "details": {"rule": rule_id, "source": list(rule["source"])}}


def operation_mode(conn: Connection, day: date) -> OperationMode:
    """The day's row in library_operation_days, otherwise Saturday/Sunday CLOSED and weekdays OPEN."""
    mode = conn.execute(text("SELECT mode FROM library_operation_days WHERE op_date = :day"),
                        {"day": day.isoformat()}).scalar_one_or_none()
    if mode is not None:
        return mode
    return "CLOSED" if day.weekday() >= 5 else "OPEN"


def operation_status(conn: Connection, ctx: ServiceContext) -> OperationStatus:
    """API_SPEC 4.7 `operation`. With the admin check turned off, `open_now` is true: assignment is allowed."""
    mode = operation_mode(conn, ctx.demo_date)
    opens, closes = _opening_hours()
    if mode == "OPEN":
        open_now = opens <= ctx.now_kst.time() < closes
    else:
        open_now = mode == "OPEN_24H"
    return {
        "date": ctx.demo_date.isoformat(),
        "mode": mode,
        "hours": HOURS_TEXT[mode] or f"{opens:%H:%M}~{closes:%H:%M}",
        "open_now": open_now or not ctx.seat_operation_check,
    }


def check_seat_assign(conn: Connection, ctx: ServiceContext, seat_id: int) -> ErrorBody | None:
    """Pre-check for `seats.assign`. None = the seat can be assigned to the session student.

    Order: user eligibility, operating day and hours (when the admin check is on), seat exists, seat and
    room enabled, the student's own active seat, then the seat's active assignment. A student who already
    holds a seat hears that first, because releasing it comes before choosing another.
    """
    status = conn.execute(text("SELECT academic_status FROM students WHERE student_id = :student_id"),
                          {"student_id": ctx.student_id}).scalar_one_or_none()
    if status is None:
        return {"code": ErrorCode.NOT_FOUND, "message": "학생 정보를 찾을 수 없습니다."}
    if status not in SEAT_USERS:
        return _failure("SEAT-ELIGIBLE-USER")

    if ctx.seat_operation_check:
        mode = operation_mode(conn, ctx.demo_date)
        if mode == "CLOSED":
            return _failure("SEAT-OPEN-DAY")
        opens, closes = _opening_hours()
        if mode == "OPEN" and not opens <= ctx.now_kst.time() < closes:
            return _failure("SEAT-OPEN-HOURS")

    seat = conn.execute(
        text("SELECT s.enabled AS seat_enabled, r.enabled AS room_enabled,"
             " EXISTS (SELECT 1 FROM seat_assignments AS a WHERE a.seat_id = s.seat_id AND a.released_at IS NULL)"
             " AS taken"
             " FROM study_seats AS s JOIN study_rooms AS r ON r.room_id = s.room_id WHERE s.seat_id = :seat_id"),
        {"seat_id": seat_id},
    ).one_or_none()
    if seat is None:
        return {"code": ErrorCode.NOT_FOUND, "message": "해당 좌석을 찾을 수 없습니다."}
    if not (seat.seat_enabled and seat.room_enabled):
        return {"code": ErrorCode.SEAT_DISABLED, "message": "선택한 좌석은 현재 이용할 수 없는 좌석입니다.",
                "details": {"rule": "SEAT-AVAILABLE", "source": list(_rules()["SEAT-AVAILABLE"]["source"])}}
    if _has_active_seat(conn, ctx.student_id):
        return _failure("SEAT-ONE-PER-STUDENT")
    if seat.taken:
        return _failure("SEAT-AVAILABLE")
    return None


def check_seat_release(conn: Connection, ctx: ServiceContext) -> ErrorBody | None:
    """Pre-check for `seats.release`. Release is allowed on closed days and outside operating hours."""
    if _has_active_seat(conn, ctx.student_id):
        return None
    return {"code": ErrorCode.NO_ACTIVE_SEAT, "message": "반납할 좌석이 없습니다."}


def _has_active_seat(conn: Connection, student_id: int) -> bool:
    return conn.execute(
        text("SELECT EXISTS (SELECT 1 FROM seat_assignments WHERE student_id = :student_id"
             " AND released_at IS NULL)"),
        {"student_id": student_id},
    ).scalar_one() == 1
