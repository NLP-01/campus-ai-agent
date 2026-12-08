"""Mock approval and admin API (P-03, API_SPEC 7장). Local demo only.

Every endpoint needs the `X-Admin-Token` header equal to `ADMIN_TOKEN` (process environment before `.env`).
An unset or empty `ADMIN_TOKEN` refuses every request, so the panel cannot be opened by accident.
"""
from __future__ import annotations

import hmac
import os
from datetime import date

from dotenv import dotenv_values
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, StrictBool

from backend.db.seed import reset_database
from backend.services import applications, seats
from backend.services.contracts import ErrorCode, ServiceError
from backend.services.demo_settings import load_settings, reset_settings, update_settings


def _admin_token(request: Request) -> str | None:
    root = request.app.state.root
    return {**dotenv_values(root / ".env"), **os.environ}.get("ADMIN_TOKEN") or None


def require_admin(request: Request, x_admin_token: str | None = Header(default=None)) -> None:
    expected = _admin_token(request)
    if expected is None or x_admin_token is None or not hmac.compare_digest(x_admin_token.encode(), expected.encode()):
        raise ServiceError({"code": ErrorCode.FORBIDDEN, "message": "관리자 토큰이 없거나 올바르지 않습니다."})


router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def _parse_date(value: str, field: str) -> date:
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:  # fromisoformat also accepts forms such as 20261116
            raise ValueError
    except ValueError:
        raise ServiceError({"code": ErrorCode.INVALID_PARAMETER, "message": f"{field}는 YYYY-MM-DD 형식이어야 합니다.",
                            "details": {field: value}}) from None
    return parsed


# ---------------------------------------------------------------- request bodies

class DecideBody(BaseModel):
    decision: str


class DemoDateBody(BaseModel):
    demo_date: str


class SeatHoursCheckBody(BaseModel):
    enabled: StrictBool


class LibraryDayBody(BaseModel):
    mode: str
    note: str | None = None


# ---------------------------------------------------------------- leave/return approvals

@router.get("/applications")
def list_applications(request: Request, status: str | None = None):
    with request.app.state.engine.connect() as conn:
        return {"applications": applications.list_for_admin(conn, status or None)}


@router.post("/applications/{application_id}/decide")
def decide_application(request: Request, application_id: int, body: DecideBody):
    demo_date = load_settings(root=request.app.state.root).demo_date
    with request.app.state.engine.begin() as conn:
        return applications.decide(conn, application_id, body.decision, demo_date)


# ---------------------------------------------------------------- demo_date

@router.get("/demo-date")
def get_demo_date(request: Request):
    return {"demo_date": load_settings(root=request.app.state.root).demo_date.isoformat()}


@router.post("/demo-date")
def set_demo_date(request: Request, body: DemoDateBody):
    """Store the new date and apply term transitions in one step: if either fails, neither is kept."""
    demo_date = _parse_date(body.demo_date, "demo_date")
    with request.app.state.engine.begin() as conn:
        transitions = applications.apply_term_transitions(conn, demo_date)
        update_settings(demo_date=demo_date, root=request.app.state.root)
    return {"demo_date": demo_date.isoformat(), "transitions": transitions}


# ---------------------------------------------------------------- reading-room operation

@router.get("/seat-hours-check")
def get_seat_hours_check(request: Request):
    return {"enabled": load_settings(root=request.app.state.root).seat_operation_check}


@router.post("/seat-hours-check")
def set_seat_hours_check(request: Request, body: SeatHoursCheckBody):
    return {"enabled": update_settings(seat_operation_check=body.enabled,
                                       root=request.app.state.root).seat_operation_check}


@router.get("/library-days")
def list_library_days(request: Request, date_from: str | None = Query(default=None, alias="from"),
                      date_to: str | None = Query(default=None, alias="to")):
    """Registered exceptions only. An empty `from=`/`to=` means no bound on that side."""
    date_from, date_to = date_from or None, date_to or None
    if date_from is not None:
        _parse_date(date_from, "from")
    if date_to is not None:
        _parse_date(date_to, "to")
    if date_from is not None and date_to is not None and date_from > date_to:
        raise ServiceError({"code": ErrorCode.INVALID_PARAMETER, "message": "from은 to보다 늦을 수 없습니다.",
                            "details": {"from": date_from, "to": date_to}})
    with request.app.state.engine.connect() as conn:
        return {"days": seats.list_operation_days(conn, date_from, date_to)}


@router.put("/library-days/{day}")
def put_library_day(request: Request, day: str, body: LibraryDayBody):
    _parse_date(day, "date")
    with request.app.state.engine.begin() as conn:
        return seats.set_operation_day(conn, day, body.mode, body.note)


@router.delete("/library-days/{day}", status_code=204)
def delete_library_day(request: Request, day: str):
    _parse_date(day, "date")
    with request.app.state.engine.begin() as conn:
        seats.delete_operation_day(conn, day)
    return Response(status_code=204)


# ---------------------------------------------------------------- reset

@router.post("/reset")
async def reset(request: Request):
    """Rebuild the DB from the seed, restore the default settings, clear conversation memory and logs."""
    state = request.app.state
    state.engine.dispose()  # pooled connections still point at the old file
    reset_database(state.db_path)
    settings = reset_settings(root=state.root)
    conversations = getattr(state, "conversations", None)  # registered by the chat API (P-02)
    if conversations is not None:
        await conversations.invalidate("runtime")
    for log in (state.root / "logs").glob("agent-*.jsonl"):
        log.unlink(missing_ok=True)
    return {"demo_date": settings.demo_date.isoformat(), "seat_operation_check": settings.seat_operation_check}
