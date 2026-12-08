"""Reading rooms and seat map for the menu (P-01, API_SPEC 4장·4.7). Login required.

The REST query names `window` / `outlet` map to the service's `want_window` / `want_outlet` here
(API_SPEC 4.0 계층 경계).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from backend.api.demo import service_context
from backend.services import seats
from backend.services.contracts import ServiceContext

router = APIRouter(prefix="/api/study-rooms", tags=["study-rooms"])


@router.get("")
def list_rooms(request: Request, ctx: ServiceContext = Depends(service_context)):
    with request.app.state.engine.connect() as conn:
        return {"rooms": seats.list_rooms(conn, ctx)}


@router.get("/{room_id}/seats")
def list_seats(request: Request, room_id: int, window: bool = False, outlet: bool = False,
               available_only: bool = False, ctx: ServiceContext = Depends(service_context)):
    with request.app.state.engine.connect() as conn:
        return seats.list_seats(conn, ctx, room_id, want_window=window, want_outlet=outlet,
                                available_only=available_only)
