"""Bounded tool loop. Writes can only cross the approval preparation port."""
from __future__ import annotations

import asyncio
import copy
import json
import logging
from datetime import datetime
from pathlib import Path
from dataclasses import replace

from .llm_client import LLMRequest, LLMResult, LLMError
from .conversation import (
    BoundaryError, BatchFrame, CallSlot, CatalogSnapshot, ControlResult, Failure,
    PublicMessage, TurnFrame, TurnResult, ConversationView, ToolResult, ValidatedCall,
    ValidationFailure, check_owner, nonempty, json_copy,
    Held, PendingApproval, TrustedDecision, Rejected, PrepareCorrelation, ResumeReceipt,
    CleanupFailure, ClearResult, ResetResult,
    SAFE_CODES, TERMINAL,
)
from .conversations import ConversationStore
from .ports import ModelPort, ToolAccess, ContextProvider, ApprovalPort

NOTICES = {
    "busy": "이 대화의 요청을 처리 중입니다. 잠시 후 다시 시도해 주세요.",
    "limit": "한 번의 요청에서 처리할 수 있는 도구 호출 8회에 도달했습니다. 새 메시지로 이어 주세요.",
    "selection": "조회 대상이 여러 개입니다. 후보를 선택해 주세요.",
    "error": "처리를 완료하지 못했습니다. 확인된 결과와 승인 상태를 확인해 주세요.",
    "hold": "승인 카드의 버튼으로 결정해 주세요.",
    "invalid": "요청한 도구 또는 인자를 확인해 주세요.",
}

# log_dir을 넘기지 않은 엔진의 기록 위치. 서버는 root/logs를 직접 넘기고, 테스트는 이 값을 임시 폴더로 바꾼다.
DEFAULT_LOG_DIR = Path(__file__).resolve().parents[2] / "logs"


def _control(code=None, *, unknown=False):
    payload = {"error": {"message": NOTICES["error"] if code is None else NOTICES["invalid"]}}
    if code is not None:
        payload["error"]["code"] = code
    if unknown:
        payload["execution_state"] = "UNKNOWN"
    else:
        payload["executed"] = False
    if code == "AMBIGUOUS_ENTITY":
        payload["requires_user_selection"] = True
    return ControlResult(payload, code)


def _arguments(raw):
    def pairs(values):
        out = {}
        for key, value in values:
            if key in out:
                raise ValueError()
            out[key] = value
        return out
    def constant(value):
        raise ValueError()
    if not isinstance(raw, str):
        raise ValueError()
    value = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    if not isinstance(value, dict):
        raise ValueError()
    return json_copy(value)


class AgentEngine:
    def __init__(self, model: ModelPort, tools: ToolAccess, context: ContextProvider,
                 approval: ApprovalPort | None = None, *, store=None, log_dir=None):
        self.model, self.tools, self.context, self.approval = model, tools, context, approval
        self.store = store if store is not None else ConversationStore()

        self.log_dir = Path(log_dir) if log_dir is not None else DEFAULT_LOG_DIR

    def _audit(self, record, event, **fields):
        now = datetime.now().astimezone()
        entry = {"timestamp": now.isoformat(), "conversation_id": record.conversation_id,
                 "event": event, **fields}
        if record.active_turn:
            entry["turn_id"] = record.active_turn.turn_id
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            with (self.log_dir / f"agent-{now:%Y%m%d}.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            logging.getLogger(__name__).warning("Could not append agent audit event")

    async def _await(self, lease, operation):
        value = await operation
        self.store.current(lease)
        return value

    def _emit(self, lease, message):
        self.store.current(lease).display_messages.append(copy.deepcopy(message))

    def _finish(self, lease, start, kind, *, failure=None, action=None):
        record = self.store.current(lease)
        pending = bool(record.active_turn and record.active_turn.pending)
        if record.active_turn and not pending:
            record.active_turn.phase = "CLOSED"
            record.active_turn = None
        applied = [r for r in record.receipts.values() if r.phase == "APPLIED"]
        if action is None and applied and applied[-1].result:
            action = applied[-1].result.action
        answer = TurnResult(record.conversation_id, kind, tuple(record.display_messages[start:]), pending, action, failure)
        for receipt in applied:
            receipt.phase, receipt.result = "FINISHED", copy.deepcopy(answer)
        return answer

    def _stop(self, lease, start, *, failure=None, notice="error", text=None):
        record = self.store.current(lease)
        self._audit(record, "error", origin=failure.origin if failure else "engine",
                    code=failure.code if failure else ("TOOL_LOOP_LIMIT" if notice == "limit" else None))
        turn = record.active_turn
        if turn and turn.batch and not turn.pending:
            for slot in turn.batch.slots:
                if slot.phase != "RESOLVED":
                    unknown = slot.execution_state in {"STARTED", "UNKNOWN"}
                    slot.execution_state = "UNKNOWN" if unknown else "NOT_STARTED"
                    slot.result, slot.phase = _control(unknown=unknown), "RESOLVED"
            self._flush(lease)
        self._emit(lease, PublicMessage("notice", NOTICES[notice] if text is None else text))
        return self._finish(lease, start, "stopped", failure=failure)

    def _audit_result(self, record, slot):
        self._audit(record, "tool_result", ordinal=slot.ordinal, execution=slot.execution_state,
                    code=slot.result.code if slot.result.code in SAFE_CODES else None)

    def _flush(self, lease):
        record = self.store.current(lease)
        turn, batch = record.active_turn, record.active_turn.batch
        if batch.flushed:
            return
        if any(s.phase != "RESOLVED" or s.result is None for s in batch.slots):
            raise BoundaryError("INVALID_PARAMETER")
        for slot in batch.slots:
            # Successful read dispatches are already logged before a possible approval hold.
            if not (slot.descriptor and not slot.descriptor.requires_approval and slot.execution_state == "FINISHED"):
                self._audit_result(record, slot)
            record.raw_items.append({"type": "function_call_output", "call_id": slot.call_id,
                "name": slot.name, "namespace": slot.namespace,
                "output": json.dumps(slot.result.payload, ensure_ascii=False, allow_nan=False)})
        batch.flushed = True
        turn.checkpoint = len(record.raw_items)

    async def submit(self, owner, message, conversation_id=None):
        check_owner(owner)
        if not nonempty(message):
            raise BoundaryError("INVALID_PARAMETER")
        cid, lease = await self.store.admit(owner, conversation_id)
        if lease is None:
            snapshot, _ = await self.store.snapshot(owner, cid)
            return TurnResult(cid, "busy", (PublicMessage("notice", NOTICES["busy"]),), self._awaiting(snapshot))
        start = len(self.store.current(lease).display_messages)
        try:
            record = self.store.current(lease)
            if record.active_turn and record.active_turn.pending:
                await self._supersede(lease, start)
                record = self.store.current(lease)
            record.raw_items.append({"role": "user", "content": message})
            record.display_messages.append(PublicMessage("user", message, "user"))
            start = len(record.display_messages)
            record.active_turn = TurnFrame(checkpoint=len(record.raw_items))
            catalog = await self._await(lease, self.tools.snapshot(owner))
            if not isinstance(catalog, CatalogSnapshot):
                raise BoundaryError("INVALID_PARAMETER")
            record.active_turn.catalog_snapshot = copy.deepcopy(catalog)
            return await self._drive(lease, start)
        except asyncio.CancelledError:
            if self.store.is_current(lease):
                self._stop(lease, start)
            raise
        except BoundaryError as exc:
            if exc.code == "NOT_FOUND":
                raise
            return self._stop(lease, start, failure=Failure("protocol", "INVALID_TOOL_CALL"))
        except LLMError as exc:
            return self._model_error(lease, start, exc)
        except Exception:
            return self._stop(lease, start, failure=Failure("dependency"))
        finally:
            await self.store.release(lease)

    def _model_error(self, lease, start, exc):
        return self._stop(lease, start, failure=Failure("model", exc.code, exc.retryable), text=exc.user_message)

    async def _batch(self, lease, output):
        record = self.store.current(lease)
        turn = record.active_turn
        items = json_copy(output)
        if not isinstance(items, list) or any(not isinstance(i, dict) for i in items):
            raise BoundaryError("INVALID_PARAMETER")
        calls = [(index, i) for index, i in enumerate(items) if i.get("type") == "function_call"]
        ids = [i.get("call_id") for _, i in calls]
        used = {i["call_id"] for i in record.raw_items if i.get("type") == "function_call"}
        if any(not nonempty(i) for i in ids) or len(set(ids)) != len(ids) or any(i in used for i in ids):
            raise BoundaryError("INVALID_PARAMETER")
        batch = BatchFrame(items)
        turn.batch = batch
        record.raw_items.extend(copy.deepcopy(items))
        first_write = None
        for index, item in calls:
            turn.observed_calls += 1
            ordinal = turn.observed_calls
            descriptor = turn.catalog_snapshot.find(item.get("namespace"), item.get("name"))
            slot = CallSlot(index, item["call_id"], item.get("namespace"), item.get("name"),
                            item.get("arguments"), ordinal, descriptor)
            batch.slots.append(slot)
            self._audit(record, "tool_call", ordinal=ordinal, tool=descriptor.name if descriptor else None)
            if descriptor and descriptor.requires_approval and first_write is None:
                first_write = slot.call_id
            code = None
            if ordinal > 8:
                turn.limit_pending, code = True, "TOOL_LOOP_LIMIT"
            else:
                turn.reserved_calls += 1
                if descriptor is None:
                    code = "INVALID_TOOL_CALL"
                elif descriptor.requires_approval and slot.call_id != first_write:
                    code = "ONE_APPROVAL_AT_A_TIME"
            if code:
                slot.phase, slot.result = "RESOLVED", _control(code)
        for slot in batch.slots:
            if slot.phase == "RESOLVED":
                continue
            try:
                arguments = _arguments(slot.arguments_raw)
            except (ValueError, TypeError, BoundaryError):
                slot.phase, slot.result = "RESOLVED", _control("INVALID_TOOL_CALL")
                continue
            validated = await self._await(lease, self.tools.validate(slot.descriptor, arguments, record.owner))
            if isinstance(validated, ValidationFailure):
                slot.phase, slot.result = "RESOLVED", _control("INVALID_TOOL_CALL")
            elif not isinstance(validated, ValidatedCall) or validated.descriptor != slot.descriptor:
                raise BoundaryError("INVALID_PARAMETER")
            else:
                slot.validated = copy.deepcopy(validated)
        return batch

    async def _drive(self, lease, start, *, action=None):
        question_only = False
        while True:
            record = self.store.current(lease)
            turn = record.active_turn
            context = await self._await(lease, self.context.current(record.owner))
            choice = "none" if question_only or turn.reserved_calls >= 8 else "auto"
            request = LLMRequest(context.instructions(), copy.deepcopy(record.raw_items),
                                 turn.catalog_snapshot.schemas, choice)
            try:
                response = await self._await(lease, self.model.complete(request))
            except LLMError as exc:
                self.store.current(lease)
                if (not exc.retryable or exc.stream_started
                        or exc.code not in {"LLM_TIMEOUT", "LLM_UNAVAILABLE"}):
                    raise
                self._audit(record, "model_retry", code=exc.code)
                response = await self._await(lease, self.model.complete(request))
            if not isinstance(response, LLMResult):
                raise BoundaryError("INVALID_PARAMETER")
            batch = await self._batch(lease, response.output_items)
            if not batch.slots:
                if response.output_text.strip():
                    text = response.output_text
                    for item in record.raw_items:
                        private = item.get("encrypted_content")
                        if isinstance(private, str) and private:
                            text = text.replace(private, "[비공개 항목]")
                    self._emit(lease, PublicMessage("text", text, "assistant"))
                    turn.checkpoint = len(record.raw_items)
                    return self._finish(lease, start, "needs_input" if question_only else "completed", action=action)
                return self._stop(lease, start, failure=Failure("protocol"))
            if question_only or choice == "none":
                for slot in batch.slots:
                    if slot.phase != "RESOLVED":
                        slot.phase = "RESOLVED"
                        slot.result = _control("AMBIGUOUS_ENTITY" if question_only else "TOOL_LOOP_LIMIT")
                self._flush(lease)
                if turn.limit_pending or not question_only:
                    return self._stop(lease, start, notice="limit")
                self._emit(lease, PublicMessage("notice", NOTICES["selection"]))
                return self._finish(lease, start, "needs_input", action=action)
            ambiguous = False
            for slot in batch.slots:
                if slot.phase == "RESOLVED" or slot.descriptor.requires_approval:
                    continue
                self.store.current(lease)
                slot.execution_state = "STARTED"
                value = await self._await(lease, self.tools.execute_read(copy.deepcopy(slot.validated), record.owner))
                if not isinstance(value, ToolResult):
                    raise BoundaryError("INVALID_PARAMETER")
                slot.result, slot.phase, slot.execution_state = copy.deepcopy(value), "RESOLVED", "FINISHED"
                self._audit_result(record, slot)
                if slot.descriptor.activity_label:
                    self._emit(lease, PublicMessage("tool_activity", tool=slot.name, label=slot.descriptor.activity_label))
                if value.code == "AMBIGUOUS_ENTITY":
                    ambiguous = True
                    for remaining in batch.slots:
                        if remaining.phase != "RESOLVED":
                            remaining.phase, remaining.result = "RESOLVED", _control("AMBIGUOUS_ENTITY")
                    break
            if ambiguous:
                self._flush(lease)
                if turn.limit_pending:
                    return self._stop(lease, start, notice="limit")
                turn.phase, question_only = "QUESTION_ONLY", True
                continue
            for slot in batch.slots:
                if slot.phase != "RESOLVED":
                    held = await self._prepare(lease, slot)
                    if held:
                        self._emit(lease, PublicMessage("approval_card", card=held.card))
                        self._emit(lease, PublicMessage("notice", NOTICES["hold"]))
                        if turn.limit_pending:
                            self._emit(lease, PublicMessage("notice", NOTICES["limit"]))
                        return self._finish(lease, start, "awaiting_approval", action=action)
            self._flush(lease)
            if turn.limit_pending:
                return self._stop(lease, start, notice="limit")

    @staticmethod
    def _matches(value, reference):
        return all(getattr(value, key, None) == getattr(reference, key)
                   for key in ("owner", "conversation_id", "turn_id", "call_id", "action_id"))

    async def _cleanup_ref(self, ref):
        if self.approval is None:
            return CleanupFailure(ref)
        try:
            value = await self.approval.supersede(ref.owner, ref.conversation_id, ref.call_id, ref.action_id)
            if (not isinstance(value, TrustedDecision) or value.owner != ref.owner
                    or value.conversation_id != ref.conversation_id or value.call_id != ref.call_id
                    or ref.action_id is not None and value.action_id != ref.action_id):
                return CleanupFailure(ref)
            return None
        except Exception as exc:
            return CleanupFailure(ref, exc.code if isinstance(exc, LLMError) else None)

    async def _prepare(self, lease, slot):
        record = self.store.current(lease)
        turn = record.active_turn
        if self.approval is None:
            raise RuntimeError()
        ref = PrepareCorrelation(record.owner, record.conversation_id, slot.call_id)
        record.inflight_prepares.add(ref)
        slot.execution_state = "STARTED"
        try:
            held = await self.approval.prepare(record.owner, record.conversation_id, turn.turn_id,
                copy.deepcopy(turn.batch.output_items[slot.output_index]), copy.deepcopy(slot.validated))
            if not self.store.is_current(lease):
                await self._cleanup_ref(ref)
                raise BoundaryError("NOT_FOUND")
            if isinstance(held, Rejected) and isinstance(held.tool_result, ToolResult):
                slot.result, slot.phase, slot.execution_state = copy.deepcopy(held.tool_result), "RESOLVED", "FINISHED"
                record.inflight_prepares.discard(ref)
                return None
            if (not isinstance(held, Held) or held.owner != record.owner
                    or held.conversation_id != record.conversation_id or held.turn_id != turn.turn_id
                    or held.call_id != slot.call_id or held.card.get("action_id") != held.action_id
                    or held.card.get("status") != "PREPARED"):
                raise BoundaryError("INVALID_PARAMETER")
            pending = PendingApproval(held.owner, held.conversation_id, held.turn_id, held.call_id,
                                      held.action_id, held.card, turn.reserved_calls)
            turn.pending, turn.phase, slot.phase = pending, "WAITING_APPROVAL", "HELD"
            record.inflight_prepares.discard(ref)
            self._audit(record, "approval", ordinal=slot.ordinal, status="PREPARED")
            return pending
        except BaseException:
            if self.store.is_current(lease) and ref in record.inflight_prepares:
                failure = await self._cleanup_ref(ref)
                if failure is None:
                    record.inflight_prepares.discard(ref)
            raise

    def _apply(self, lease, decision):
        record = self.store.current(lease)
        turn = record.active_turn
        pending = turn.pending
        if not isinstance(decision, TrustedDecision) or not self._matches(decision, pending):
            raise BoundaryError("INVALID_PARAMETER")
        slot = next(s for s in turn.batch.slots if s.call_id == pending.call_id)
        key = (record.conversation_id, record.generation, pending.action_id, pending.call_id)
        if key in record.receipts:
            raise BoundaryError("INVALID_PARAMETER")
        slot.result, slot.phase, slot.execution_state = copy.deepcopy(decision.tool_result), "RESOLVED", "FINISHED"
        self._audit(record, "approval", ordinal=slot.ordinal, status=decision.status)
        record.receipts[key] = ResumeReceipt(key, result=TurnResult(record.conversation_id, "stopped", action=decision.action))
        turn.pending, turn.phase = None, "RUNNING"
        self._flush(lease)

    async def _supersede(self, lease, start):
        record = self.store.current(lease)
        pending = record.active_turn.pending
        if self.approval is None:
            raise RuntimeError()
        decision = await self._await(lease, self.approval.supersede(record.owner, record.conversation_id,
                                                                  pending.call_id, pending.action_id))
        self._apply(lease, decision)
        await self._refresh_cards(lease)
        self._finish(lease, start, "stopped", action=decision.action)

    async def resume(self, owner, conversation_id, action_id, *, confirm=None):
        check_owner(owner)
        if not nonempty(conversation_id) or not nonempty(action_id):
            raise BoundaryError("INVALID_PARAMETER")
        cid, lease = await self.store.admit(owner, conversation_id)
        if lease is None:
            snapshot, _ = await self.store.snapshot(owner, cid)
            return TurnResult(cid, "busy", (PublicMessage("notice", NOTICES["busy"]),), self._awaiting(snapshot))
        start = len(self.store.current(lease).display_messages)
        try:
            record = self.store.current(lease)
            receipt = next((r for k, r in record.receipts.items() if k[2] == action_id), None)
            if receipt:
                if receipt.phase != "FINISHED" or receipt.result is None:
                    return self._stop(lease, start, failure=Failure("protocol"))
                return await self._cached(lease, receipt.result)
            pending = record.active_turn.pending if record.active_turn else None
            if pending is None or pending.action_id != action_id:
                raise BoundaryError("NOT_FOUND")
            if self.approval is None:
                raise RuntimeError()
            operation = (self.approval.resolve(owner, cid, action_id) if confirm is None else
                         self.approval.decide(owner, cid, action_id, confirm=confirm))
            decision = await self._await(lease, operation)
            if isinstance(decision, Held):
                if not self._matches(decision, pending):
                    raise BoundaryError("INVALID_PARAMETER")
                await self._refresh_cards(lease)
                self._emit(lease, PublicMessage("notice", NOTICES["hold"]))
                return self._finish(lease, start, "awaiting_approval")
            self._apply(lease, decision)
            await self._refresh_cards(lease)
            if record.active_turn.limit_pending:
                self._emit(lease, PublicMessage("notice", NOTICES["limit"]))
                return self._finish(lease, start, "stopped", action=decision.action)
            return await self._drive(lease, start, action=decision.action)
        except asyncio.CancelledError:
            if self.store.is_current(lease):
                self._stop(lease, start)
            raise
        except BoundaryError as exc:
            if exc.code == "NOT_FOUND":
                raise
            return self._stop(lease, start, failure=Failure("protocol", "INVALID_TOOL_CALL"))
        except LLMError as exc:
            return self._model_error(lease, start, exc)
        except Exception:
            return self._stop(lease, start, failure=Failure("dependency"))
        finally:
            await self.store.release(lease)

    async def _refresh_cards(self, lease):
        record = self.store.current(lease)
        cards = [m.card for m in record.display_messages if m.type == "approval_card"]
        for card in cards:
            if self.approval is None or not nonempty(card.get("action_id")):
                raise BoundaryError("INVALID_PARAMETER")
            fresh = await self._await(lease, self.approval.presentation(record.owner, record.conversation_id,
                                                                       card["action_id"]))
            if (not isinstance(fresh, dict) or fresh.get("action_id") != card["action_id"]
                    or fresh.get("status") not in TERMINAL | {"PREPARED"}):
                raise BoundaryError("INVALID_PARAMETER")
            fresh = json_copy(fresh)
            record = self.store.current(lease)
            for index, existing in enumerate(record.display_messages):
                if existing.card and existing.card.get("action_id") == card["action_id"]:
                    # A concurrent reader must not roll a terminal presentation back to PREPARED.
                    if existing.card.get("status") != "PREPARED" and fresh.get("status") == "PREPARED":
                        continue
                    record.display_messages[index] = PublicMessage("approval_card", card=fresh)

    def _awaiting(self, record):
        pending = record.active_turn.pending if record.active_turn else None
        if pending is None:
            return False
        card = next((m.card for m in reversed(record.display_messages)
                     if m.card and m.card.get("action_id") == pending.action_id), None)
        return card is not None and card.get("status") == "PREPARED"

    async def _cached(self, lease, cached):
        await self._refresh_cards(lease)
        record = self.store.current(lease)
        cards = {m.card["action_id"]: m for m in record.display_messages if m.card}
        messages = [cards.get(m.card.get("action_id"), m) if m.card else m for m in cached.messages]
        awaiting = self._awaiting(record)
        if awaiting:
            current = record.active_turn.pending.action_id
            if not any(m.card and m.card.get("action_id") == current for m in messages):
                messages.append(cards[current])
        kind = "awaiting_approval" if awaiting else "stopped" if cached.kind == "awaiting_approval" else cached.kind
        return replace(cached, kind=kind, messages=tuple(messages), awaiting_approval=awaiting)

    async def view(self, owner, conversation_id):
        _, lease = await self.store.snapshot(owner, conversation_id)
        try:
            await self._refresh_cards(lease)
        except BoundaryError as exc:
            if exc.code == "NOT_FOUND":
                raise
            return self._failed_view(lease)
        except Exception:
            return self._failed_view(lease)
        record = self.store.current(lease)
        return ConversationView(conversation_id, tuple(copy.deepcopy(record.display_messages)), self._awaiting(record))

    def _failed_view(self, lease):
        record = self.store.current(lease)
        messages = [m for m in record.display_messages if m.type != "approval_card"]
        messages.append(PublicMessage("notice", NOTICES["error"]))
        return ConversationView(record.conversation_id, tuple(messages), False, Failure("dependency"))

    async def _clear(self, scope, owner=None, conversation_id=None):
        plan = await self.store.invalidate(scope, owner, conversation_id)
        failures = []
        for ref in plan.correlations:
            failure = await self._cleanup_ref(ref)
            if failure is not None:
                failures.append(failure)
        cls = ResetResult if scope == "runtime" else ClearResult
        return cls(scope, True, plan.invalidated_count, "incomplete" if failures else "complete", tuple(failures))

    async def clear_conversation(self, owner, conversation_id):
        return await self._clear("conversation", owner, conversation_id)

    async def clear_session(self, owner):
        return await self._clear("session", owner)

    async def reset_runtime(self):
        # This is an internal composition-root/startup hook, never a public endpoint.
        return await self._clear("runtime")


def create_service_agent(model, engine, root, *, resolver=None, retriever=None):
    """Compose the service-backed engine for the chat layer."""
    from .approval_gate import ApprovalGate
    from .runtime_context import ServiceContextProvider
    from .tool_registry import service_tool_registry

    tools = service_tool_registry(engine, root, resolver=resolver, retriever=retriever)
    return AgentEngine(model, tools, ServiceContextProvider(engine, root),
                       ApprovalGate(engine, root), log_dir=root / "logs")
