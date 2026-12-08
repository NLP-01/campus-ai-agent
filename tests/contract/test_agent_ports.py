import asyncio
import copy
from dataclasses import FrozenInstanceError

import pytest

from backend.agent.conversation import (
    SessionOwner, RuntimeContext, ToolDescriptor, CatalogSnapshot, ToolResult,
    PrepareCorrelation, CleanupFailure, ClearResult, ResetResult, BoundaryError,
)
from backend.agent.ports import ApprovalPort, ToolAccess


@pytest.mark.parametrize("student", [True, 0, -1, "1"])
def test_owner_rejects_invalid_identity(student):
    with pytest.raises(BoundaryError):
        SessionOwner("session", student)


def test_owner_is_frozen_and_context_is_validated():
    owner = SessionOwner("session", 1)
    with pytest.raises(FrozenInstanceError):
        owner.student_id = 2
    for date in ["today", "2026-02-30", "20261119"]:
        with pytest.raises(BoundaryError):
            RuntimeContext("instructions", date, "2026-2", "2027-1")


def test_runtime_context_allows_missing_terms():
    # Between terms (2027-03-01) there is no current term; from 2027-03-02 there is no next term.
    context = RuntimeContext("instructions", "2027-03-01", None, "2027-1")
    assert '"current_term_id": null' in context.instructions()
    assert '"next_term_id": null' in RuntimeContext("instructions", "2027-03-02", "2027-1", None).instructions()
    for term in ["", " ", 1]:
        with pytest.raises(BoundaryError):
            RuntimeContext("instructions", "2027-03-01", term, "2027-1")


def test_cleanup_results_validate_counts_and_status():
    owner = SessionOwner("session", 1)
    ref = PrepareCorrelation(owner, "c_test", "call_1")
    failure = CleanupFailure(ref)
    value = ClearResult("conversation", True, 1, "incomplete", (failure,))
    assert value.cleanup_failures == (failure,)
    assert ResetResult("runtime", True, 0, "complete").invalidated_count == 0
    for args in [("session", False, 1, "complete", ()),
                 ("session", True, True, "complete", ()),
                 ("session", True, -1, "complete", ()),
                 ("session", True, 1, "complete", (failure,)),
                 ("runtime", True, 0, "complete", ())]:
        with pytest.raises(BoundaryError):
            ClearResult(*args)


def test_tool_payload_is_copied_and_private_repr():
    payload = {"source": "DEMO_ASSUMPTION", "value": [1]}
    result = ToolResult(payload)
    payload["value"].append(2)
    assert result.payload["value"] == [1]
    assert "DEMO_ASSUMPTION" not in repr(result)


def test_ports_are_async_and_do_not_expose_execution_of_writes():
    import inspect
    for name in ["prepare", "resolve", "supersede", "presentation"]:
        assert inspect.iscoroutinefunction(getattr(ApprovalPort, name))
    assert not hasattr(ApprovalPort, "confirm")
    assert not hasattr(ToolAccess, "execute_write")


@pytest.mark.parametrize("case", ["empty", "duplicate", "used"])
def test_call_id_integrity_before_any_execution(case, agent_parts):
    from agent_fakes import call, message, result
    from backend.agent.orchestrator import AgentEngine
    owner, model, tools, _, context = agent_parts
    async def run():
        engine = AgentEngine(model, tools, context)
        if case == "used":
            model.replies.extend([result(call()), result(message())])
            prior = await engine.submit(owner, "조회")
            count = len(tools.reads)
            model.replies.append(result(call()))
            answer = await engine.submit(owner, "다음", prior.conversation_id)
            assert len(tools.reads) == count
        else:
            bad = call("" if case == "empty" else "same")
            model.replies.append(result(bad, call("same")))
            answer = await engine.submit(owner, "조회")
            assert not tools.reads
        assert answer.kind == "stopped"
    asyncio.run(run())


@pytest.mark.parametrize("field", ["owner", "conversation_id", "action_id", "call_id", "turn_id"])
def test_forged_decision_is_not_applied(field, agent_parts):
    from dataclasses import replace
    from agent_fakes import call, message, result
    from backend.agent.orchestrator import AgentEngine
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(call("w", "assign_seat")))
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        gate.decide("a_w")
        changes = {field: SessionOwner("other", 2) if field == "owner" else "foreign"}
        gate.records["a_w"] = replace(gate.records["a_w"], **changes)
        failed = await engine.resume(owner, held.conversation_id, "a_w")
        assert failed.kind == "stopped" and failed.awaiting_approval
        assert len(model.requests) == 1
        record, _ = await engine.store.snapshot(owner, held.conversation_id)
        assert not record.receipts
    asyncio.run(run())


@pytest.mark.parametrize("values", [{"phase": "invalid"}, {"reserved_calls": 9, "observed_calls": 9},
                                    {"reserved_calls": True}, {"observed_calls": -1}, {"limit_pending": 1}])
def test_turn_state_rejects_invalid_boundaries(values):
    from backend.agent.conversation import TurnFrame
    with pytest.raises(BoundaryError):
        TurnFrame(**values)


def test_catalog_snapshot_copies_schema_and_rejects_write_flag_coercion():
    schemas = [{"type": "function", "name": "get_my_grades"}]
    descriptor = ToolDescriptor("get_my_grades", False, lambda x: x)
    catalog = CatalogSnapshot(schemas, [descriptor])
    schemas[0]["name"] = "mutated"
    public = catalog.schemas
    public[0]["name"] = "mutated_again"
    assert catalog.schemas[0]["name"] == "get_my_grades"
    with pytest.raises(BoundaryError):
        ToolDescriptor("assign_seat", "false", lambda x: x)


def test_copying_catalog_preserves_validator_reference():
    class Validator:
        def __call__(self, arguments):
            return arguments
        def __deepcopy__(self, memo):
            raise RuntimeError("Service references must not be cloned")
    validator = Validator()
    descriptor = ToolDescriptor("get_my_grades", False, validator)
    catalog = CatalogSnapshot([{"type": "function", "name": descriptor.name}], [descriptor])
    clone = copy.deepcopy(catalog)
    assert clone.find("campus", descriptor.name).validator is validator
