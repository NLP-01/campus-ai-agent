"""Session-scoped, non-streaming chat API."""
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.agent.conversation import SessionOwner
from backend.services.contracts import ServiceError
from .demo import session_owner

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1)
    conversation_id: str | None = None


class ChatResponse(BaseModel):
    conversation_id: str
    messages: list[dict]
    awaiting_approval: bool


def public_turn(turn):
    if getattr(turn, "kind", None) == "busy":
        raise ServiceError({"code": "DRAFT_NOT_PENDING", "message": "이 대화의 이전 요청을 처리하고 있습니다."})
    if turn.failure and turn.failure.origin == "model" and not getattr(turn, "action", None):
        code = "LLM_USAGE_LIMIT" if turn.failure.code == "LLM_USAGE_LIMIT" else "LLM_UNAVAILABLE"
        raise ServiceError({"code": code, "message": next((m.text for m in reversed(turn.messages) if m.text),
                                                        "모델 응답을 가져오지 못했습니다.")})
    return {"conversation_id": turn.conversation_id, "messages": [m.as_dict() for m in turn.messages],
            "awaiting_approval": turn.awaiting_approval}


@router.post("", response_model=ChatResponse)
async def send(body: ChatRequest, request: Request, owner: SessionOwner = Depends(session_owner)):
    return public_turn(await request.app.state.agent.submit(owner, body.message, body.conversation_id))


@router.get("/{conversation_id}", response_model=ChatResponse)
async def history(conversation_id: str, request: Request, owner: SessionOwner = Depends(session_owner)):
    return public_turn(await request.app.state.agent.view(owner, conversation_id))


@router.delete("/{conversation_id}", status_code=204)
async def clear(conversation_id: str, request: Request, owner: SessionOwner = Depends(session_owner)):
    await request.app.state.agent.clear_conversation(owner, conversation_id)
    return Response(status_code=204)
