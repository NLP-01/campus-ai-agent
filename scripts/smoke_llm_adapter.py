"""Explicit, bounded live acceptance. No database or business writes."""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
from decimal import Decimal, InvalidOperation

from backend.agent.llm_client import LLMError, LLMRequest, StreamDiagnostics, create_llm_client, load_settings

FIXTURE = {"fixture_marker": "A04-DEMO-420-18", "term_id": "2026-1", "gpa": 4.20,
           "earned_credits": 18, "is_mock": True}
TOOL = {"type": "function", "name": "get_my_grades", "description": "가상 학생 A의 성적 조회",
        "parameters": {"type": "object", "properties": {}, "required": [],
                       "additionalProperties": False}, "strict": True}
INSTRUCTIONS = ("로컬 가상 데이터 연결 검증이다. demo_date=2026-11-16, 현재 학기=2026-2, 다음 학기=2027-1. "
                "반드시 성적 툴을 사용한다. 결과를 받으면 툴 값만 사용해 JSON 객체로 "
                "fixture_marker, gpa, earned_credits를 그대로 반환한다. 코드 펜스나 부연 설명은 넣지 않는다.")


class SmokeFailure(LLMError):
    def __init__(self, stage, completed_requests, *, encrypted=False, tool_call_count=0, reasoning_items=0):
        super().__init__("LLM_INCOMPLETE", stream_started=completed_requests > 0)
        self.diagnostics = {"stage": stage, "completed_requests": completed_requests,
                            "encrypted_items_present": bool(encrypted), "tool_call_count": tool_call_count,
                            "reasoning_items": reasoning_items}

    def as_dict(self):
        return {**super().as_dict(), "acceptance": self.diagnostics}


async def run_smoke(client, *, diagnostics=None):
    sent = []
    completed_requests = 0
    encrypted = False
    async def observe(request):
        if request.url.path.endswith("/responses"):
            body = json.loads(request.content)
            sent.append(body)
            if diagnostics is not None:
                diagnostics["requests"].append({
                    "body_keys": sorted(body),
                    "include_keys": [key for key in ("reasoning.encrypted_content",)
                                     if key in body.get("include", [])],
                    "store": body.get("store"), "reasoning_keys": sorted(body.get("reasoning", {})),
                    "reasoning_effort": body.get("reasoning", {}).get("effort"),
                })
    async def complete(request):
        if diagnostics is None:
            return await client.complete(request)
        trace = StreamDiagnostics()
        try:
            return await client.complete(request, diagnostics=trace)
        finally:
            diagnostics["turns"].append(trace.as_dict())
    client.http.event_hooks.setdefault("request", []).append(observe)
    try:
        history = [{"role": "user", "content": "학생 A의 2026-1 가상 성적을 조회해 줘."}]
        first = await complete(LLMRequest(INSTRUCTIONS, history, [copy.deepcopy(TOOL)], "auto"))
        completed_requests = 1
        if diagnostics is not None:
            diagnostics["completed_requests"] = completed_requests
        encrypted = any(item.get("type") == "reasoning"
                        and isinstance(item.get("encrypted_content"), str) and item["encrypted_content"]
                        for item in first.output_items)
        if diagnostics is not None:
            diagnostics["encrypted_items_present"] = bool(encrypted)
        if len(first.tool_calls) != 1:
            raise SmokeFailure("encryption_or_call_count", 1, encrypted=encrypted, tool_call_count=len(first.tool_calls),
                               reasoning_items=sum(item.get("type") == "reasoning" for item in first.output_items))
        call = first.tool_calls[0]
        if call.name != TOOL["name"] or call.namespace != "campus" or json.loads(call.arguments) != {}:
            raise SmokeFailure("tool_identity", 1, encrypted=encrypted, tool_call_count=1)
        history = history + copy.deepcopy(first.output_items) + [{
            "type": "function_call_output", "call_id": call.call_id, "name": call.name,
            "namespace": call.namespace, "output": json.dumps(FIXTURE, ensure_ascii=False)}]
        second = await complete(LLMRequest(INSTRUCTIONS, history, [copy.deepcopy(TOOL)], "none"))
        completed_requests = 2
        if diagnostics is not None:
            diagnostics["completed_requests"] = completed_requests
        if second.tool_calls or len(sent) != 2 or sent[1]["input"] != history:
            raise SmokeFailure("replay_or_extra_call", 2, encrypted=encrypted, tool_call_count=len(second.tool_calls))
        if diagnostics is not None:
            diagnostics["replay_equal"] = True
        data = json.loads(second.output_text)
        if (not isinstance(data, dict) or data.get("fixture_marker") != FIXTURE["fixture_marker"]
                or Decimal(str(data.get("gpa"))) != Decimal("4.20")
                or data.get("earned_credits") != 18):
            raise SmokeFailure("fixture_answer", 2, encrypted=encrypted)
        if diagnostics is not None:
            diagnostics["fixture_answer_verified"] = True
            diagnostics["sc001_verified"] = True
            return diagnostics
        return {"backend": client.settings.backend, "model": client.settings.model,
                "completed_requests": 2, "encrypted_items_present": bool(encrypted),
                "replay_equal": True, "fixture_answer_verified": True,
                "request_ids": [first.request_id, second.request_id]}
    except (ValueError, TypeError, KeyError, InvalidOperation):
        raise SmokeFailure("fixture_json_or_arguments", completed_requests, encrypted=encrypted) from None
    finally:
        client.http.event_hooks["request"].remove(observe)


async def run_diagnostic(client):
    report = {"requests": [], "turns": [], "completed_requests": 0,
              "encrypted_items_present": False, "replay_equal": False,
              "fixture_answer_verified": False, "sc001_verified": False}
    try:
        await run_smoke(client, diagnostics=report)
    except LLMError as exc:
        report["error_code"] = exc.code
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="가상 읽기 툴을 이용한 실제 연결 2턴 검증")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--diagnose", action="store_true", help="개수·키 이름만 기록하는 T039 2턴 진단")
    args = parser.parse_args(argv)
    if not args.live:
        print(json.dumps({"status": "not_run", "reason": "--live required"}))
        return 2
    try:
        settings = load_settings()
        if settings.backend != "chatgpt_plan":
            print(json.dumps({"status": "scope_out", "reason": "범위 외(크레딧 미사용 방침)"}, ensure_ascii=False))
            return 2
        async def run():
            async with create_llm_client(settings) as client:
                return await run_diagnostic(client) if args.diagnose else await run_smoke(client)
        summary = asyncio.run(run())
        print(json.dumps(summary, ensure_ascii=False))
        return 2 if "error_code" in summary else 0
    except LLMError as exc:
        print(json.dumps({"error_code": exc.code} if args.diagnose else exc.as_dict(), ensure_ascii=False))
        return 3 if exc.retryable else 2
    except KeyboardInterrupt:
        print(json.dumps({"status": "cancelled"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
