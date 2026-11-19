import asyncio
from pathlib import Path

import pytest

from backend.agent.llm_client import AdapterSettings, LLMError, LLMRequest, create_llm_client, load_settings


def test_defaults_and_environment_precedence(tmp_path):
    (tmp_path / ".env").write_text("LLM_BACKEND=api_key\nLLM_MODEL=file-model\nOPENAI_API_KEY=FAKE-KEY\n", encoding="utf-8")
    settings = load_settings(root=tmp_path, environ={"LLM_MODEL": "process-model"})
    assert settings.backend == "api_key" and settings.model == "process-model"
    assert settings.token_file == tmp_path / ".local/chatgpt_auth.json"
    assert "FAKE-KEY" not in repr(settings)
    defaults = load_settings(root=tmp_path / "empty", environ={})
    assert (defaults.backend, defaults.model, defaults.profile) == ("chatgpt_plan", "gpt-6.1-sol", "default")
    assert (defaults.connect_timeout, defaults.read_timeout, defaults.request_deadline) == (10, 120, 180)


@pytest.mark.parametrize("kwargs", [{"backend": "unknown"}, {"model": ""}, {"profile": ""},
    {"connect_timeout": 0}, {"read_timeout": -1}, {"request_deadline": float("nan")},
    {"backend": "api_key"}, {"backend": "api_key", "api_key": " "}])
def test_invalid_config(kwargs):
    with pytest.raises(LLMError):
        AdapterSettings(**kwargs)


@pytest.mark.parametrize("kwargs", [{"instructions": ""}, {"input_items": "text"},
    {"input_items": ["text"]}, {"tool_choice": "bad"}, {"input_items": [{"value": float("nan")}]}])
def test_invalid_request_shapes(kwargs):
    with pytest.raises(LLMError):
        LLMRequest(**{"instructions": "demo", "input_items": [], **kwargs})


def test_missing_plan_profile_no_request(wire, request_factory, tmp_path):
    async def run():
        async with create_llm_client(AdapterSettings(token_file=tmp_path / "missing.json"),
                                    http_client=wire.client()) as client:
            await client.complete(request_factory())
    with pytest.raises(LLMError):
        asyncio.run(run())
    assert not wire.requests
