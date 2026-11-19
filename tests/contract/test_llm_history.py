import asyncio
import copy
import json

from backend.agent.llm_client import AdapterSettings, create_llm_client
from conftest import completed, sse


def test_history_round_trip(wire, auth_provider, output_items, request_factory):
    original = copy.deepcopy(output_items)
    wire.replies = [sse([completed(output_items)]), sse([completed()]), sse([completed()])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            first = await client.complete(request_factory())
            assert first.output_items == original
            first.tool_calls[0].name = "projection-only"
            assert first.output_items == original
            result = {"type": "function_call_output", "call_id": "call_1", "namespace": "campus",
                      "name": "get_my_grades", "output": "{\"gpa\":4.2}"}
            history = request_factory().input_items + first.output_items + [result,
                {"role": "user", "content": "이어서 알려줘"}]
            await client.complete(request_factory(input_items=history, instructions="demo_date=2027-01-20"))
            await client.complete(request_factory(input_items=[]))
    asyncio.run(run())
    second = json.loads(wire.requests[1].content)
    assert second["input"][1:3] == original
    assert second["input"][3]["call_id"] == "call_1"
    assert second["instructions"] == "demo_date=2027-01-20"
    assert json.loads(wire.requests[2].content)["input"] == []


def test_multiple_and_absent_reasoning(wire, auth_provider, output_items, request_factory):
    output_items.insert(1, {"type": "reasoning", "id": "rs_2", "summary": [], "encrypted_content": None})
    output_items[-1]["namespace"] = "future_namespace"
    wire.replies = [sse([completed(output_items)]), sse([completed()])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            assert (await client.complete(request_factory())).output_items == output_items
            assert (await client.complete(request_factory())).output_items == []
    asyncio.run(run())


def test_unknown_output_type_is_not_dropped(wire, auth_provider, request_factory):
    items = [{"type": "future_output", "id": "future_1", "nested": [None, {"x": 1}]}]
    wire.replies = [sse([completed(items)])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            assert (await client.complete(request_factory())).output_items == items
    asyncio.run(run())
