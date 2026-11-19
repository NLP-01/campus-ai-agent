import asyncio
import json

import httpx2
import pytest

from backend.agent.llm_client import (AdapterSettings, LLMError, create_llm_client,
    safe_provider_code, safe_request_id)
from conftest import completed, sse


@pytest.mark.parametrize("status,provider,expected", [
    (429, None, "LLM_USAGE_LIMIT"), (403, None, "LLM_NOT_ELIGIBLE"),
    (400, None, "LLM_INVALID_REQUEST"), (401, None, "AUTH_REQUIRED"),
    (503, None, "LLM_UNAVAILABLE"),
    (429, "subscription_sharing_usage_unavailable", "LLM_UNAVAILABLE"),
])
def test_http_error(status, provider, expected, wire, auth_provider, request_factory):
    body = {"error": {"code": provider, "message": "FAKE-SECRET"}} if provider else {"detail": "FAKE-SECRET"}
    wire.replies = [httpx2.Response(status, json=body, headers={"x-request-id": "req_safe"})]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.complete(request_factory())
    with pytest.raises(LLMError) as caught:
        asyncio.run(run())
    exc = caught.value
    assert exc.code == expected
    assert exc.http_status == status and exc.request_id == "req_safe"
    assert exc.retryable is (status >= 500)
    assert len(wire.requests) == 1
    assert "FAKE-SECRET" not in repr(exc) + json.dumps(exc.as_dict())
    assert not hasattr(exc, "output_items")


@pytest.mark.parametrize("code,expected", [
    ("subscription_sharing_usage_limit_exceeded", "LLM_USAGE_LIMIT"),
    ("subscription_sharing_user_not_eligible", "LLM_NOT_ELIGIBLE"),
    ("subscription_sharing_usage_unavailable", "LLM_UNAVAILABLE"),
    ("FAKE-SECRET", "LLM_STREAM_FAILED"),
])
def test_sse_error(code, expected, wire, auth_provider, request_factory):
    event = completed(event="response.failed", status="failed")
    event["response"]["error"] = {"code": code, "message": "FAKE-SECRET"}
    wire.replies = [sse([event])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.complete(request_factory())
    with pytest.raises(LLMError) as caught:
        asyncio.run(run())
    assert caught.value.code == expected
    assert caught.value.stream_started and not caught.value.retryable
    assert len(wire.requests) == 1
    assert "FAKE-SECRET" not in json.dumps(caught.value.as_dict())


@pytest.mark.parametrize("value", [None, "", 1, {}, [], "req_", "req_x\n", " req_x", "req_ x", "wrong_x", "req_" + "x" * 125])
def test_bad_request_id(value):
    assert safe_request_id(value) is None


@pytest.mark.parametrize("length", [5, 128])
def test_request_id_boundaries(length):
    value = "req_" + "x" * (length - 4)
    assert safe_request_id(value) == value


@pytest.mark.parametrize("value", [None, "", 1, {}, [], "fake", "x" * 129,
    "subscription_sharing_usage_limit_exceeded\n", "SUBSCRIPTION_SHARING_USAGE_LIMIT_EXCEEDED"])
def test_bad_provider_code(value):
    assert safe_provider_code(value) is None


@pytest.mark.parametrize("code", ["subscription_sharing_usage_limit_exceeded", "subscription_sharing_user_not_eligible",
    "subscription_sharing_usage_unavailable", "subscription_sharing_unsupported_capability"])
def test_registered_provider_codes(code):
    assert safe_provider_code(code) == code


def test_model_catalog_quota(wire, auth_provider):
    wire.replies = [httpx2.Response(429, json={"detail": "FAKE-SECRET"})]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(), auth_provider=auth_provider) as client:
            await client.list_models()
    with pytest.raises(LLMError) as caught:
        asyncio.run(run())
    assert caught.value.code == "LLM_USAGE_LIMIT" and not caught.value.retryable
    assert len(wire.requests) == 1
