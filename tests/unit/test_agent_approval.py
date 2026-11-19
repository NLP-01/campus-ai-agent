import asyncio
import json

import pytest

from agent_fakes import call, message, result, GRADES
from backend.agent.orchestrator import AgentEngine
from backend.agent.conversation import ToolResult
from backend.agent.llm_client import LLMError


def test_reads_first_and_resume_does_not_repeat_them(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.extend([result(call("w", "assign_seat"), call("r"), call("w2", "release_seat")), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급하고 조회")
        assert held.kind == "awaiting_approval" and len(model.requests) == 1
        assert tools.events == ["read:get_my_grades", "prepare:assign_seat"]
        gate.decide("a_w")
        done = await engine.resume(owner, held.conversation_id, "a_w")
        assert done.kind == "completed" and done.action["status"] == "CONFIRMED"
        output = [i for i in model.requests[1].input_items if i.get("type") == "function_call_output"]
        assert [i["call_id"] for i in output] == ["w", "r", "w2"]
        assert json.loads(output[1]["output"]) == GRADES
        assert json.loads(output[2]["output"])["error"]["code"] == "ONE_APPROVAL_AT_A_TIME"
        duplicate = await engine.resume(owner, held.conversation_id, "a_w")
        assert duplicate.action == done.action
        assert len(model.requests) == 2 and len(tools.reads) == 1
    asyncio.run(run())


@pytest.mark.parametrize("status,code", [("CANCELLED", "USER_DECLINED"), ("EXPIRED", "EXPIRED"), ("FAILED", "FAILED"), ("SUPERSEDED", "USER_SUPERSEDED")])
def test_terminal_decisions_are_consumed_as_tool_results(status, code, agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.extend([result(call("w", "assign_seat")), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        gate.decide("a_w", status)
        await engine.resume(owner, held.conversation_id, "a_w")
        payload = json.loads(model.requests[1].input_items[-1]["output"])
        assert payload["status"] == code
    asyncio.run(run())


@pytest.mark.parametrize("bad", ["arguments", "precheck"])
def test_first_rejected_write_is_not_replaced(bad, agent_parts):
    owner, model, tools, gate, context = agent_parts
    if bad == "precheck":
        gate.reject = ToolResult({"error": {"code": "NOT_ELIGIBLE"}}, "NOT_ELIGIBLE")
    model.replies.extend([result(call("w", "assign_seat", '{"invalid":true}' if bad == "arguments" else "{}"),
                                        call("w2", "release_seat")), result(message())])
    async def run():
        done = await AgentEngine(model, tools, context, gate).submit(owner, "신청")
        assert not done.awaiting_approval
        assert len(gate.prepares) == (0 if bad == "arguments" else 1)
        assert json.loads(model.requests[1].input_items[-1]["output"])["error"]["code"] == "ONE_APPROVAL_AT_A_TIME"
    asyncio.run(run())


def test_text_supersedes_old_hold_before_new_turn(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.extend([result(call("w", "assign_seat")), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        await engine.submit(owner, "응 해줘", held.conversation_id)
        assert gate.records["a_w"].status == "SUPERSEDED"
        history = model.requests[1].input_items
        assert json.loads(history[-2]["output"])["status"] == "USER_SUPERSEDED"
        assert history[-1]["content"] == "응 해줘"
        assert len(gate.prepares) == 1
    asyncio.run(run())


def test_verified_action_survives_explanation_failure_and_duplicate(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.extend([result(call("w", "assign_seat")), LLMError("LLM_TIMEOUT")])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        gate.decide("a_w")
        failed = await engine.resume(owner, held.conversation_id, "a_w")
        assert failed.kind == "stopped" and failed.action["status"] == "CONFIRMED"
        duplicate = await engine.resume(owner, held.conversation_id, "a_w")
        assert duplicate == failed
        assert len(model.requests) == 2 and len(gate.prepares) == 1
    asyncio.run(run())


@pytest.mark.parametrize("phase", ["explanation", "following_read", "prepare"])
def test_cancelled_approval_work_does_not_reapply_decision(phase, agent_parts):
    from agent_fakes import Gate
    owner, model, tools, gate, context = agent_parts
    model.replies.extend([result(call("w", "assign_seat")),
                          result(call("after")) if phase == "following_read" else result(message()), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        block = Gate()
        if phase == "prepare":
            gate.gate = block
            work = asyncio.create_task(engine.submit(owner, "발급"))
        else:
            held = await engine.submit(owner, "발급")
            gate.decide("a_w")
            if phase == "explanation":
                model.gate = block
            else:
                tools.gate = block
            work = asyncio.create_task(engine.resume(owner, held.conversation_id, "a_w"))
        await block.entered.wait()
        work.cancel()
        with pytest.raises(asyncio.CancelledError):
            await work
        if phase == "prepare":
            assert gate.records["a_w"].status == "SUPERSEDED"
        else:
            record, _ = await engine.store.snapshot(owner, held.conversation_id)
            receipt = next(iter(record.receipts.values()))
            assert receipt.phase == "FINISHED" and receipt.result.kind == "stopped"
            count = len(model.requests)
            await engine.resume(owner, held.conversation_id, "a_w")
            assert len(model.requests) == count and record.busy_operation_id is None
    asyncio.run(asyncio.wait_for(run(), 5))


def test_old_receipt_does_not_replace_new_card(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.extend([result(call("first", "assign_seat")), result(call("second", "release_seat"))])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        first = await engine.submit(owner, "발급")
        gate.decide("a_first")
        second = await engine.resume(owner, first.conversation_id, "a_first")
        assert second.awaiting_approval
        old = await engine.resume(owner, first.conversation_id, "a_first")
        assert old.awaiting_approval
        assert any(m.card and m.card["action_id"] == "a_second" for m in old.messages)
        record, _ = await engine.store.snapshot(owner, first.conversation_id)
        assert record.active_turn.pending.action_id == "a_second"
        assert len(model.requests) == 2
    asyncio.run(run())


def test_supersede_failure_preserves_pending_and_does_not_append_new_user(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(call("w", "assign_seat")))
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        before, _ = await engine.store.snapshot(owner, held.conversation_id)
        gate.fail_cleanup.add((held.conversation_id, "w"))
        failed = await engine.submit(owner, "응 해줘", held.conversation_id)
        after, _ = await engine.store.snapshot(owner, held.conversation_id)
        assert failed.awaiting_approval and before.raw_items == after.raw_items
        assert len(model.requests) == 1
    asyncio.run(run())


def test_pending_resume_and_busy_keep_valid_card(agent_parts):
    from agent_fakes import Gate
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(message("성급한 성공 문구"), call("w", "assign_seat")))
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        assert not any(m.text == "성급한 성공 문구" for m in held.messages)
        pending = await engine.resume(owner, held.conversation_id, "a_w")
        assert pending.awaiting_approval and len(model.requests) == 1
        block = Gate()
        resolve = gate.resolve
        async def slow(*args):
            await block.wait()
            return await resolve(*args)
        gate.resolve = slow
        task = asyncio.create_task(engine.resume(owner, held.conversation_id, "a_w"))
        await block.entered.wait()
        busy = await engine.submit(owner, "중복", held.conversation_id)
        assert busy.kind == "busy" and busy.awaiting_approval
        block.release.set()
        assert (await task).awaiting_approval
    asyncio.run(asyncio.wait_for(run(), 5))


def test_missing_approval_never_executes_write(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(call("w", "assign_seat"), call("r")))
    answer = asyncio.run(AgentEngine(model, tools, context).submit(owner, "발급"))
    assert answer.kind == "stopped" and not answer.awaiting_approval
    assert len(tools.reads) == 1 and not gate.prepares


def test_delete_after_applied_receipt_never_restores_it(agent_parts):
    from agent_fakes import Gate
    from backend.agent.conversation import BoundaryError
    owner, model, tools, gate, context = agent_parts
    model.replies.extend([result(call("w", "assign_seat")), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        gate.decide("a_w")
        model.gate = Gate()
        work = asyncio.create_task(engine.resume(owner, held.conversation_id, "a_w"))
        await model.gate.entered.wait()
        record, _ = await engine.store.snapshot(owner, held.conversation_id)
        assert next(iter(record.receipts.values())).phase == "APPLIED"
        await engine.clear_conversation(owner, held.conversation_id)
        model.gate.release.set()
        with pytest.raises(BoundaryError):
            await work
        assert not engine.store._records and gate.records["a_w"].status == "CONFIRMED"
    asyncio.run(asyncio.wait_for(run(), 5))


@pytest.mark.parametrize("bad_card", [{"action_id": "foreign", "status": "PREPARED"},
                                    {"action_id": "a_w", "status": "CONFIRMED"}])
def test_mismatched_hold_card_is_not_published(bad_card, agent_parts):
    from dataclasses import replace
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(call("w", "assign_seat")))
    prepare = gate.prepare
    async def wrong(*args):
        return replace(await prepare(*args), card=bad_card)
    gate.prepare = wrong
    async def run():
        answer = await AgentEngine(model, tools, context, gate).submit(owner, "발급")
        assert answer.kind == "stopped" and not any(m.card for m in answer.messages)
        assert gate.records["a_w"].status == "SUPERSEDED"
    asyncio.run(run())
