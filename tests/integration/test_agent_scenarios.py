import asyncio

import pytest

from agent_fakes import call, message, result
from backend.agent.orchestrator import AgentEngine


@pytest.mark.parametrize("overflow", [False, True])
def test_eighth_hold_keeps_card_and_original_budget(overflow, agent_parts):
    owner, model, tools, gate, context = agent_parts
    batch = [call("r" + str(i)) for i in range(7)] + [call("w", "assign_seat")]
    if overflow:
        batch.append(call("overflow"))
    model.replies.extend([result(*batch), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "조회 및 발급")
        assert held.awaiting_approval
        gate.decide("a_w")
        done = await engine.resume(owner, held.conversation_id, "a_w")
        assert len(tools.reads) == 7
        assert done.action["status"] == "CONFIRMED"
        assert done.kind == ("stopped" if overflow else "completed")
        assert len(model.requests) == (1 if overflow else 2)
        if not overflow:
            assert model.requests[1].tool_choice == "none"
    asyncio.run(run())


@pytest.mark.parametrize("failed", [0, 1, 2])
def test_cleanup_result_distinguishes_memory_and_external_failures(failed, agent_parts):
    from backend.agent.conversation import SessionOwner, PrepareCorrelation
    owner, model, tools, gate, context = agent_parts
    model.replies.extend([result(call("w", "assign_seat")), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        a = await engine.submit(owner, "발급")
        b = await engine.submit(owner, "새 대화")
        ref1 = PrepareCorrelation(owner, a.conversation_id, "w")
        ref2 = PrepareCorrelation(owner, b.conversation_id, "inflight")
        engine.store._records[a.conversation_id].inflight_prepares.add(ref1)
        engine.store._records[b.conversation_id].inflight_prepares.add(ref2)
        keys = [(a.conversation_id, "w"), (b.conversation_id, "inflight")]
        gate.fail_cleanup.update(keys[:failed])
        cleared = await engine.clear_session(owner)
        assert cleared.memory_cleared and cleared.invalidated_count == 2
        assert len(cleared.cleanup_failures) == failed
        assert cleared.cleanup_status == ("incomplete" if failed else "complete")
        assert sorted(gate.cleanups) == sorted(keys)
        assert not engine.store._records
        assert "FAKE-PRIVATE" not in repr(cleared)
    asyncio.run(run())


def test_cleanup_requires_fencing_not_just_empty_lookup(agent_parts):
    from backend.agent.conversation import Held
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(call("w", "assign_seat")))
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        gate.supersede_reply = None
        async def unconfirmed(*args):
            return None
        gate.supersede = unconfirmed
        cleared = await engine.clear_conversation(owner, held.conversation_id)
        assert cleared.cleanup_status == "incomplete" and len(cleared.cleanup_failures) == 1
        assert not engine.store._records
    asyncio.run(run())


def test_cleanup_with_missing_g_returns_incomplete(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(call("w", "assign_seat")))
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        engine.approval = None
        cleared = await engine.clear_conversation(owner, held.conversation_id)
        assert cleared.memory_cleared and cleared.cleanup_status == "incomplete"
        assert len(cleared.cleanup_failures) == 1 and not engine.store._records
    asyncio.run(run())


def test_logout_only_removes_its_session_and_reset_removes_all(agent_parts):
    from backend.agent.conversation import SessionOwner
    owner, model, tools, gate, context = agent_parts
    other = SessionOwner("other-session", 2)
    model.replies.extend([result(message()), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        await engine.submit(owner, "조회")
        second = await engine.submit(other, "조회")
        assert (await engine.clear_session(owner)).invalidated_count == 1
        assert (await engine.view(other, second.conversation_id)).messages
        assert (await engine.reset_runtime()).invalidated_count == 1
    asyncio.run(run())


@pytest.mark.parametrize("explanation_failure", [False, True])
def test_multi_turn_choice_hold_and_recovery_with_fake_ports(explanation_failure, agent_parts):
    from backend.agent.conversation import ToolResult, SessionOwner, BoundaryError
    from backend.agent.llm_client import LLMError
    from agent_fakes import CANDIDATES, GRADES
    owner, model, tools, gate, context = agent_parts
    opaque = {"type": "reasoning", "id": "rs_fixture", "encrypted_content": "FAKE-CIPHER", "extension": None}
    model.replies.extend([
        result(opaque, call("grades"), call("candidates", "get_my_attendance")),
        result(message("강의를 선택해 주세요.")),
        result(call("attendance", "get_my_attendance", '{"course_id":1}'),
               call("seat", "get_available_seats"), call("write", "assign_seat")),
        LLMError("LLM_UNAVAILABLE") if explanation_failure else result(message("가상 발급 결과를 확인했습니다.")),
        result(message("후속 설명")), result(message("새 대화")),
    ])
    tools.responses.extend([ToolResult(GRADES), ToolResult(CANDIDATES, "AMBIGUOUS_ENTITY"),
                            ToolResult({"source": "DEMO_ASSUMPTION", "course_id": 1, "absences": 0}),
                            ToolResult({"source": "DEMO_ASSUMPTION", "seats": [193]})])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        question = await engine.submit(owner, "성적과 출결")
        assert question.kind == "needs_input"
        held = await engine.submit(owner, "1번 강의와 좌석 발급", question.conversation_id)
        assert held.awaiting_approval and len(tools.reads) == 4
        gate.decide("a_write")
        context.date = "2027-01-01"
        final = await engine.resume(owner, held.conversation_id, "a_write")
        assert final.kind == ("stopped" if explanation_failure else "completed")
        assert final.action["status"] == "CONFIRMED"
        assert opaque in model.requests[3].input_items and "2027-01-01" in model.requests[3].instructions
        await engine.submit(owner, "이어서 설명", held.conversation_id)
        count = len(model.requests)
        await engine.resume(owner, held.conversation_id, "a_write")
        assert len(model.requests) == count and len(tools.reads) == 4
        with pytest.raises(BoundaryError):
            await engine.view(SessionOwner("other", 1), held.conversation_id)
        await engine.clear_conversation(owner, held.conversation_id)
        await engine.submit(owner, "새 대화")
        assert len(model.requests[-1].input_items) == 1 and len(gate.prepares) == 1
    asyncio.run(run())
