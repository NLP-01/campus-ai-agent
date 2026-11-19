"""Async dependencies; the engine deliberately has no write executor."""
from typing import Protocol

from .llm_client import LLMRequest, LLMResult
from .conversation import (SessionOwner, RuntimeContext, CatalogSnapshot, ToolDescriptor,
                           ValidatedCall, ValidationFailure, ToolResult, Held, Rejected, TrustedDecision)


class ModelPort(Protocol):
    async def complete(self, request: LLMRequest) -> LLMResult: ...


class ContextProvider(Protocol):
    async def current(self, owner: SessionOwner) -> RuntimeContext: ...


class ToolAccess(Protocol):
    async def snapshot(self, owner: SessionOwner) -> CatalogSnapshot: ...
    async def validate(self, descriptor: ToolDescriptor, parsed_arguments: dict,
                       owner: SessionOwner) -> ValidatedCall | ValidationFailure: ...
    async def execute_read(self, validated_call: ValidatedCall, owner: SessionOwner) -> ToolResult: ...


class ApprovalPort(Protocol):
    async def prepare(self, owner, conversation_id, turn_id, call: dict,
                      validated_call: ValidatedCall) -> Held | Rejected: ...
    async def resolve(self, owner, conversation_id, action_id) -> Held | TrustedDecision: ...
    async def supersede(self, owner, conversation_id, call_id,
                        action_id=None) -> TrustedDecision: ...
    async def presentation(self, owner, conversation_id, action_id) -> dict: ...
