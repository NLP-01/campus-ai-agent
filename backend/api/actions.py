"""Approval card status and trusted button decisions."""
import json

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from backend.agent.approval_gate import _card
from backend.agent.conversation import BoundaryError, SessionOwner
from backend.services.contracts import ServiceError
from .chat import ChatResponse, public_turn
from .demo import session_owner

router = APIRouter(prefix="/api/actions", tags=["actions"])


class ActionState(BaseModel):
    action_id: str
    status: str
    card: dict
    result: dict | None
    error_code: str | None


class DecisionResponse(ChatResponse):
    action: dict
    invalidate: list[str]


@router.get("/{action_id}", response_model=ActionState)
async def status(action_id: str, request: Request, owner: SessionOwner = Depends(session_owner)):
    row = request.app.state.agent.approval.lookup(owner, action_id)
    return {"action_id": action_id, "status": row.status, "card": _card(row),
            "result": json.loads(row.payload_json).get("result") if row.status == "CONFIRMED" else None,
            "error_code": row.error_code}


def _check_button(status, confirm):
    if status == "EXPIRED":
        raise ServiceError({"code": "DRAFT_EXPIRED", "message": "승인 시간이 만료됐습니다."})
    if status == "SUPERSEDED" or (status == "CANCELLED" and confirm) or (status == "CONFIRMED" and not confirm):
        raise ServiceError({"code": "DRAFT_NOT_PENDING", "message": "이미 처리된 승인 요청입니다."})


async def _button(agent, owner, action_id, confirm):
    row = agent.approval.lookup(owner, action_id)
    _check_button(row.status, confirm)
    if row.status in ("CONFIRMED", "FAILED", "CANCELLED"):
        # A replay may arrive after the conversation was cleared or the server restarted.
        action = {"action_id": action_id, "status": row.status}
        if row.status == "CONFIRMED":
            action["result"] = json.loads(row.payload_json)["result"]
        elif row.status == "FAILED":
            action["error_code"] = row.error_code
        response = {"conversation_id": row.conversation_id, "messages": [], "awaiting_approval": False}
        try:
            snapshot, _ = await agent.store.snapshot(owner, row.conversation_id)
        except BoundaryError as exc:
            if exc.code != "NOT_FOUND":
                raise
        else:
            if any(key[2] == action_id and receipt.phase == "FINISHED" for key, receipt in snapshot.receipts.items()):
                cached = await agent.resume(owner, row.conversation_id, action_id)
                if cached.kind != "busy":
                    response = public_turn(cached)
    else:
        turn = await agent.resume(owner, row.conversation_id, action_id, confirm=confirm)
        response = public_turn(turn)
        action = turn.action
        if action is None:
            raise ServiceError({"code": "DRAFT_NOT_PENDING", "message": "승인 결과를 확인해 주세요."})
        _check_button(action["status"], confirm)
    invalidated = []
    if action["status"] == "CONFIRMED":
        domain = "seats" if "SEAT" in row.action_type else "scholarships" if "SCHOLARSHIP" in row.action_type else "academic"
        invalidated = ["dashboard", domain, "applications"]
    return {**response, "action": action, "invalidate": invalidated}


@router.post("/{action_id}/confirm", response_model=DecisionResponse)
async def confirm(action_id: str, request: Request, owner: SessionOwner = Depends(session_owner)):
    return await _button(request.app.state.agent, owner, action_id, True)


@router.post("/{action_id}/decline", response_model=DecisionResponse)
async def decline(action_id: str, request: Request, owner: SessionOwner = Depends(session_owner)):
    return await _button(request.app.state.agent, owner, action_id, False)
