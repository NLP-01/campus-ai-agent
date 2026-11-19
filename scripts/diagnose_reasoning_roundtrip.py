"""A-04b: bounded live reasoning replay; stores metadata only, never content."""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import time
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN, InvalidOperation
from pathlib import Path

from backend.agent.llm_client import (
    LLMError, LLMRequest, StreamDiagnostics, create_llm_client, load_settings, PROJECT_ROOT,
)
from scripts.smoke_llm_adapter import TOOL

FIXTURE = {"source": "DEMO_ASSUMPTION", "is_mock": True, "courses": [
    {"course_id": "repeat_old", "credits": 3, "grade_point": "2.0", "abandoned": False},
    {"course_id": "repeat_new", "credits": 3, "grade_point": "4.5", "abandoned": False, "replaces": "repeat_old"},
    {"course_id": "abandoned", "credits": 2, "grade_point": "3.0", "abandoned": True},
    {"course_id": "course_3", "credits": 3, "grade_point": "3.5", "abandoned": False},
    {"course_id": "course_4", "credits": 2, "grade_point": "4.0", "abandoned": False},
    {"course_id": "course_5", "credits": 1, "grade_point": "2.0", "abandoned": False},
]}
EXPECTED = {"gpa": "3.77", "counted_credits": 9, "included_count": 4, "excluded_count": 2}
INSTRUCTIONS = (
    "연결 진단용 가상 과제다. demo_date=2026-11-16, 현재 학기=2026-2, 다음 학기=2027-1. "
    "반드시 get_my_grades로 6개 과목을 먼저 조회한다. replaces가 참조하는 이전 과목과 "
    "abandoned=true 과목을 제외한다. 나머지 credits*grade_point 합을 credits 합으로 나누고 "
    "소수 셋째 자리부터 버려 두 자리 평점을 구한다. 반올림하지 않는다. "
    "툴 결과를 받은 뒤 gpa, counted_credits, included_count, excluded_count만 갖는 JSON을 반환한다. "
    "추론 원문이나 부연 설명을 출력하지 않는다. 실제 학사 판정이 아닌 고정 가상 데이터 진단이다."
)


def fixture_answer():
    replaced = {item["replaces"] for item in FIXTURE["courses"] if "replaces" in item}
    included = [item for item in FIXTURE["courses"]
                if not item["abandoned"] and item["course_id"] not in replaced]
    credits = sum(item["credits"] for item in included)
    points = sum(Decimal(item["grade_point"]) * item["credits"] for item in included)
    return {"gpa": str((points / credits).quantize(Decimal(".01"), rounding=ROUND_DOWN)),
            "counted_credits": credits, "included_count": len(included),
            "excluded_count": len(FIXTURE["courses"]) - len(included)}


def diagnostic_settings(settings):
    return replace(settings, connect_timeout=300, read_timeout=300, request_deadline=300)


class TimelineDiagnostics(StreamDiagnostics):
    def __init__(self):
        super().__init__()
        self.started = time.monotonic()
        self.timeline = []
        self.first_output_item_added = None

    def observe(self, event):
        observed = {"event_type": event.type,
                    "elapsed_ms": round((time.monotonic() - self.started) * 1000),
                    "arrived_at_utc": datetime.now(timezone.utc).isoformat()}
        if event.type in {"response.output_item.added", "response.output_item.done"}:
            observed["item_type"] = (event.item.get("type") if isinstance(event.item, dict)
                                     else getattr(event.item, "type", None))
        self.timeline.append(observed)
        if event.type == "response.output_item.added" and self.first_output_item_added is None:
            self.first_output_item_added = observed.copy()
        super().observe(event)

    def as_dict(self):
        return {**super().as_dict(), "timeline": copy.deepcopy(self.timeline),
                "first_output_item_added": copy.deepcopy(self.first_output_item_added)}


def _reasoning(items):
    return [item for item in items if item.get("type") == "reasoning"]


def _encrypted(items):
    return sum(isinstance(item.get("encrypted_content"), str) and bool(item["encrypted_content"])
               for item in _reasoning(items))


def _correct(text):
    try:
        data = json.loads(text)
        return (isinstance(data, dict) and Decimal(str(data.get("gpa"))) == Decimal(EXPECTED["gpa"])
                and all(data.get(key) == value for key, value in EXPECTED.items() if key != "gpa"))
    except (ValueError, TypeError, InvalidOperation):
        return False


async def run_probe(client, *, on_update=None):
    report = {"request_count": 0, "completed_requests": 0, "fixture_course_count": 6,
              "timeout_seconds": {"connect": client.settings.connect_timeout,
                                  "read": client.settings.read_timeout, "overall": client.settings.request_deadline},
              "turns": [], "request_options": [], "summary_attempted": False,
              "reasoning_items_observed": 0, "reasoning_items_replayed": 0,
              "encrypted_items_replayed": 0, "roundtrip_verified": False,
              "replay_equal": True, "fixture_answer_verified": False}
    if client.settings.backend != "chatgpt_plan" or fixture_answer() != EXPECTED:
        report["error_code"] = "CONFIG_INVALID"
        return report
    history = [{"role": "user", "content": "조회한 6과목에서 재수강 이전 성적과 포기 과목을 빼고 평점을 계산해 줘."}]
    expected_input = None
    observed_input_equal = False

    def update():
        if on_update:
            on_update(report)

    async def observe_request(request):
        nonlocal observed_input_equal
        if request.url.path.endswith("/responses"):
            body = json.loads(request.content)
            observed_input_equal = body.get("input") == expected_input
            options = body.get("reasoning", {})
            report["request_options"].append({"body_keys": sorted(body),
                "store": body.get("store"), "reasoning_effort": options.get("effort"),
                "reasoning_summary_auto": options.get("summary") == "auto",
                "include_has_encrypted_content": "reasoning.encrypted_content" in body.get("include", [])})

    async def send(*, summary=False):
        nonlocal expected_input, observed_input_equal
        if report["request_count"] >= 3:
            raise LLMError("LLM_INVALID_REQUEST")
        expected_input = copy.deepcopy(history)
        observed_input_equal = False
        report["request_count"] += 1
        report["summary_attempted"] |= summary
        update()
        trace = TimelineDiagnostics()
        try:
            result = await client.complete(LLMRequest(INSTRUCTIONS, copy.deepcopy(history), [copy.deepcopy(TOOL)],
                "auto" if report["request_count"] == 1 else "none", "high", "auto" if summary else None),
                diagnostics=trace)
        finally:
            report["turns"].append(trace.as_dict())
            update()
        report["completed_requests"] += 1
        if not observed_input_equal:
            report["replay_equal"] = False
            raise LLMError("LLM_INCOMPLETE", stream_started=True)
        report["reasoning_items_observed"] += len(_reasoning(result.output_items))
        report["reasoning_items_replayed"] += len(_reasoning(expected_input))
        report["encrypted_items_replayed"] += _encrypted(expected_input)
        update()
        return result

    client.http.event_hooks.setdefault("request", []).append(observe_request)
    try:
        first = await send()
        if len(first.tool_calls) != 1:
            raise LLMError("LLM_INCOMPLETE", stream_started=True)
        call = first.tool_calls[0]
        if call.name != TOOL["name"] or call.namespace != "campus" or json.loads(call.arguments) != {}:
            raise LLMError("LLM_INVALID_REQUEST", stream_started=True)
        history += copy.deepcopy(first.output_items) + [{"type": "function_call_output",
            "call_id": call.call_id, "name": call.name, "namespace": call.namespace,
            "output": json.dumps(FIXTURE, ensure_ascii=False)}]
        second = await send()
        if second.tool_calls or not _correct(second.output_text):
            raise LLMError("LLM_INCOMPLETE", stream_started=True)
        report["fixture_answer_verified"] = True
        if report["reasoning_items_replayed"]:
            report["roundtrip_verified"] = True
            return report
        history += copy.deepcopy(second.output_items) + [{"role": "user",
            "content": "동일한 제외·가중평균·절사 규칙으로 검산하고 같은 JSON 필드만 반환해 줘."}]
        third = await send(summary=report["reasoning_items_observed"] == 0)
        if third.tool_calls or not _correct(third.output_text):
            report["fixture_answer_verified"] = False
            raise LLMError("LLM_INCOMPLETE", stream_started=True)
        report["roundtrip_verified"] = report["reasoning_items_replayed"] > 0
    except LLMError as exc:
        report["error_code"] = exc.code
    except (ValueError, TypeError, KeyError):
        report["error_code"] = "LLM_INVALID_REQUEST"
    finally:
        client.http.event_hooks["request"].remove(observe_request)
        update()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="A-04b 추론 항목 왕복, 실호출 최대 3회")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)
    if not args.live:
        print(json.dumps({"request_count": 0, "live_requested": False}))
        return 2
    report = {"request_count": 0}
    try:
        settings = diagnostic_settings(load_settings())
        if settings.backend != "chatgpt_plan":
            raise LLMError("CONFIG_INVALID")
        folder = PROJECT_ROOT / ".local"
        folder.mkdir(exist_ok=True)
        gate = folder / "a04b-live.started"
        try:
            with gate.open("x", encoding="utf-8") as stream:
                stream.write("max_model_requests=3\n")
        except FileExistsError:
            print(json.dumps({"error_code": "A04B_ALREADY_RUN", "request_count": 0}))
            return 2
        path = folder / "a04b-diagnostic.json"
        def save(value):
            temporary = path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(path)
        async def run():
            async with create_llm_client(settings) as client:
                return await run_probe(client, on_update=save)
        report = asyncio.run(run())
        save(report)
    except LLMError as exc:
        report["error_code"] = exc.code
    except OSError:
        report["error_code"] = "CONFIG_INVALID"
    except KeyboardInterrupt:
        report["error_code"] = "LLM_INTERRUPTED"
    # The full report contains only metadata; CLI emits a compact subset.
    compact = {key: value for key, value in report.items() if key not in {"turns", "request_options"}}
    compact["turns"] = [{key: turn[key] for key in ("first_output_item_added", "reasoning_counts",
                        "reasoning_tokens_present", "reasoning_tokens")} for turn in report.get("turns", [])]
    print(json.dumps(compact, ensure_ascii=False))
    return 0 if report.get("roundtrip_verified") else 2


if __name__ == "__main__":
    raise SystemExit(main())
