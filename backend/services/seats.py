"""Reading rooms and seats: lookup, assignment and release (S-05, API_SPEC 4.7·6.1, DB_SPEC 5.4).

The operating-day exception functions at the end belong to the Mock admin panel (P-03, API_SPEC 7장).
"""
from __future__ import annotations

from sqlalchemy import Connection, exc, text

from backend import rules
from backend.rules.seat import operation_status
from backend.services.contracts import (ActiveSeat, ErrorCode, RoomRef, RoomSeats, SeatAssignmentResult,
                                        SeatItem, ServiceContext, ServiceError, WriteResult)


def _utc_iso(timestamp: str) -> str:
    """SQLite CURRENT_TIMESTAMP ('YYYY-MM-DD HH:MM:SS', UTC) → API_SPEC 2.1 ISO 8601 UTC."""
    return timestamp.replace(" ", "T") + "Z"


def list_rooms(conn: Connection, ctx: ServiceContext) -> list[RoomRef]:
    """`list_study_rooms`. Enabled rooms only."""
    rows = conn.execute(text("SELECT room_id, name, location FROM study_rooms WHERE enabled = 1 ORDER BY room_id"))
    return [{"room_id": row.room_id, "name": row.name, "location": row.location} for row in rows]


def list_seats(conn: Connection, ctx: ServiceContext, room_id: int, want_window: bool = False,
               want_outlet: bool = False, available_only: bool = False) -> RoomSeats:
    """`get_available_seats`. Filters narrow `seats`; `counts` always covers the whole room (MINE is in use)."""
    room = conn.execute(text("SELECT room_id, name, location, enabled FROM study_rooms WHERE room_id = :room_id"),
                        {"room_id": room_id}).one_or_none()
    if room is None:
        raise ServiceError({"code": ErrorCode.NOT_FOUND, "message": "해당 열람실을 찾을 수 없습니다."})

    rows = conn.execute(
        text("SELECT s.seat_id, s.seat_no, s.is_window, s.has_outlet, s.enabled, a.student_id AS holder"
             " FROM study_seats AS s"
             " LEFT JOIN seat_assignments AS a ON a.seat_id = s.seat_id AND a.released_at IS NULL"
             " WHERE s.room_id = :room_id ORDER BY s.seat_id"),
        {"room_id": room_id},
    ).all()
    seats: list[SeatItem] = []
    counts = {"total": len(rows), "available": 0, "in_use": 0, "disabled": 0}
    for row in rows:
        if row.holder == ctx.student_id:
            state = "MINE"
        elif row.holder is not None:
            state = "IN_USE"
        elif not (row.enabled and room.enabled):
            state = "DISABLED"
        else:
            state = "AVAILABLE"
        counts[{"MINE": "in_use", "IN_USE": "in_use", "DISABLED": "disabled", "AVAILABLE": "available"}[state]] += 1
        if ((want_window and not row.is_window) or (want_outlet and not row.has_outlet)
                or (available_only and state != "AVAILABLE")):
            continue
        seats.append({"seat_id": row.seat_id, "seat_no": row.seat_no, "is_window": bool(row.is_window),
                      "has_outlet": bool(row.has_outlet), "state": state})
    return {"room": {"room_id": room.room_id, "name": room.name, "location": room.location},
            "seats": seats, "counts": counts, "operation": operation_status(conn, ctx)}


def _active(conn: Connection, student_id: int):
    return conn.execute(
        text("SELECT a.assignment_id, a.assigned_at, s.seat_no, r.name AS room_name"
             " FROM seat_assignments AS a JOIN study_seats AS s ON s.seat_id = a.seat_id"
             " JOIN study_rooms AS r ON r.room_id = s.room_id"
             " WHERE a.student_id = :student_id AND a.released_at IS NULL"),
        {"student_id": student_id},
    ).one_or_none()


def get_active(conn: Connection, ctx: ServiceContext) -> ActiveSeat | None:
    """The session student's active seat, or None."""
    row = _active(conn, ctx.student_id)
    if row is None:
        return None
    return {"room_name": row.room_name, "seat_no": row.seat_no, "assigned_at": _utc_iso(row.assigned_at)}


def assign(conn: Connection, ctx: ServiceContext, seat_id: int) -> SeatAssignmentResult:
    """Execution of `assign_seat`, inside the caller's `BEGIN IMMEDIATE` transaction (never commits)."""
    error = rules.check_seat_assign(conn, ctx, seat_id)
    if error is not None:
        raise ServiceError(error)
    try:
        assignment_id = conn.execute(
            text("INSERT INTO seat_assignments (student_id, seat_id) VALUES (:student_id, :seat_id)"),
            {"student_id": ctx.student_id, "seat_id": seat_id},
        ).lastrowid
    except exc.IntegrityError as error:  # partial unique index: the last line of defence (DB_SPEC 5.4)
        raise ServiceError({"code": ErrorCode.SEAT_TAKEN, "message": "선택한 좌석은 사용할 수 없습니다."}) from error
    row = _active(conn, ctx.student_id)
    return {"type": "seat_assignment", "id": assignment_id, "status": "ASSIGNED",
            "message": f"{row.room_name} {row.seat_no}번 좌석이 발급되었습니다.",
            "room_name": row.room_name, "seat_no": row.seat_no}


def release(conn: Connection, ctx: ServiceContext) -> WriteResult:
    """Execution of `release_seat`, inside the caller's transaction. Allowed on closed days."""
    error = rules.check_seat_release(conn, ctx)
    if error is not None:
        raise ServiceError(error)
    row = _active(conn, ctx.student_id)
    conn.execute(text("UPDATE seat_assignments SET released_at = CURRENT_TIMESTAMP"
                      " WHERE assignment_id = :assignment_id"), {"assignment_id": row.assignment_id})
    return {"type": "seat_release", "id": row.assignment_id, "status": "RELEASED",
            "message": f"{row.room_name} {row.seat_no}번 좌석을 반납했습니다."}


# ---------------------------------------------------------------- operating-day exceptions (P-03, API_SPEC 7장)

OPERATION_MODES = ("CLOSED", "OPEN", "OPEN_24H")


def _operation_day(row) -> dict:
    return {"date": row.op_date, "mode": row.mode, "note": row.note}


def list_operation_days(conn: Connection, date_from: str | None = None, date_to: str | None = None) -> list[dict]:
    """GET /api/admin/library-days: registered exceptions only (days without a row use the default rule)."""
    rows = conn.execute(
        text("SELECT op_date, mode, note FROM library_operation_days"
             " WHERE (:date_from IS NULL OR op_date >= :date_from) AND (:date_to IS NULL OR op_date <= :date_to)"
             " ORDER BY op_date"),
        {"date_from": date_from, "date_to": date_to},
    )
    return [_operation_day(row) for row in rows]


def set_operation_day(conn: Connection, day: str, mode: str, note: str | None = None) -> dict:
    """PUT /api/admin/library-days/{date}: register or replace the day's exception."""
    if mode not in OPERATION_MODES:
        raise ServiceError({"code": ErrorCode.INVALID_PARAMETER, "message": f"알 수 없는 운영 방식입니다: {mode}",
                            "details": {"mode": mode, "allowed": list(OPERATION_MODES)}})
    row = conn.execute(
        text("INSERT INTO library_operation_days (op_date, mode, note) VALUES (:day, :mode, :note)"
             " ON CONFLICT (op_date) DO UPDATE SET mode = excluded.mode, note = excluded.note"
             " RETURNING op_date, mode, note"),
        {"day": day, "mode": mode, "note": note},
    ).one()
    return _operation_day(row)


def delete_operation_day(conn: Connection, day: str) -> None:
    """DELETE /api/admin/library-days/{date}: back to the default rule. A day without a row is a no-op."""
    conn.execute(text("DELETE FROM library_operation_days WHERE op_date = :day"), {"day": day})
