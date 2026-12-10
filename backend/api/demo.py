"""Demo login and session (P-01, API_SPEC 3장), and the session dependencies the menu routers share.

The session cookie (Starlette `SessionMiddleware`, `backend/main.py`) holds only `student_id` and a random
`session_key`. The student is taken from the session alone, never from paths, queries or bodies (API_SPEC 1.3).
`session_owner` turns the session into the chat engine's `SessionOwner` (P-02).
"""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, StrictInt
from sqlalchemy import text

from backend.agent.conversation import SessionOwner
from backend.db.seed_data import SCENARIOS
from backend.services.contracts import ErrorCode, ServiceContext, ServiceError
from backend.services.demo_settings import create_service_context

STUDENT_ID = "student_id"
SESSION_KEY = "session_key"


# ---------------------------------------------------------------- dependencies for the menu routers

def current_student_id(request: Request) -> int:
    student_id = request.session.get(STUDENT_ID)
    if type(student_id) is not int or not request.session.get(SESSION_KEY):
        raise ServiceError({"code": ErrorCode.UNAUTHENTICATED, "message": "로그인이 필요합니다."})
    return student_id


def service_context(request: Request, student_id: int = Depends(current_student_id)) -> ServiceContext:
    """Built per request, so admin changes to `demo_date` and the seat check apply at once (API_SPEC 4.0)."""
    return create_service_context(student_id, root=request.app.state.root)


def session_owner(request: Request) -> SessionOwner:
    """The chat engine's owner for this login session (P-02). Raises UNAUTHENTICATED when logged out."""
    student_id = current_student_id(request)
    return SessionOwner(request.session[SESSION_KEY], student_id)


async def _end_session(request: Request) -> None:
    """Logout cleanup (API_SPEC 3장): the session's conversations are dropped and the student's PREPARED
    drafts become SUPERSEDED. Then the cookie is cleared."""
    session = request.session
    student_id, key = session.get(STUDENT_ID), session.get(SESSION_KEY)
    if type(student_id) is int and key:
        with request.app.state.engine.begin() as conn:
            conn.execute(text("UPDATE action_drafts SET status = 'SUPERSEDED', decided_at = CURRENT_TIMESTAMP"
                              " WHERE student_id = :student_id AND status = 'PREPARED'"),
                         {"student_id": student_id})
        conversations = getattr(request.app.state, "conversations", None)  # registered by the chat API (P-02)
        if conversations is not None:
            await conversations.invalidate("session", SessionOwner(key, student_id))
    session.clear()


# ---------------------------------------------------------------- routes

router = APIRouter(prefix="/api/demo", tags=["demo"])


class LoginBody(BaseModel):
    student_id: StrictInt


@router.get("/students")
def list_students(request: Request):
    with request.app.state.engine.connect() as conn:
        rows = conn.execute(text("SELECT student_id, name, department, academic_status FROM students"
                                 " ORDER BY student_id")).all()
    return {"students": [{"student_id": row.student_id, "name": row.name, "department": row.department,
                          "academic_status": row.academic_status, "scenario": SCENARIOS.get(row.student_id, "")}
                         for row in rows]}


@router.post("/login")
async def login(request: Request, body: LoginBody):
    with request.app.state.engine.connect() as conn:
        name = conn.execute(text("SELECT name FROM students WHERE student_id = :student_id"),
                            {"student_id": body.student_id}).scalar_one_or_none()
    if name is None:
        raise ServiceError({"code": ErrorCode.NOT_FOUND, "message": "해당 가상 학생을 찾을 수 없습니다.",
                            "details": {"student_id": body.student_id}})
    await _end_session(request)  # switching students ends the previous session the same way as logout
    request.session.update({STUDENT_ID: body.student_id, SESSION_KEY: secrets.token_urlsafe(32)})
    return {"student": {"student_id": body.student_id, "name": name}}


@router.post("/logout", status_code=204)
async def logout(request: Request):
    await _end_session(request)
    return Response(status_code=204)
