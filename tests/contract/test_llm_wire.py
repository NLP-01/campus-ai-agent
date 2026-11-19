import asyncio
import copy
import json

import pytest

from backend.agent.llm_client import AdapterSettings, LLMError, create_llm_client
from conftest import completed, sse


def test_optional_summary_only_when_explicit(wire, auth_provider, request_factory):
    from backend.agent.llm_client import LLMRequest
    base = request_factory()
    request = LLMRequest(base.instructions, base.input_items, base.tools,
                         reasoning_effort="high", reasoning_summary="auto")
    wire.replies = [sse([completed()])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.complete(request)
    asyncio.run(run())
    assert json.loads(wire.requests[0].content)["reasoning"] == {"effort": "high", "summary": "auto"}


@pytest.mark.parametrize("backend", ["chatgpt_plan", "api_key"])
def test_explicit_reasoning_effort(backend, wire, auth_provider, request_factory):
    from backend.agent.llm_client import LLMRequest
    base = request_factory()
    request = LLMRequest(base.instructions, base.input_items, base.tools, reasoning_effort="high")
    wire.replies = [sse([completed()])]
    async def run():
        async with create_llm_client(AdapterSettings(backend=backend, api_key="FAKE-KEY"),
                                    http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.complete(request)
    asyncio.run(run())
    assert json.loads(wire.requests[0].content)["reasoning"] == {"effort": "high"}


@pytest.mark.parametrize("effort", ["unregistered", [], {}, 1])
def test_invalid_reasoning_effort_rejected(effort, request_factory):
    from backend.agent.llm_client import LLMRequest
    base = request_factory()
    with pytest.raises(LLMError):
        LLMRequest(base.instructions, base.input_items, reasoning_effort=effort)


@pytest.mark.parametrize("backend,catalog", [
    ("chatgpt_plan", {"models": [{"slug": "gpt-6.1-sol", "visibility": "list", "display_name": "Sol"}]}),
    ("api_key", {"data": [{"id": "gpt-6.1-sol"}]}),
])
def test_catalog(backend, catalog, wire, auth_provider):
    import httpx2
    wire.replies = [httpx2.Response(200, json=catalog)]
    async def run():
        settings = AdapterSettings(backend=backend, api_key="FAKE-KEY")
        async with create_llm_client(settings, http_client=wire.client(), auth_provider=auth_provider) as client:
            return await client.list_models()
    models = asyncio.run(run())
    assert models[0]["id"] == "gpt-6.1-sol"
    assert str(wire.requests[0].url) == "https://api.openai.com/v1/models"


def test_backends_body_identical(wire, auth_provider, request_factory):
    wire.replies = [sse([completed()]), sse([completed()])]
    async def run(backend):
        async with create_llm_client(AdapterSettings(backend=backend, api_key="FAKE-KEY"),
                                    http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.complete(request_factory())
    asyncio.run(run("chatgpt_plan"))
    asyncio.run(run("api_key"))
    assert json.loads(wire.requests[0].content) == json.loads(wire.requests[1].content)
    assert all(json.loads(request.content)["parallel_tool_calls"] is False for request in wire.requests)
    assert wire.requests[1].headers["authorization"] == "Bearer FAKE-KEY"


def test_latest_bearer_for_every_operation(wire, request_factory):
    import httpx2
    tokens = iter(["FAKE-OLD", "FAKE-NEW"])
    async def token():
        return next(tokens)
    wire.replies = [sse([completed()]), httpx2.Response(200, json={"models": []})]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=token) as client:
            await client.complete(request_factory())
            await client.list_models()
    asyncio.run(run())
    assert [r.headers["authorization"] for r in wire.requests] == ["Bearer FAKE-OLD", "Bearer FAKE-NEW"]


def test_plan_wire(wire, auth_provider, request_factory):
    request = request_factory()
    original = copy.deepcopy(request)
    wire.replies = [sse([completed()])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            return await client.complete(request)
    asyncio.run(run())
    http = wire.requests[0]
    body = json.loads(http.content)
    assert str(http.url) == "https://api.openai.com/v1/responses"
    assert http.headers["authorization"] == "Bearer FAKE-OAUTH-SECRET"
    assert set(body) == {"model", "instructions", "input", "tools", "tool_choice", "store", "stream", "parallel_tool_calls", "include", "reasoning"}
    assert body["reasoning"] == {"effort": "medium"}
    assert body["store"] is False and body["stream"] is True
    assert body["parallel_tool_calls"] is False
    assert body["include"] == ["reasoning.encrypted_content"]
    assert body["instructions"] == request.instructions
    assert body["input"] == request.input_items
    assert body["tools"] == [{"type": "namespace", "name": "campus",
                              "description": "학사 행정 도구", "tools": request.tools}]
    assert request == original


@pytest.mark.parametrize("kind", ["duplicate", "system", "hosted"])
def test_invalid_request_never_sends(kind, wire, auth_provider, request_factory):
    request = request_factory()
    if kind == "duplicate":
        request.tools *= 2
    elif kind == "system":
        request.input_items.insert(0, {"type": "message", "role": "system", "content": "unsafe"})
    else:
        request.tools = [{"type": "web_search"}]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            await client.complete(request)
    with pytest.raises(LLMError, match="요청"):
        asyncio.run(run())
    assert not wire.requests
