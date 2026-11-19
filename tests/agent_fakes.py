"""Deterministic, fictional boundary providers for the agent tests."""
import copy
import asyncio
from collections import deque

GRADES = {"source": "DEMO_ASSUMPTION", "is_mock": True, "gpa": "3.77"}
CANDIDATES = {"error": {"code": "AMBIGUOUS_ENTITY"}, "candidates": [1, 2]}
CARD = {"title": "가상 좌석 발급", "status": "PREPARED", "fields": []}


def call(call_id="call_1", name="get_my_grades", arguments="{}", namespace="campus"):
    return {"type": "function_call", "id": "item_" + call_id,
            "call_id": call_id, "name": name, "arguments": arguments, "namespace": namespace}


def message(text="조회 결과를 확인했습니다."):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


def result(*items):
    from backend.agent.llm_client import LLMResult, ToolCall
    raw = copy.deepcopy(list(items))
    calls = [ToolCall(i.get("call_id"), i.get("name"), i.get("arguments"), i.get("namespace"))
             for i in raw if i.get("type") == "function_call"]
    text = "".join(p["text"] for i in raw if i.get("type") == "message"
                   for p in i.get("content", []) if p.get("type") == "output_text")
    return LLMResult("response_fake", raw, text, calls)


class Gate:
    def __init__(self):
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def wait(self):
        self.entered.set()
        await self.release.wait()


class FakeModel:
    def __init__(self, *replies):
        self.replies = deque(replies)
        self.requests = []
        self.gate = None

    async def complete(self, request):
        self.requests.append(copy.deepcopy(request))
        if self.gate:
            await self.gate.wait()
        reply = self.replies.popleft()
        if isinstance(reply, BaseException):
            raise reply
        return copy.deepcopy(reply)


class FakeContext:
    def __init__(self):
        self.date = "2026-11-19"
        self.term = "2026-2"
        self.next_term = "2027-1"
        self.owners = []

    async def current(self, owner):
        from backend.agent.conversation import RuntimeContext
        self.owners.append(owner)
        return RuntimeContext("가상 도구 결과만 설명한다.", self.date, self.term, self.next_term)


class FakeTools:
    def __init__(self, events=None):
        self.events = events if events is not None else []
        self.reads = []
        self.validations = []
        self.snapshots = 0
        self.responses = deque()
        self.gate = None

    async def snapshot(self, owner):
        from backend.agent.conversation import CatalogSnapshot, ToolDescriptor
        self.snapshots += 1
        names = ["get_my_grades", "get_my_attendance", "get_available_seats", "assign_seat", "release_seat"]
        descriptors = [ToolDescriptor(n, n in {"assign_seat", "release_seat"}, lambda a: a,
                                      activity_label="가상 조회") for n in names]
        schemas = [{"type": "function", "name": n, "parameters": {"type": "object",
                    "properties": {}, "additionalProperties": True}} for n in names]
        return CatalogSnapshot(schemas, descriptors)

    async def validate(self, descriptor, arguments, owner):
        from backend.agent.conversation import ValidatedCall, ValidationFailure
        self.validations.append((descriptor.name, copy.deepcopy(arguments), owner))
        if arguments.get("invalid"):
            return ValidationFailure()
        return ValidatedCall(descriptor, descriptor.validator(arguments))

    async def execute_read(self, validated_call, owner):
        from backend.agent.conversation import ToolResult
        assert not validated_call.descriptor.requires_approval
        self.reads.append((validated_call.descriptor.name, owner))
        self.events.append("read:" + validated_call.descriptor.name)
        if self.gate:
            await self.gate.wait()
        value = self.responses.popleft() if self.responses else ToolResult(GRADES)
        if isinstance(value, BaseException):
            raise value
        return value


class FakeApproval:
    def __init__(self, events=None):
        self.events = events if events is not None else []
        self.prepares = []
        self.resolves = []
        self.cleanups = []
        self.records = {}
        self.preparing = {}
        self.fenced = set()
        self.gate = None
        self.reject = None
        self.fail_cleanup = set()
        self.fail_presentation = False
        self.supersede_reply = None

    async def prepare(self, owner, conversation_id, turn_id, raw_call, validated_call):
        from backend.agent.conversation import Held, Rejected, ToolResult
        self.prepares.append(copy.deepcopy(raw_call))
        self.events.append("prepare:" + raw_call["name"])
        key = (conversation_id, raw_call["call_id"])
        held = Held(owner, conversation_id, turn_id, raw_call["call_id"],
                    "a_" + raw_call["call_id"], {**copy.deepcopy(CARD), "action_id": "a_" + raw_call["call_id"]})
        self.preparing[key] = held
        if self.gate:
            await self.gate.wait()
        if key in self.fenced:
            return Rejected(ToolResult({"error": {"code": "USER_SUPERSEDED"}}, "USER_SUPERSEDED"))
        if self.reject:
            return Rejected(self.reject)
        for old in self.records.values():
            if isinstance(old, Held) and old.owner.student_id == owner.student_id:
                return Rejected(ToolResult({"error": {"code": "ONE_APPROVAL_AT_A_TIME"}}, "ONE_APPROVAL_AT_A_TIME"))
        self.records[held.action_id] = held
        return held

    def decide(self, action_id, status="CONFIRMED"):
        from backend.agent.conversation import TrustedDecision, ToolResult
        old = self.records[action_id]
        codes = {"CONFIRMED": "SUCCESS", "CANCELLED": "USER_DECLINED", "EXPIRED": "EXPIRED",
                 "SUPERSEDED": "USER_SUPERSEDED", "FAILED": "FAILED"}
        code = codes[status]
        payload = {"status": code, "source": "DEMO_ASSUMPTION"}
        self.records[action_id] = TrustedDecision(old.owner, old.conversation_id, old.turn_id,
            old.call_id, old.action_id, status, ToolResult(payload, code), {"action_id": action_id, "status": status})
        return self.records[action_id]

    async def resolve(self, owner, conversation_id, action_id):
        self.resolves.append(action_id)
        return copy.deepcopy(self.records[action_id])

    async def supersede(self, owner, conversation_id, call_id, action_id=None):
        from backend.agent.conversation import Held, TrustedDecision, ToolResult
        key = (conversation_id, call_id)
        self.cleanups.append(key)
        if key in self.fail_cleanup:
            raise RuntimeError("FAKE-PRIVATE-EXCEPTION")
        if self.supersede_reply is not None:
            return self.supersede_reply
        self.fenced.add(key)
        old = self.records.get(action_id) or self.preparing.get(key)
        if old is None:
            old = Held(owner, conversation_id, "cleanup", call_id, action_id or "a_" + call_id, CARD)
        current = self.records.get(old.action_id)
        if isinstance(current, TrustedDecision):
            return copy.deepcopy(current)
        self.records[old.action_id] = old
        return copy.deepcopy(self.decide(old.action_id, "SUPERSEDED"))

    async def presentation(self, owner, conversation_id, action_id):
        from backend.agent.conversation import Held
        if self.fail_presentation:
            raise RuntimeError("FAKE-PRIVATE-EXCEPTION")
        value = self.records[action_id]
        return {**copy.deepcopy(CARD), "action_id": action_id,
                "status": "PREPARED" if isinstance(value, Held) else value.status}
