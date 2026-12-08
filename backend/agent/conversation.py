"""In-memory agent values. No database, authentication, or business decisions."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable
from uuid import uuid4

from .llm_client import MESSAGES

TERMINAL = frozenset({"CONFIRMED", "CANCELLED", "EXPIRED", "SUPERSEDED", "FAILED"})
SAFE_CODES = frozenset(MESSAGES) | frozenset({
    "UNAUTHENTICATED", "NOT_FOUND", "INVALID_PARAMETER", "INVALID_TOOL_CALL",
    "ONE_APPROVAL_AT_A_TIME", "TOOL_LOOP_LIMIT", "USER_SUPERSEDED", "USER_DECLINED",
    "AMBIGUOUS_ENTITY", "DRAFT_EXPIRED", "DRAFT_NOT_PENDING", "VERIFY_FAILED",
    "NOT_ELIGIBLE", "SEAT_TAKEN", "STUDENT_HAS_SEAT", "OUT_OF_PERIOD",
})


class BoundaryError(Exception):
    def __init__(self, code: str):
        self.code = code if code in {"UNAUTHENTICATED", "NOT_FOUND", "INVALID_PARAMETER"} else "INVALID_PARAMETER"
        super().__init__(self.code)


def require(condition):
    if not condition:
        raise BoundaryError("INVALID_PARAMETER")


def json_copy(value):
    try:
        json.dumps(value, allow_nan=False)
        return copy.deepcopy(value)
    except (ValueError, TypeError, RecursionError):
        raise BoundaryError("INVALID_PARAMETER") from None


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True)
class SessionOwner:
    session_key: str = field(repr=False)
    student_id: int

    def __post_init__(self):
        require(nonempty(self.session_key) and type(self.student_id) is int and self.student_id > 0)


def check_owner(owner):
    if not isinstance(owner, SessionOwner):
        raise BoundaryError("UNAUTHENTICATED")


@dataclass(frozen=True)
class RuntimeContext:
    base_instructions: str = field(repr=False)
    demo_date: str
    current_term_id: str | None  # None between terms (API_SPEC 4장 GET /api/terms)
    next_term_id: str | None  # None after the last seeded term starts

    def __post_init__(self):
        require(nonempty(self.base_instructions) and nonempty(self.demo_date))
        require(all(v is None or nonempty(v) for v in (self.current_term_id, self.next_term_id)))
        try:
            require(date.fromisoformat(self.demo_date).isoformat() == self.demo_date)
        except ValueError:
            raise BoundaryError("INVALID_PARAMETER") from None

    def instructions(self):
        runtime = json.dumps({"demo_date": self.demo_date, "current_term_id": self.current_term_id,
                              "next_term_id": self.next_term_id}, ensure_ascii=False)
        return self.base_instructions + "\n<server_runtime>\n" + runtime + "\n</server_runtime>"


@dataclass(frozen=True)
class ToolDescriptor:
    name: str
    requires_approval: bool
    validator: Callable = field(repr=False, compare=False)
    namespace: str = "campus"
    activity_label: str | None = None

    def __post_init__(self):
        require(nonempty(self.name) and self.namespace == "campus"
                and type(self.requires_approval) is bool and callable(self.validator)
                and (self.activity_label is None or nonempty(self.activity_label)))

    def __deepcopy__(self, memo):
        # Frozen metadata owns references, not a cloneable service instance.
        return self


@dataclass(frozen=True, init=False)
class CatalogSnapshot:
    _schemas: tuple = field(repr=False)
    _descriptors: tuple = field(repr=False)

    def __init__(self, schemas, descriptors):
        schemas = json_copy(list(schemas))
        descriptors = tuple(descriptors)
        require(all(isinstance(d, ToolDescriptor) for d in descriptors))
        names = [d.name for d in descriptors]
        require(len(names) == len(set(names))
                and len(schemas) == len(names)
                and all(isinstance(s, dict) and s.get("type") == "function" for s in schemas)
                and [s.get("name") for s in schemas] == names)
        object.__setattr__(self, "_schemas", tuple(schemas))
        object.__setattr__(self, "_descriptors", descriptors)

    @property
    def schemas(self):
        return copy.deepcopy(list(self._schemas))

    @property
    def descriptors(self):
        return self._descriptors

    def find(self, namespace, name):
        return next((d for d in self._descriptors if d.namespace == namespace and d.name == name), None)


@dataclass(frozen=True)
class ValidatedCall:
    descriptor: ToolDescriptor
    arguments: dict = field(repr=False)

    def __post_init__(self):
        require(isinstance(self.descriptor, ToolDescriptor) and isinstance(self.arguments, dict))
        object.__setattr__(self, "arguments", json_copy(self.arguments))


@dataclass(frozen=True)
class ValidationFailure:
    message: str = "요청 인자를 확인해 주세요."


@dataclass(frozen=True)
class ToolResult:
    payload: dict = field(repr=False)
    code: str | None = None

    def __post_init__(self):
        require(isinstance(self.payload, dict) and (self.code is None or nonempty(self.code)))
        object.__setattr__(self, "payload", json_copy(self.payload))


@dataclass(frozen=True)
class ControlResult(ToolResult):
    pass


@dataclass(frozen=True)
class PrepareCorrelation:
    owner: SessionOwner = field(repr=False)
    conversation_id: str
    call_id: str
    action_id: str | None = None

    def __post_init__(self):
        check_owner(self.owner)
        require(nonempty(self.conversation_id) and nonempty(self.call_id)
                and (self.action_id is None or nonempty(self.action_id)))


@dataclass(frozen=True)
class CleanupPlan:
    invalidated_count: int
    correlations: tuple[PrepareCorrelation, ...] = ()


@dataclass(frozen=True)
class CleanupFailure:
    correlation: PrepareCorrelation = field(repr=False)
    code: str | None = None

    def __post_init__(self):
        require(isinstance(self.correlation, PrepareCorrelation))
        object.__setattr__(self, "correlation", copy.deepcopy(self.correlation))
        if not isinstance(self.code, str) or self.code not in SAFE_CODES:
            object.__setattr__(self, "code", None)


def _check_clear(value, scopes):
    require(value.scope in scopes and value.memory_cleared is True
            and type(value.invalidated_count) is int and value.invalidated_count >= 0
            and value.cleanup_status in {"complete", "incomplete"})
    require(isinstance(value.cleanup_failures, (tuple, list)))
    failures = tuple(value.cleanup_failures)
    require(all(isinstance(f, CleanupFailure) for f in failures)
            and (value.cleanup_status == "complete") == (not failures))
    object.__setattr__(value, "cleanup_failures", copy.deepcopy(failures))


@dataclass(frozen=True)
class ClearResult:
    scope: str
    memory_cleared: bool
    invalidated_count: int
    cleanup_status: str
    cleanup_failures: tuple[CleanupFailure, ...] = field(default=(), repr=False)

    def __post_init__(self):
        _check_clear(self, {"conversation", "session"})


@dataclass(frozen=True)
class ResetResult(ClearResult):
    def __post_init__(self):
        _check_clear(self, {"runtime"})


@dataclass(frozen=True)
class Held:
    owner: SessionOwner = field(repr=False)
    conversation_id: str
    turn_id: str
    call_id: str
    action_id: str
    card: dict = field(repr=False)

    def __post_init__(self):
        check_owner(self.owner)
        require(all(nonempty(v) for v in (self.conversation_id, self.turn_id, self.call_id, self.action_id))
                and isinstance(self.card, dict))
        object.__setattr__(self, "card", json_copy(self.card))


@dataclass(frozen=True)
class PendingApproval(Held):
    reserved_calls: int = 0

    def __post_init__(self):
        super().__post_init__()
        require(type(self.reserved_calls) is int and 0 <= self.reserved_calls <= 8)


@dataclass(frozen=True)
class Rejected:
    tool_result: ToolResult


@dataclass(frozen=True)
class TrustedDecision:
    owner: SessionOwner = field(repr=False)
    conversation_id: str
    turn_id: str
    call_id: str
    action_id: str
    status: str
    tool_result: ToolResult = field(repr=False)
    action: dict = field(default_factory=dict, repr=False)

    def __post_init__(self):
        check_owner(self.owner)
        require(all(nonempty(v) for v in (self.conversation_id, self.turn_id, self.call_id, self.action_id))
                and self.status in TERMINAL and isinstance(self.tool_result, ToolResult))
        object.__setattr__(self, "tool_result", copy.deepcopy(self.tool_result))
        object.__setattr__(self, "action", json_copy(self.action))


@dataclass(frozen=True)
class PublicMessage:
    type: str
    text: str | None = None
    role: str | None = None
    tool: str | None = None
    label: str | None = None
    card: dict | None = field(default=None, repr=False)

    def __post_init__(self):
        require(self.type in {"user", "text", "tool_activity", "approval_card", "notice"})
        if self.card is not None:
            object.__setattr__(self, "card", json_copy(self.card))

    def as_dict(self):
        return {key: copy.deepcopy(value) for key, value in vars(self).items() if value is not None}


@dataclass(frozen=True)
class Failure:
    origin: str
    code: str | None = None
    retryable: bool = False

    def __post_init__(self):
        require(self.origin in {"model", "dependency", "protocol"} and type(self.retryable) is bool)
        if not isinstance(self.code, str) or self.code not in SAFE_CODES:
            object.__setattr__(self, "code", None)


@dataclass(frozen=True)
class TurnResult:
    conversation_id: str
    kind: str
    messages: tuple[PublicMessage, ...] = ()
    awaiting_approval: bool = False
    action: dict | None = field(default=None, repr=False)
    failure: Failure | None = None

    def __post_init__(self):
        require(self.kind in {"completed", "needs_input", "awaiting_approval", "stopped", "busy"}
                and type(self.awaiting_approval) is bool)
        object.__setattr__(self, "messages", copy.deepcopy(tuple(self.messages)))
        if self.action is not None:
            object.__setattr__(self, "action", json_copy(self.action))


@dataclass(frozen=True)
class ConversationView:
    conversation_id: str
    messages: tuple[PublicMessage, ...]
    awaiting_approval: bool
    failure: Failure | None = None

    def __post_init__(self):
        object.__setattr__(self, "messages", copy.deepcopy(tuple(self.messages)))


@dataclass(frozen=True)
class OperationLease:
    conversation_id: str
    generation: int
    operation_id: str
    store_epoch: int
    session_epoch: int


@dataclass
class CallSlot:
    output_index: int
    call_id: str
    namespace: str | None
    name: str
    arguments_raw: str = field(repr=False)
    ordinal: int
    descriptor: ToolDescriptor | None = None
    validated: ValidatedCall | None = field(default=None, repr=False)
    phase: str = "READY"
    execution_state: str = "NOT_STARTED"
    result: ToolResult | None = field(default=None, repr=False)

    def __post_init__(self):
        require(type(self.output_index) is int and self.output_index >= 0
                and type(self.ordinal) is int and self.ordinal >= 1
                and self.phase in {"READY", "HELD", "RESOLVED"}
                and self.execution_state in {"NOT_STARTED", "STARTED", "UNKNOWN", "FINISHED"})


@dataclass
class BatchFrame:
    output_items: list[dict] = field(repr=False)
    slots: list[CallSlot] = field(default_factory=list, repr=False)
    flushed: bool = False


@dataclass
class TurnFrame:
    turn_id: str = field(default_factory=lambda: uuid4().hex)
    phase: str = "RUNNING"
    reserved_calls: int = 0
    observed_calls: int = 0
    limit_pending: bool = False
    batch: BatchFrame | None = field(default=None, repr=False)
    catalog_snapshot: CatalogSnapshot | None = field(default=None, repr=False)
    pending: PendingApproval | None = field(default=None, repr=False)
    checkpoint: int = 0

    def __post_init__(self):
        require(self.phase in {"RUNNING", "WAITING_APPROVAL", "QUESTION_ONLY", "CLOSED"}
                and type(self.reserved_calls) is int and 0 <= self.reserved_calls <= 8
                and type(self.observed_calls) is int and self.observed_calls >= self.reserved_calls
                and type(self.checkpoint) is int and self.checkpoint >= 0 and type(self.limit_pending) is bool)


DecisionKey = tuple[str, int, str, str]


@dataclass
class ResumeReceipt:
    key: DecisionKey
    phase: str = "APPLIED"
    result: TurnResult | None = field(default=None, repr=False)


@dataclass
class Conversation:
    conversation_id: str
    owner: SessionOwner = field(repr=False)
    generation: int
    raw_items: list[dict] = field(default_factory=list, repr=False)
    display_messages: list[PublicMessage] = field(default_factory=list, repr=False)
    active_turn: TurnFrame | None = field(default=None, repr=False)
    busy_operation_id: str | None = None
    inflight_prepares: set[PrepareCorrelation] = field(default_factory=set, repr=False)
    receipts: dict[DecisionKey, ResumeReceipt] = field(default_factory=dict, repr=False)
