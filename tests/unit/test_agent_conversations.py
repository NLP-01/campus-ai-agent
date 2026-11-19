import asyncio

import pytest

from agent_fakes import call, message, result, Gate
from backend.agent.orchestrator import AgentEngine
from backend.agent.conversation import BoundaryError, SessionOwner, PrepareCorrelation
from backend.agent.conversations import ConversationStore


@pytest.mark.parametrize("other", [SessionOwner("other-session", 1), SessionOwner("other-student", 2)])
def test_foreign_and_missing_conversations_have_same_boundary(other, agent_parts):
    owner, model, tools, approval, context = agent_parts
    model.replies.append(result(message()))
    async def run():
        engine = AgentEngine(model, tools, context, approval)
        answer = await engine.submit(owner, "조회")
        for cid, who in [(answer.conversation_id, other), ("c_missing", owner)]:
            for operation in [engine.view(who, cid), engine.submit(who, "조회", cid), engine.resume(who, cid, "a_x")]:
                with pytest.raises(BoundaryError) as caught:
                    await operation
                assert caught.value.code == "NOT_FOUND"
        assert len(model.requests) == 1 and not approval.resolves
    asyncio.run(run())


@pytest.mark.parametrize("scope", ["conversation", "session", "runtime"])
def test_clear_scope_and_business_results_are_separate(scope, agent_parts):
    owner, model, tools, approval, context = agent_parts
    model.replies.extend([result(message()), result(message()), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, approval)
        a = await engine.submit(owner, "조회")
        b = await engine.submit(owner, "별도 대화")
        if scope == "conversation":
            cleared = await engine.clear_conversation(owner, a.conversation_id)
        elif scope == "session":
            cleared = await engine.clear_session(owner)
        else:
            cleared = await engine.reset_runtime()
        assert cleared.scope == scope and cleared.memory_cleared
        assert cleared.invalidated_count == (1 if scope == "conversation" else 2)
        assert cleared.cleanup_status == "complete" and not cleared.cleanup_failures
        with pytest.raises(BoundaryError):
            await engine.view(owner, a.conversation_id)
        if scope == "conversation":
            assert (await engine.view(owner, b.conversation_id)).messages
        else:
            assert (await engine.clear_session(owner)).invalidated_count == 0
        fresh = await engine.submit(owner, "새 대화")
        assert len(model.requests[-1].input_items) == 1
        with pytest.raises(BoundaryError):
            await AgentEngine(model, tools, context).view(owner, fresh.conversation_id)
    asyncio.run(run())


def test_old_finally_cannot_release_new_operation():
    async def run():
        store = ConversationStore()
        owner = SessionOwner("session", 1)
        cid, old = await store.admit(owner)
        await store.release(old)
        _, new = await store.admit(owner, cid)
        await store.release(old)
        assert store.current(new).busy_operation_id == new.operation_id
        await store.invalidate("runtime")
        assert not store.is_current(new)
    asyncio.run(run())


@pytest.mark.parametrize("phase", ["model", "read", "prepare"])
@pytest.mark.parametrize("scope", ["conversation", "session", "runtime"])
def test_late_results_do_not_resurrect_deleted_conversations(phase, scope, agent_parts):
    owner, model, tools, approval, context = agent_parts
    model.replies.extend([result(message()), result(call("slow", "assign_seat" if phase == "prepare" else "get_my_grades")), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, approval)
        first = await engine.submit(owner, "대화 생성")
        block = Gate()
        target = {"model": model, "read": tools, "prepare": approval}[phase]
        target.gate = block
        work = asyncio.create_task(engine.submit(owner, "느린 요청", first.conversation_id))
        await block.entered.wait()
        busy = await engine.submit(owner, "중복", first.conversation_id)
        assert busy.kind == "busy"
        if scope == "conversation":
            cleared = await engine.clear_conversation(owner, first.conversation_id)
        elif scope == "session":
            cleared = await engine.clear_session(owner)
        else:
            cleared = await engine.reset_runtime()
        assert cleared.memory_cleared and cleared.cleanup_status == "complete"
        block.release.set()
        with pytest.raises(BoundaryError) as caught:
            await work
        assert caught.value.code == "NOT_FOUND"
        with pytest.raises(BoundaryError):
            await engine.view(owner, first.conversation_id)
        if phase == "prepare":
            assert approval.records["a_slow"].status == "SUPERSEDED"
        assert len(model.requests) == 2
    asyncio.run(asyncio.wait_for(run(), 5))
