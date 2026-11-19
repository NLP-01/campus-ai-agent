import asyncio
import copy
import httpx2

import pytest

from backend.agent.llm_client import AdapterSettings, LLMError, create_llm_client
from conftest import completed, sse


def test_only_final_authoritative_output(wire, auth_provider, output_items, request_factory):
    wire.replies = [sse([
        {"type": "response.function_call_arguments.delta", "sequence_number": 1,
         "item_id": "fc_item", "output_index": 1, "delta": "{broken"},
        completed(output_items),
    ])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            return await client.complete(request_factory())
    result = asyncio.run(run())
    assert result.output_items == output_items
    assert result.tool_calls[0].arguments == "{}"
    assert result.tool_calls[0].call_id == "call_1"


def test_completed_reasoning_item_preserved_when_final_snapshot_omits_encryption(wire, auth_provider, output_items, request_factory):
    final = copy.deepcopy(output_items)
    final[0]["encrypted_content"] = None
    events = [{"type": "response.output_item.done", "sequence_number": 1,
               "output_index": 0, "item": output_items[0]}, completed(final)]
    wire.replies = [sse(events)]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            return await client.complete(request_factory())
    assert asyncio.run(run()).output_items == output_items


def test_done_items_keep_raw_values_and_output_order(wire, auth_provider, output_items, request_factory):
    final = copy.deepcopy(output_items)
    final[0]["encrypted_content"] = None
    final[1]["arguments"] = '{"snapshot_only":true}'
    wire.replies = [sse([
        {"type": "response.output_item.done", "sequence_number": 1,
         "output_index": 1, "item": output_items[1]},
        {"type": "response.output_item.done", "sequence_number": 2,
         "output_index": 0, "item": output_items[0]},
        completed(final),
    ])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            return await client.complete(request_factory())
    result = asyncio.run(run())
    assert result.output_items == output_items
    assert result.tool_calls[0].arguments == output_items[1]["arguments"]


@pytest.mark.parametrize("mismatch", ["duplicate_index", "negative_index", "out_of_range", "id", "type"])
def test_inconsistent_done_items_fail_without_mutating_input(mismatch, wire, auth_provider, output_items, request_factory):
    item = copy.deepcopy(output_items[0])
    index = {"negative_index": -1, "out_of_range": len(output_items)}.get(mismatch, 0)
    if mismatch == "id":
        item["id"] = "rs_other"
    elif mismatch == "type":
        item["type"] = "future_output"
    event = {"type": "response.output_item.done", "sequence_number": 1,
             "output_index": index, "item": item}
    events = [event, copy.deepcopy(event)] if mismatch == "duplicate_index" else [event]
    wire.replies = [sse(events + [completed(output_items)])]
    request = request_factory()
    original = copy.deepcopy(request)
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            return await client.complete(request)
    with pytest.raises(LLMError) as caught:
        asyncio.run(run())
    assert caught.value.code == "LLM_STREAM_FAILED"
    assert not caught.value.retryable
    assert request == original
    assert len(wire.requests) == 1


def test_done_without_completed_is_interrupted(wire, auth_provider, output_items, request_factory):
    wire.replies = [sse([{"type": "response.output_item.done", "sequence_number": 1,
                          "output_index": 0, "item": output_items[0]}])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            return await client.complete(request_factory())
    with pytest.raises(LLMError) as caught:
        asyncio.run(run())
    assert caught.value.code == "LLM_INTERRUPTED"
    assert not caught.value.retryable


@pytest.mark.parametrize("events", [[], [completed(status="in_progress")]])
def test_no_completed_result_on_invalid_terminal(events, wire, auth_provider, request_factory):
    wire.replies = [sse(events)]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            return await client.complete(request_factory())
    with pytest.raises(LLMError):
        asyncio.run(run())


@pytest.mark.parametrize("event,code", [("response.incomplete", "LLM_INCOMPLETE"),
                                      ("error", "LLM_STREAM_FAILED")])
def test_failed_terminal(event, code, wire, auth_provider, request_factory):
    payload = completed(event=event, status="incomplete") if event != "error" else {
        "type": "error", "code": "unknown", "message": "FAKE-SECRET", "param": None, "sequence_number": 1}
    wire.replies = [sse([payload])]
    request = request_factory()
    before = copy.deepcopy(request)
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.complete(request)
    with pytest.raises(LLMError) as caught:
        asyncio.run(run())
    assert caught.value.code == code
    assert not caught.value.retryable
    assert request == before


class SlowStream(httpx2.AsyncByteStream):
    def __init__(self): self.closed = False
    async def __aiter__(self):
        yield b'data: {"type":"response.created","sequence_number":0,"response":{"id":"resp_test","output":[]}}\n\n'
        await asyncio.sleep(10)
    async def aclose(self): self.closed = True


def test_deadline_discards_partial_and_closes(wire, auth_provider, request_factory):
    stream = SlowStream()
    wire.replies = [httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=stream)]
    async def run():
        async with create_llm_client(AdapterSettings(request_deadline=0.05), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            await client.complete(request_factory())
    with pytest.raises(LLMError) as caught:
        asyncio.run(run())
    assert caught.value.code == "LLM_TIMEOUT" and not caught.value.retryable
    assert stream.closed


def test_cancel_propagates_and_closes(wire, auth_provider, request_factory):
    stream = SlowStream()
    wire.replies = [httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=stream)]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            task = asyncio.create_task(client.complete(request_factory()))
            await asyncio.sleep(0.05)
            task.cancel()
            with pytest.raises(asyncio.CancelledError): await task
    asyncio.run(run())
    assert stream.closed
