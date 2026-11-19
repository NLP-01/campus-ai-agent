import asyncio
import copy
import json

from agent_fakes import call, message, result
from backend.agent.orchestrator import AgentEngine


def test_raw_items_roundtrip_and_public_isolation(agent_parts):
    owner, model, tools, _, context = agent_parts
    reasoning = {"type": "reasoning", "id": "rs_fake", "encrypted_content": "FAKE-CIPHER", "extra": None}
    items = [reasoning, call(), {**reasoning, "id": "rs_fake2"}]
    model.replies.extend([result(*items), result(message()), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context)
        answer = await engine.submit(owner, "조회")
        assert model.requests[1].input_items[1:4] == items
        await engine.submit(owner, "다음 질문", answer.conversation_id)
        view = await engine.view(owner, answer.conversation_id)
        assert "FAKE-CIPHER" not in repr(view)
        return view
    asyncio.run(run())
    assert len(model.requests[2].input_items) > len(model.requests[1].input_items)


def test_real_adapter_wire_preserves_engine_history(wire, auth_provider, output_items, agent_parts):
    from conftest import completed, sse
    from backend.agent.llm_client import AdapterSettings, create_llm_client
    owner, _, tools, _, context = agent_parts
    text = message()
    wire.replies = [sse([completed(output_items)]), sse([completed([text])])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            return await AgentEngine(client, tools, context).submit(owner, "조회")
    assert asyncio.run(run()).kind == "completed"
    sent = json.loads(wire.requests[1].content)
    assert sent["input"][1:3] == output_items
    assert sent["input"][3]["call_id"] == output_items[1]["call_id"]
    assert sent["parallel_tool_calls"] is False


def test_view_and_provider_mutation_do_not_change_history(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.extend([result(call("w", "assign_seat")), result(message())])
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        view = await engine.view(owner, held.conversation_id)
        next(m.card for m in view.messages if m.card)["status"] = "MUTATED"
        again = await engine.view(owner, held.conversation_id)
        assert next(m.card for m in again.messages if m.card)["status"] == "PREPARED"
        gate.decide("a_w")
        assert not (await engine.view(owner, held.conversation_id)).awaiting_approval
        context.date = "2027-01-01"
        await engine.resume(owner, held.conversation_id, "a_w")
        assert "2027-01-01" in model.requests[-1].instructions
        snapshot, _ = await engine.store.snapshot(owner, held.conversation_id)
        model.requests[-1].input_items.clear()
        assert snapshot.raw_items
    asyncio.run(run())


def test_card_refresh_failure_is_safe_and_keeps_actual_pending(agent_parts):
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(call("w", "assign_seat")))
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        gate.fail_presentation = True
        view = await engine.view(owner, held.conversation_id)
        assert view.failure.origin == "dependency"
        assert not any(m.card for m in view.messages)
        assert "FAKE-PRIVATE" not in repr(view)
        record, _ = await engine.store.snapshot(owner, held.conversation_id)
        assert record.active_turn.pending.action_id == "a_w"
    asyncio.run(run())


def test_provider_can_mutate_request_but_not_stored_history(agent_parts):
    owner, model, tools, _, context = agent_parts
    model.replies.append(result(message()))
    complete = model.complete
    async def mutating(request):
        request.input_items[0]["content"] = "mutated"
        return await complete(request)
    model.complete = mutating
    async def run():
        engine = AgentEngine(model, tools, context)
        done = await engine.submit(owner, "original")
        record, _ = await engine.store.snapshot(owner, done.conversation_id)
        assert record.raw_items[0]["content"] == "original"
    asyncio.run(run())


def test_late_card_view_cannot_publish_after_delete(agent_parts):
    from agent_fakes import Gate
    from backend.agent.conversation import BoundaryError
    import pytest
    owner, model, tools, gate, context = agent_parts
    model.replies.append(result(call("w", "assign_seat")))
    async def run():
        engine = AgentEngine(model, tools, context, gate)
        held = await engine.submit(owner, "발급")
        block = Gate()
        presentation = gate.presentation
        async def slow(*args):
            await block.wait()
            return await presentation(*args)
        gate.presentation = slow
        task = asyncio.create_task(engine.view(owner, held.conversation_id))
        await block.entered.wait()
        await engine.clear_conversation(owner, held.conversation_id)
        block.release.set()
        with pytest.raises(BoundaryError) as caught:
            await task
        assert caught.value.code == "NOT_FOUND"
    asyncio.run(asyncio.wait_for(run(), 5))
