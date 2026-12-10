import asyncio
import copy
import json

import pytest

from agent_fakes import call, message, result, CANDIDATES
from backend.agent.orchestrator import AgentEngine
from backend.agent.conversation import ToolResult


def outputs(request):
    return [json.loads(i["output"]) for i in request.input_items if i.get("type") == "function_call_output"]


@pytest.mark.parametrize("mode", ["single", "sequential", "batch", "none"])
def test_read_scenarios(mode, agent_parts):
    owner, model, tools, approval, context = agent_parts
    if mode == "single":
        model.replies.extend([result(call()), result(message())])
    elif mode == "sequential":
        model.replies.extend([result(call()), result(call("call_2")), result(message())])
    elif mode == "batch":
        model.replies.extend([result(message("premature"), call(), call("call_2")), result(message())])
    else:
        model.replies.append(result(message()))
    async def run():
        engine = AgentEngine(model, tools, context)
        answer = await engine.submit(owner, "가상 성적 조회")
        view = await engine.view(owner, answer.conversation_id)
        assert not any(m.text == "premature" for m in view.messages)
        return answer
    answer = asyncio.run(run())
    assert answer.kind == "completed"
    assert len(tools.reads) == {"single": 1, "sequential": 2, "batch": 2, "none": 0}[mode]
    assert tools.snapshots == 1
    assert all(o == owner for _, o in tools.reads)
    assert not approval.prepares


def test_ambiguity_blocks_all_unstarted_including_earlier_write(agent_parts):
    owner, model, tools, approval, context = agent_parts
    tools.responses.append(ToolResult(CANDIDATES, "AMBIGUOUS_ENTITY"))
    model.replies.extend([result(call("w", "assign_seat"), call("a"), call("b")), result(message("과목을 선택해 주세요."))])
    async def run():
        return await AgentEngine(model, tools, context, approval).submit(owner, "조회하고 신청")
    answer = asyncio.run(run())
    assert answer.kind == "needs_input"
    assert len(tools.reads) == 1 and not approval.prepares
    assert model.requests[1].tool_choice == "none"
    assert outputs(model.requests[1])[0]["executed"] is False


@pytest.mark.parametrize("argument", ['{"x":1,"x":2}', 'NaN', '[]', '{bad', '{"x":1e999}'])
def test_invalid_json_is_not_executed(argument, agent_parts):
    owner, model, tools, _, context = agent_parts
    model.replies.extend([result(call(arguments=argument)), result(message())])
    asyncio.run(AgentEngine(model, tools, context).submit(owner, "조회"))
    assert not tools.reads
    assert outputs(model.requests[1])[0]["error"]["code"] == "INVALID_TOOL_CALL"


def test_context_changes_each_model_request_and_catalog_once(agent_parts):
    owner, model, tools, _, context = agent_parts
    model.replies.extend([result(call()), result(message())])
    execute = tools.execute_read
    async def changed(*args):
        value = await execute(*args)
        context.date, context.term, context.next_term = "2027-02-01", "2027-1", "2027-2"
        return value
    tools.execute_read = changed
    asyncio.run(AgentEngine(model, tools, context).submit(owner, "조회"))
    assert "2027-02-01" in model.requests[1].instructions
    assert "2027-2" in model.requests[1].instructions
    assert tools.snapshots == 1


def test_empty_final_is_stopped(agent_parts):
    owner, model, tools, _, context = agent_parts
    model.replies.append(result())
    assert asyncio.run(AgentEngine(model, tools, context).submit(owner, "조회")).kind == "stopped"


def test_ninth_call_is_closed_without_execution(agent_parts):
    owner, model, tools, _, context = agent_parts
    model.replies.append(result(*(call("c" + str(i)) for i in range(9))))
    assert asyncio.run(AgentEngine(model, tools, context).submit(owner, "조회")).kind == "stopped"
    assert len(tools.reads) == 8 and len(model.requests) == 1


@pytest.mark.parametrize("code", ["LLM_USAGE_LIMIT", "LLM_NOT_ELIGIBLE", "LLM_UNAVAILABLE", "LLM_STREAM_FAILED", "LLM_INCOMPLETE", "LLM_INTERRUPTED", "LLM_TIMEOUT"])
def test_model_errors_observe_retry_limit_and_discard_partial_output(code, agent_parts):
    from backend.agent.llm_client import LLMError
    owner, model, tools, _, context = agent_parts
    model.replies.extend([result(message()), LLMError(code, retryable=code == "LLM_UNAVAILABLE")])
    if code == "LLM_UNAVAILABLE":
        model.replies.append(LLMError(code, retryable=True))
    async def run():
        engine = AgentEngine(model, tools, context)
        prior = await engine.submit(owner, "이전 요청")
        failed = await engine.submit(owner, "실패 요청", prior.conversation_id)
        assert failed.kind == "stopped" and failed.failure.code == code
        snapshot, _ = await engine.store.snapshot(owner, prior.conversation_id)
        assert any(i.get("type") == "message" for i in snapshot.raw_items)
        assert not tools.reads and len(model.requests) == (3 if code == "LLM_UNAVAILABLE" else 2)
    asyncio.run(run())


def test_unknown_read_execution_is_not_reported_as_unexecuted(agent_parts):
    owner, model, tools, _, context = agent_parts
    model.replies.append(result(call("a"), call("b")))
    tools.responses.append(RuntimeError("FAKE-PRIVATE-EXCEPTION"))
    async def run():
        engine = AgentEngine(model, tools, context)
        failed = await engine.submit(owner, "조회")
        snapshot, _ = await engine.store.snapshot(owner, failed.conversation_id)
        payloads = [json.loads(i["output"]) for i in snapshot.raw_items if i.get("type") == "function_call_output"]
        assert payloads[0]["execution_state"] == "UNKNOWN" and "executed" not in payloads[0]
        assert payloads[1]["executed"] is False
        assert "FAKE-PRIVATE" not in repr(failed)
        assert len(tools.reads) == 1 and len(model.requests) == 1
    asyncio.run(run())


def test_retry_reuses_request_and_logs_only_metadata(agent_parts, tmp_path):
    from backend.agent.llm_client import LLMError
    owner, model, tools, _, context = agent_parts
    model.replies.extend([result(call("a")), LLMError("LLM_TIMEOUT", retryable=True), result(message())])
    engine = AgentEngine(model, tools, context, log_dir=tmp_path)
    answer = asyncio.run(engine.submit(owner, "private fixture input"))
    assert answer.kind == "completed" and len(tools.reads) == 1
    assert model.requests[1] == model.requests[2]
    log, = tmp_path.glob("agent-????????.jsonl")
    content = log.read_text(encoding="utf-8")
    assert "private fixture input" not in content
    entries = [json.loads(line) for line in content.splitlines()]
    assert [row["event"] for row in entries] == ["tool_call", "tool_result", "model_retry"]
    assert all(row["conversation_id"] == answer.conversation_id for row in entries)


def test_engine_without_log_dir_writes_to_test_folder_not_repository(agent_parts, tmp_path):
    # conftest가 기본 로그 위치를 임시 폴더로 바꿔, 테스트가 시연용 logs/에 기록하지 않는다.
    from pathlib import Path
    from backend.agent import orchestrator
    owner, model, tools, _, context = agent_parts
    model.replies.extend([result(call()), result(message())])
    engine = AgentEngine(model, tools, context)
    asyncio.run(engine.submit(owner, "조회"))
    assert engine.log_dir == tmp_path / "logs"
    assert list((tmp_path / "logs").glob("agent-????????.jsonl"))
    assert engine.log_dir != Path(orchestrator.__file__).resolve().parents[2] / "logs"
