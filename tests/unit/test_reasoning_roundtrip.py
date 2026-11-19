import asyncio
import copy
import json

import httpx2
import pytest

from backend.agent.llm_client import AdapterSettings, create_llm_client
from conftest import completed, sse
from scripts.diagnose_reasoning_roundtrip import EXPECTED, fixture_answer, diagnostic_settings, run_probe, main


def answer():
    return {"type": "message", "id": "msg_diagnostic", "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "annotations": [], "text": json.dumps(EXPECTED)}]}


def test_fixture_and_isolated_timeouts():
    assert fixture_answer() == EXPECTED
    assert EXPECTED["gpa"] == "3.77" and EXPECTED["counted_credits"] == 9
    original = AdapterSettings()
    changed = diagnostic_settings(original)
    assert (changed.connect_timeout, changed.read_timeout, changed.request_deadline) == (300, 300, 300)
    assert (original.connect_timeout, original.read_timeout, original.request_deadline) == (10, 120, 180)


def execute(wire, auth_provider):
    async def run():
        async with create_llm_client(diagnostic_settings(AdapterSettings()), http_client=wire.client(),
                                    auth_provider=auth_provider) as client:
            return await run_probe(client)
    return asyncio.run(run())


def test_first_reasoning_replayed_and_timed(wire, auth_provider, output_items):
    output_items[0]["summary"] = [{"type": "summary_text", "text": "FAKE-SUMMARY-CONTENT"}]
    added = {"type": "response.output_item.added", "sequence_number": 0,
             "output_index": 0, "item": output_items[0]}
    wire.replies = [sse([added, completed(output_items)]), sse([completed([answer()])])]
    report = execute(wire, auth_provider)
    assert report["request_count"] == 2 and report["roundtrip_verified"] is True
    assert report["fixture_answer_verified"] is True
    assert report["encrypted_items_replayed"] == 1
    replay = json.loads(wire.requests[1].content)["input"]
    assert replay[1:3] == output_items
    first = report["turns"][0]["first_output_item_added"]
    assert first["item_type"] == "reasoning" and first["elapsed_ms"] >= 0
    assert first["arrived_at_utc"].endswith("+00:00")
    assert "FAKE-ENCRYPTED" not in json.dumps(report)
    assert "FAKE-SUMMARY-CONTENT" not in json.dumps(report)


def test_zero_reasoning_adds_summary_once_then_stops(wire, auth_provider, output_items):
    wire.replies = [sse([completed(output_items[1:])]), sse([completed([answer()])]),
                    sse([completed([answer()])])]
    report = execute(wire, auth_provider)
    assert len(wire.requests) == report["request_count"] == 3
    assert report["roundtrip_verified"] is False
    assert report["fixture_answer_verified"] is True
    assert report["summary_attempted"] is True
    bodies = [json.loads(request.content) for request in wire.requests]
    assert "summary" not in bodies[0]["reasoning"] and "summary" not in bodies[1]["reasoning"]
    assert bodies[2]["reasoning"] == {"effort": "high", "summary": "auto"}
    assert "A04" not in json.dumps(report)


def test_reasoning_first_seen_on_second_is_replayed_on_third(wire, auth_provider, output_items):
    second = [copy.deepcopy(output_items[0]), answer()]
    wire.replies = [sse([completed(output_items[1:])]), sse([completed(second)]),
                    sse([completed([answer()])])]
    report = execute(wire, auth_provider)
    assert report["roundtrip_verified"] is True and report["request_count"] == 3
    assert report["summary_attempted"] is False
    third_input = json.loads(wire.requests[2].content)["input"]
    assert third_input[3:5] == second


def test_summary_only_observation_never_claims_roundtrip(wire, auth_provider, output_items):
    wire.replies = [sse([completed(output_items[1:])]), sse([completed([answer()])]),
                    sse([completed([output_items[0], answer()])])]
    report = execute(wire, auth_provider)
    assert report["reasoning_items_observed"] == 1
    assert report["roundtrip_verified"] is False and report["request_count"] == 3


def test_failure_never_retries_or_prints_body(wire, auth_provider):
    wire.replies = [httpx2.Response(403, json={"detail": "FAKE-SECRET"})]
    report = execute(wire, auth_provider)
    assert report["request_count"] == 1 and report["error_code"] == "LLM_NOT_ELIGIBLE"
    assert "FAKE-SECRET" not in json.dumps(report)


def test_timeout_stops_with_code_and_reserved_request_count(wire, auth_provider):
    wire.replies = [httpx2.ReadTimeout("FAKE-SECRET")]
    report = execute(wire, auth_provider)
    assert report["request_count"] == 1 and report["error_code"] == "LLM_TIMEOUT"
    assert len(wire.requests) == 1 and report["roundtrip_verified"] is False
    assert "FAKE-SECRET" not in json.dumps(report)


def test_no_live_no_external_request(capsys):
    assert main([]) == 2
    assert json.loads(capsys.readouterr().out)["request_count"] == 0
