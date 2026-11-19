import asyncio
import json

import httpx2
import pytest

from backend.agent.llm_client import AdapterSettings, StreamDiagnostics, create_llm_client
from conftest import completed, sse
from scripts.smoke_llm_adapter import run_diagnostic
from test_smoke_llm_adapter import answer


@pytest.mark.parametrize("details,present,expected", [
    (None, False, None), ({}, False, None),
    ({"reasoning_tokens": 0}, True, 0), ({"reasoning_tokens": 7}, True, 7),
    ({"reasoning_tokens": None}, True, None),
    ({"reasoning_tokens": -1}, True, None),
    ({"reasoning_tokens": True}, True, None),
    ({"reasoning_tokens": "FAKE-SECRET"}, True, None),
])
def test_only_reasoning_token_presence_and_safe_count(details, present, expected, wire, auth_provider, request_factory, recwarn):
    event = completed()
    event["response"]["usage"] = {
        "input_tokens": 1, "output_tokens": 2, "total_tokens": 3,
        "output_tokens_details": details, "private_extension": "FAKE-SECRET",
    }
    wire.replies = [sse([event])]
    trace = StreamDiagnostics()
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.complete(request_factory(), diagnostics=trace)
    asyncio.run(run())
    data = trace.as_dict()
    assert data["reasoning_tokens_present"] is present
    assert data["reasoning_tokens"] == expected
    assert "FAKE-SECRET" not in json.dumps(data)
    assert "private_extension" not in json.dumps(data)
    assert not recwarn


def test_absent_usage_does_not_imply_zero(wire, auth_provider, request_factory):
    wire.replies = [sse([completed()])]
    trace = StreamDiagnostics()
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.complete(request_factory(), diagnostics=trace)
    asyncio.run(run())
    assert trace.as_dict()["reasoning_tokens_present"] is False
    assert trace.as_dict()["reasoning_tokens"] is None


def test_event_counts_and_reasoning_keys_without_values(wire, auth_provider, output_items, request_factory):
    trace = StreamDiagnostics()
    events = [
        {"type": "response.output_item.added", "sequence_number": 0,
         "output_index": 0, "item": output_items[0]},
        {"type": "response.output_item.done", "sequence_number": 1,
         "output_index": 0, "item": output_items[0]},
        completed(output_items),
    ]
    wire.replies = [sse(events)]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.complete(request_factory(), diagnostics=trace)
    asyncio.run(run())
    data = trace.as_dict()
    assert data["event_counts"] == {event["type"]: 1 for event in events}
    assert data["reasoning_counts"] == {"added": 1, "done": 1, "completed": 1}
    assert data["reasoning_encrypted_counts"] == {"added": 1, "done": 1, "completed": 1}
    assert "encrypted_content" in data["reasoning_keys"]["done"]
    assert data["completed_output_types"] == ["reasoning", "function_call"]
    assert data["returned_output_types"] == ["reasoning", "function_call"]
    assert "FAKE-ENCRYPTED" not in json.dumps(data)
    assert "rs_1" not in json.dumps(data)


def test_missing_reasoning_still_sends_original_second_turn(wire, auth_provider, output_items):
    calls = output_items[1:]
    wire.replies = [sse([completed(calls)]), sse([completed(answer())])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            return await run_diagnostic(client)
    report = asyncio.run(run())
    assert len(wire.requests) == 2
    assert report["completed_requests"] == 2
    assert report["replay_equal"] and report["fixture_answer_verified"]
    assert report["encrypted_items_present"] is False
    assert report["sc001_verified"] is True
    assert report["turns"][0]["reasoning_counts"] == {"added": 0, "done": 0, "completed": 0}
    assert report["turns"][0]["completed_output_types"] == ["function_call"]
    assert all(r["store"] is False and r["reasoning_effort"] == "medium"
               and r["include_keys"] == ["reasoning.encrypted_content"] for r in report["requests"])
    for forbidden in ("FAKE-OAUTH", "call_1", "A04-DEMO", "future_extension", "arguments"):
        assert forbidden not in json.dumps(report)


def test_second_turn_failure_only_records_code(wire, auth_provider, output_items):
    wire.replies = [sse([completed(output_items[1:])]),
                    httpx2.Response(400, json={"error": {"code": "invalid_request_error",
                                                         "message": "FAKE-SECRET reasoning missing"}})]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            return await run_diagnostic(client)
    report = asyncio.run(run())
    assert len(wire.requests) == 2
    assert report["completed_requests"] == 1
    assert report["error_code"] == "LLM_INVALID_REQUEST"
    assert "FAKE-SECRET" not in json.dumps(report)
    assert "user_message" not in report and "provider_code" not in report
