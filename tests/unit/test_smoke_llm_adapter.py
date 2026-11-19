import asyncio
import json

import pytest

from backend.agent.llm_client import AdapterSettings, LLMError, create_llm_client
from conftest import completed, sse
from scripts.smoke_llm_adapter import main, run_smoke


def test_api_live_is_outside_scope(monkeypatch, capsys):
    from scripts import smoke_llm_adapter as smoke
    monkeypatch.setattr(smoke, "load_settings", lambda: AdapterSettings(backend="api_key", api_key="FAKE-KEY"))
    def forbidden(*args, **kwargs): raise AssertionError("Paid inference must not start")
    monkeypatch.setattr(smoke, "create_llm_client", forbidden)
    assert main(["--live"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "scope_out"


def answer():
    return [{"type": "message", "id": "msg_1", "role": "assistant", "status": "completed",
             "content": [{"type": "output_text", "annotations": [],
                          "text": json.dumps({"fixture_marker": "A04-DEMO-420-18", "gpa": 4.2,
                                              "earned_credits": 18})}]}]


def test_smoke_round_trip(wire, auth_provider, output_items):
    wire.replies = [sse([completed(output_items)]), sse([completed(answer())])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            return await run_smoke(client)
    summary = asyncio.run(run())
    assert summary["completed_requests"] == 2
    assert summary["replay_equal"] and summary["fixture_answer_verified"]
    assert "FAKE-ENCRYPTED" not in repr(summary)
    assert len(wire.requests) == 2
    assert json.loads(wire.requests[0].content)["tool_choice"] == "auto"
    assert all(json.loads(request.content)["reasoning"] == {"effort": "medium"}
               for request in wire.requests)


def test_missing_encryption_preserves_output_and_completes(wire, auth_provider, output_items):
    output_items[0]["encrypted_content"] = None
    wire.replies = [sse([completed(output_items)]), sse([completed(answer())])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            return await run_smoke(client)
    result = asyncio.run(run())
    assert result["encrypted_items_present"] is False
    assert result["completed_requests"] == 2
    assert result["replay_equal"] and result["fixture_answer_verified"]
    assert len(wire.requests) == 2


def test_invalid_final_json_keeps_completed_count(wire, auth_provider, output_items):
    invalid = answer()
    invalid[0]["content"][0]["text"] = "malformed JSON"
    wire.replies = [sse([completed(output_items)]), sse([completed(invalid)])]
    async def run():
        async with create_llm_client(AdapterSettings(), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            await run_smoke(client)
    with pytest.raises(LLMError) as caught:
        asyncio.run(run())
    diagnostics = caught.value.as_dict()["acceptance"]
    assert diagnostics["completed_requests"] == 2
    assert diagnostics["encrypted_items_present"] is True
    assert caught.value.stream_started is True


def test_without_live_never_calls(capsys):
    assert main([]) == 2
    assert "not_run" in capsys.readouterr().out
