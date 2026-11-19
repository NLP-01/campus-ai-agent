import asyncio
import json

import pytest

from agent_fakes import call, message, result, CANDIDATES
from backend.agent.orchestrator import AgentEngine
from backend.agent.conversation import ToolResult


@pytest.mark.parametrize("count", [0, 1, 8, 9])
def test_batch_limit(count, agent_parts):
    owner, model, tools, _, context = agent_parts
    model.replies.extend([result(*(call("r" + str(i)) for i in range(count))) if count else result(message()), result(message())])
    answer = asyncio.run(AgentEngine(model, tools, context).submit(owner, "조회"))
    assert len(tools.reads) == min(count, 8)
    assert answer.kind == ("stopped" if count == 9 else "completed")
    if count == 8:
        assert model.requests[1].tool_choice == "none"


@pytest.mark.parametrize("invalid", [False, True])
def test_sequential_requests_stop_at_nine_model_requests(invalid, agent_parts):
    owner, model, tools, _, context = agent_parts
    model.replies.extend(result(call("c" + str(i), "unregistered" if invalid else "get_my_grades")) for i in range(9))
    answer = asyncio.run(AgentEngine(model, tools, context).submit(owner, "조회"))
    assert answer.kind == "stopped"
    assert len(model.requests) == 9 and len(tools.reads) == (0 if invalid else 8)


def test_original_ordinal_survives_read_first_scheduling(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(call("w", "assign_seat"), *(call("r" + str(i)) for i in range(8))))
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "조회 및 발급")
        assert held.awaiting_approval and len(tools.reads) == 7
        gate.decide("a_w")
        stopped = await engine.resume(owner, held.conversation_id, "a_w")
        assert stopped.kind == "stopped" and len(model.requests) == 1
        record, _ = await engine.store.snapshot(owner, held.conversation_id)
        last = json.loads(record.raw_items[-1]["output"])
        assert last["error"]["code"] == "TOOL_LOOP_LIMIT"
    asyncio.run(run())


def test_ninth_write_does_not_prepare_card(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(*(call("r" + str(i)) for i in range(8)), call("w", "assign_seat")))
    answer = asyncio.run(AgentEngine(model, tools, context, gate).submit(owner, "조회"))
    assert answer.kind == "stopped" and not gate.prepares and len(tools.reads) == 8


@pytest.mark.parametrize("overflow", [False, True])
def test_question_only_response_cannot_execute_more_tools(overflow, agent_parts):
    owner, model, tools, gate, context = agent_parts
    tools.responses.append(ToolResult(CANDIDATES, "AMBIGUOUS_ENTITY"))
    if overflow:
        model.replies.append(result(*(call("r" + str(i)) for i in range(9))))
    else:
        model.replies.extend([result(call()), result(call("unexpected"))])
    answer = asyncio.run(AgentEngine(model, tools, context, gate).submit(owner, "조회"))
    assert len(tools.reads) == 1 and not gate.prepares
    assert len(model.requests) == (1 if overflow else 2)
    assert answer.kind == ("stopped" if overflow else "needs_input")
