"""The application's sole Responses API boundary; business tools never run here."""
from __future__ import annotations

import copy
import asyncio
import inspect
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
import httpx2
import openai

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BASE_URL = "https://api.openai.com/v1"
PROVIDER_CODES = {
    "subscription_sharing_usage_limit_exceeded": "LLM_USAGE_LIMIT",
    "subscription_sharing_user_not_eligible": "LLM_NOT_ELIGIBLE",
    "subscription_sharing_unsupported_capability": "LLM_INVALID_REQUEST",
    "subscription_sharing_usage_unavailable": "LLM_UNAVAILABLE",
}
MESSAGES = {
    "CONFIG_INVALID": "연결 설정을 확인해 주세요.",
    "CREDENTIALS_MISSING": "선택한 연결 방식의 자격증명을 준비해 주세요.",
    "AUTH_REQUIRED": "본인 계정으로 다시 로그인해 주세요.",
    "PLAN_DISABLED": "이 등록에는 ChatGPT 플랜 사용 권한이 없습니다.",
    "AUTH_STORAGE_UNSAFE": "인증 저장소의 형식과 사용자 전용 접근 권한을 확인해 주세요.",
    "AUTH_BUSY": "다른 인증 작업이 진행 중입니다. 완료 후 다시 시도해 주세요.",
    "LLM_USAGE_LIMIT": "사용량 한도에 도달했다",
    "LLM_NOT_ELIGIBLE": "선택한 계정 또는 정책에서 플랜 사용이 허용되지 않습니다.",
    "LLM_INVALID_REQUEST": "모델과 요청 설정을 확인해 주세요.",
    "LLM_UNAVAILABLE": "일시적으로 응답할 수 없습니다.",
    "LLM_STREAM_FAILED": "응답 처리에 실패했습니다.",
    "LLM_INCOMPLETE": "응답이 완료되지 않았습니다.",
    "LLM_INTERRUPTED": "완료 전에 연결이 종료됐습니다.",
    "LLM_TIMEOUT": "응답 대기 시간이 초과됐습니다.",
}


class LLMError(Exception):
    """Only safe, normalized diagnostics may cross this boundary."""

    def __init__(self, code: str, *, retryable: bool = False,
                 http_status: int | None = None, provider_code: str | None = None,
                 request_id: str | None = None, error_shape: str | None = None,
                 stream_started: bool = False):
        self.code = code if code in MESSAGES else "LLM_STREAM_FAILED"
        self.user_message = MESSAGES[self.code]
        self.retryable = bool(retryable) and http_status not in {429, 403}
        self.http_status = http_status
        self.provider_code = safe_provider_code(provider_code)
        self.request_id = safe_request_id(request_id)
        self.error_shape = error_shape if error_shape in {"error", "detail", "structured", "unknown"} else None
        self.stream_started = stream_started
        super().__init__(self.user_message)

    def as_dict(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in (
            "code", "user_message", "retryable", "http_status", "provider_code",
            "request_id", "error_shape", "stream_started")}


@dataclass(frozen=True)
class AdapterSettings:
    backend: str = "chatgpt_plan"
    model: str = "gpt-6.1-sol"
    token_file: Path = field(default_factory=lambda: PROJECT_ROOT / ".local/chatgpt_auth.json")
    profile: str = "default"
    api_key: str | None = field(default=None, repr=False)
    connect_timeout: float = 10
    read_timeout: float = 120
    request_deadline: float = 180

    def __post_init__(self):
        if (self.backend not in {"chatgpt_plan", "api_key"}
                or not isinstance(self.model, str) or not self.model.strip()
                or not isinstance(self.profile, str) or not self.profile.strip()
                or any(not isinstance(value, (int, float)) or not 0 < value < float("inf")
                       for value in (self.connect_timeout, self.read_timeout, self.request_deadline))):
            raise LLMError("CONFIG_INVALID")
        path = Path(self.token_file)
        object.__setattr__(self, "token_file", path if path.is_absolute() else PROJECT_ROOT / path)
        if self.backend == "api_key" and (not isinstance(self.api_key, str) or not self.api_key.strip()):
            raise LLMError("CREDENTIALS_MISSING")


def load_settings(*, root: Path | None = None,
                  environ: dict[str, str] | None = None) -> AdapterSettings:
    root = root or PROJECT_ROOT
    values = {**dotenv_values(root / ".env"), **(os.environ if environ is None else environ)}
    token_path = Path(values.get("CHATGPT_TOKEN_FILE") or ".local/chatgpt_auth.json")
    return AdapterSettings(
        backend=values.get("LLM_BACKEND", "chatgpt_plan"),
        model=values.get("LLM_MODEL", "gpt-6.1-sol"),
        token_file=token_path if token_path.is_absolute() else root / token_path,
        profile=values.get("CHATGPT_PROFILE", "default"),
        api_key=values.get("OPENAI_API_KEY"),
    )


@dataclass
class LLMRequest:
    instructions: str
    input_items: list[dict[str, Any]]
    tools: list[dict[str, Any]] = field(default_factory=list)
    tool_choice: str = "auto"
    reasoning_effort: str | None = "medium"
    reasoning_summary: str | None = None

    def __post_init__(self):
        if (not isinstance(self.instructions, str) or not self.instructions.strip()
                or not isinstance(self.input_items, list)
                or any(not isinstance(item, dict) for item in self.input_items)
                or not isinstance(self.tools, list)
                or self.tool_choice not in {"auto", "none", "required"}
                or self.reasoning_effort is not None and (
                    not isinstance(self.reasoning_effort, str)
                    or self.reasoning_effort not in {"low", "medium", "high"})
                or self.reasoning_summary is not None and self.reasoning_summary != "auto"):
            raise LLMError("LLM_INVALID_REQUEST")
        try:
            json.dumps([self.input_items, self.tools], allow_nan=False)
        except (TypeError, ValueError):
            raise LLMError("LLM_INVALID_REQUEST") from None


@dataclass
class ToolCall:
    call_id: str
    name: str
    arguments: str
    namespace: str | None = None


@dataclass
class LLMResult:
    response_id: str
    output_items: list[dict[str, Any]] = field(repr=False)
    output_text: str
    tool_calls: list[ToolCall]
    usage: dict[str, Any] | None = None
    request_id: str | None = None


class StreamDiagnostics:
    """Counts and schema names only; never retains response values or identifiers."""

    def __init__(self):
        self.event_counts = {}
        self.item_type_counts = {"added": {}, "done": {}}
        self.reasoning_counts = dict.fromkeys(("added", "done", "completed"), 0)
        self.reasoning_keys = {key: set() for key in self.reasoning_counts}
        self.reasoning_encrypted_counts = self.reasoning_counts.copy()
        self.completed_output_types = []
        self.returned_output_types = []
        self.reasoning_tokens_present = False
        self.reasoning_tokens = None

    def _reasoning(self, source, item):
        if item.get("type") == "reasoning":
            self.reasoning_counts[source] += 1
            self.reasoning_keys[source].update(item.keys())
            value = item.get("encrypted_content")
            self.reasoning_encrypted_counts[source] += int(isinstance(value, str) and bool(value))

    def observe(self, event):
        kind = event.type
        self.event_counts[kind] = self.event_counts.get(kind, 0) + 1
        if kind in {"response.output_item.added", "response.output_item.done"}:
            source = kind.rsplit(".", 1)[1]
            raw = event.item
            item = raw if isinstance(raw, dict) else raw.model_dump(
                mode="json", by_alias=True, exclude_unset=True, exclude_none=False)
            item_type = item.get("type", "unknown")
            counts = self.item_type_counts[source]
            counts[item_type] = counts.get(item_type, 0) + 1
            self._reasoning(source, item)
        elif kind == "response.completed":
            usage = event.response.usage
            details = usage.get("output_tokens_details") if isinstance(usage, dict) else getattr(
                usage, "output_tokens_details", None)
            if details is not None:
                keys = details.keys() if isinstance(details, dict) else details.model_fields_set
                self.reasoning_tokens_present = "reasoning_tokens" in keys
                value = details.get("reasoning_tokens") if isinstance(details, dict) else getattr(
                    details, "reasoning_tokens", None)
                if self.reasoning_tokens_present and type(value) is int and value >= 0:
                    self.reasoning_tokens = value
            for raw in event.response.output:
                item = raw if isinstance(raw, dict) else raw.model_dump(
                    mode="json", by_alias=True, exclude_unset=True, exclude_none=False)
                self.completed_output_types.append(item.get("type", "unknown"))
                self._reasoning("completed", item)

    def as_dict(self):
        return copy.deepcopy({
            "event_counts": self.event_counts, "item_type_counts": self.item_type_counts,
            "reasoning_counts": self.reasoning_counts,
            "reasoning_keys": {key: sorted(value) for key, value in self.reasoning_keys.items()},
            "reasoning_encrypted_counts": self.reasoning_encrypted_counts,
            "completed_output_types": self.completed_output_types,
            "returned_output_types": self.returned_output_types,
            "reasoning_tokens_present": self.reasoning_tokens_present,
            "reasoning_tokens": self.reasoning_tokens,
        })


def safe_provider_code(value: Any) -> str | None:
    return value if isinstance(value, str) and value.isascii() and 1 <= len(value) <= 128 and value in PROVIDER_CODES else None


def safe_request_id(value: Any) -> str | None:
    return value if isinstance(value, str) and 5 <= len(value) <= 128 and re.fullmatch(r"req_[A-Za-z0-9_-]+", value) else None


def _json_body(response):
    try:
        return response.json()
    except (ValueError, TypeError):
        return None


def _failure(body=None, *, status=None, request_id=None, event=None, started=False):
    shape = "unknown"
    error = None
    if isinstance(body, dict):
        shape = "error" if "error" in body else "detail" if "detail" in body else "structured"
        error = body.get("error", body)
    provider = safe_provider_code(error.get("code") if isinstance(error, dict) else None)
    if provider:
        code = PROVIDER_CODES[provider]
    elif status == 429:
        code = "LLM_USAGE_LIMIT"
    elif status == 403:
        code = "LLM_NOT_ELIGIBLE"
    elif status == 401:
        code = "AUTH_REQUIRED"
    elif status is not None and 400 <= status < 500:
        code = "LLM_INVALID_REQUEST"
    elif status is not None and status >= 500:
        code = "LLM_UNAVAILABLE"
    elif event == "response.incomplete":
        code = "LLM_INCOMPLETE"
    elif event in {"response.failed", "error"}:
        code = "LLM_STREAM_FAILED"
    else:
        code = "LLM_UNAVAILABLE"
    return LLMError(code, retryable=code == "LLM_UNAVAILABLE" and not started,
                    http_status=status, provider_code=provider, request_id=request_id,
                    error_shape=shape, stream_started=started)


def _body(request: LLMRequest, settings: AdapterSettings) -> dict[str, Any]:
    request.__post_init__()
    names = []
    for tool in request.tools:
        if (not isinstance(tool, dict) or tool.get("type") != "function"
                or not isinstance(tool.get("name"), str) or not tool["name"]):
            raise LLMError("LLM_INVALID_REQUEST")
        names.append(tool["name"])
    if (len(set(names)) != len(names)
            or any(item.get("role") == "system" for item in request.input_items)
            or request.tool_choice == "required" and not names):
        raise LLMError("LLM_INVALID_REQUEST")
    body = {"model": settings.model, "instructions": request.instructions,
            "input": copy.deepcopy(request.input_items),
            "tools": [{"type": "namespace", "name": "campus", "description": "학사 행정 도구",
                       "tools": copy.deepcopy(request.tools)}] if names else [],
            "tool_choice": request.tool_choice, "store": False, "stream": True,
            "parallel_tool_calls": False,
            "include": ["reasoning.encrypted_content"]}
    reasoning = {}
    if request.reasoning_effort is not None:
        reasoning["effort"] = request.reasoning_effort
    if request.reasoning_summary is not None:
        reasoning["summary"] = request.reasoning_summary
    if reasoning:
        body["reasoning"] = reasoning
    return body


class LLMClient:
    def __init__(self, settings, *, http_client=None, auth_provider=None):
        self.settings = settings
        self.http = http_client or httpx2.AsyncClient(
            timeout=httpx2.Timeout(settings.read_timeout, connect=settings.connect_timeout),
            transport=httpx2.AsyncHTTPTransport(retries=0), trust_env=False)
        self.auth_provider = auth_provider

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.http.aclose()

    async def _token(self):
        if self.settings.backend == "api_key":
            return self.settings.api_key
        if self.auth_provider is None:
            from .chatgpt_auth import ChatGPTAuth
            self.auth_provider = ChatGPTAuth(self.settings, http_client=self.http).get_access_token
        value = self.auth_provider()
        value = await value if inspect.isawaitable(value) else value
        if not isinstance(value, str) or not value.strip():
            raise LLMError("AUTH_REQUIRED")
        return value

    async def list_models(self):
        try:
            async with asyncio.timeout(self.settings.request_deadline):
                token = await self._token()
                response = await self.http.get(BASE_URL + "/models", headers={"Authorization": "Bearer " + token})
                if response.status_code >= 400:
                    raise _failure(_json_body(response), status=response.status_code,
                                   request_id=response.headers.get("x-request-id"))
                data = response.json()
            if self.settings.backend == "chatgpt_plan":
                return [{"id": item["slug"], "display_name": item.get("display_name", item["slug"])}
                        for item in data["models"] if item.get("visibility") == "list"]
            return [{"id": item["id"], "display_name": item["id"]} for item in data["data"]]
        except (TimeoutError, httpx2.TimeoutException):
            raise LLMError("LLM_TIMEOUT", retryable=True) from None
        except httpx2.HTTPError:
            raise LLMError("LLM_UNAVAILABLE", retryable=True) from None
        except (ValueError, KeyError, TypeError):
            raise LLMError("LLM_UNAVAILABLE") from None

    async def complete(self, request: LLMRequest, *, diagnostics: StreamDiagnostics | None = None) -> LLMResult:
        body = _body(request, self.settings)
        started = False
        try:
            async with asyncio.timeout(self.settings.request_deadline):
                token = await self._token()
                sdk = openai.AsyncOpenAI(api_key=token, base_url=BASE_URL, max_retries=0,
                                         http_client=self.http)
                stream = await sdk.responses.create(**body)
                started = True
                done_items = {}
                async with stream:
                    async for event in stream:
                        started = True
                        if diagnostics is not None:
                            diagnostics.observe(event)
                        if event.type == "response.output_item.done":
                            index = event.output_index
                            if not isinstance(index, int) or index < 0 or index in done_items:
                                raise LLMError("LLM_STREAM_FAILED", stream_started=True)
                            item = event.item
                            done_items[index] = copy.deepcopy(item) if isinstance(item, dict) else item.model_dump(
                                mode="json", by_alias=True, exclude_unset=True, exclude_none=False)
                        if event.type == "response.completed":
                            if event.response.status != "completed":
                                raise LLMError("LLM_INCOMPLETE", stream_started=True)
                            output = [copy.deepcopy(item) if isinstance(item, dict) else
                                      item.model_dump(mode="json", by_alias=True,
                                                      exclude_unset=True, exclude_none=False)
                                      for item in event.response.output]
                            for index, item in done_items.items():
                                if (index >= len(output) or item.get("type") != output[index].get("type")
                                        or item.get("id") != output[index].get("id")):
                                    raise LLMError("LLM_STREAM_FAILED", stream_started=True)
                                output[index] = item
                            if diagnostics is not None:
                                diagnostics.returned_output_types = [item.get("type", "unknown") for item in output]
                            calls = [ToolCall(call_id=item["call_id"], name=item["name"],
                                              arguments=item["arguments"], namespace=item.get("namespace"))
                                     for item in output if item.get("type") == "function_call"]
                            if any(not call.call_id or not isinstance(call.arguments, str) for call in calls):
                                raise LLMError("LLM_STREAM_FAILED", stream_started=True)
                            text = "".join(part.get("text", "") for item in output
                                           if item.get("type") == "message" for part in item.get("content", [])
                                           if part.get("type") == "output_text")
                            usage = event.response.usage
                            return LLMResult(event.response.id, output, text, calls,
                                usage.model_dump(mode="json", exclude_unset=True, warnings=False) if usage else None,
                                safe_request_id(stream.response.headers.get("x-request-id")))
                        if event.type in {"response.failed", "response.incomplete", "error"}:
                            error = getattr(getattr(event, "response", None), "error", None)
                            error = error.model_dump(mode="json", exclude_unset=True) if error else None
                            raise _failure({"error": error}, event=event.type, started=True,
                                           request_id=stream.response.headers.get("x-request-id"))
                raise LLMError("LLM_INTERRUPTED", stream_started=started)
        except LLMError:
            raise
        except (TimeoutError, openai.APITimeoutError, httpx2.TimeoutException):
            raise LLMError("LLM_TIMEOUT", retryable=not started, stream_started=started) from None
        except openai.APIStatusError as exc:
            raise _failure(exc.body, status=exc.status_code, request_id=exc.response.headers.get("x-request-id"),
                           started=started) from None
        except openai.APIConnectionError:
            raise LLMError("LLM_UNAVAILABLE", retryable=not started, stream_started=started) from None
        except openai.APIError as exc:
            raise _failure(exc.body, event="error", started=started) from None
        except httpx2.HTTPError:
            raise LLMError("LLM_UNAVAILABLE", retryable=not started, stream_started=started) from None
        except (KeyError, ValueError, TypeError, AttributeError):
            raise LLMError("LLM_STREAM_FAILED", stream_started=started) from None


def create_llm_client(settings: AdapterSettings, *, http_client=None, auth_provider=None) -> LLMClient:
    return LLMClient(settings, http_client=http_client, auth_provider=auth_provider)
