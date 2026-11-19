# Contract: LLM 어댑터와 호출자

## 공개 Python 인터페이스

공개 진입점은 `backend.agent.llm_client`다.

- `load_settings()`는 환경·.env를 읽고 AdapterSettings를 검증한다.
- `create_llm_client(settings, *, http_client=None, auth_provider=None)`는 선택 backend를 고정한다.
- `await client.complete(request: LLMRequest) -> LLMResult`는 정상 완료만 반환하고
  실패는 `LLMError`로 전달한다. 설정 실패도 CONFIG 계열로 구분한다.
- `await client.list_models()`는 명시적인 사전 점검용 모델 목록을 반환한다.
- client는 async context manager로 연결 자원을 닫는다.

T039 진단은 `complete(request, diagnostics=StreamDiagnostics())`로 개수·키 이름만
수집할 수 있다. 실제 SSE를 collector가 처리하기 전에 이벤트 타입별 개수,
added/done 항목 타입별 개수, reasoning 항목의 키 집합·암호화 필드 존재 개수,
completed.output 타입 순서를 기록한다. 값·텍스트·식별자·암호화 내용은 저장하지 않는다.
반환된 output의 타입 순서도 별도로 기록해 completed 스냅샷과 비교한다.
관측 기능은 출력 수집 방식을 변경하지 않는다. SC-001은 2026-11-19 사용자 승인으로
반환 항목 원형 보존·실제 2턴 완료·fixture 정답으로 개정됐다. reasoning 부재는 실패가 아니다.

2026-11-19 추가 진단: completed 응답의
`usage.output_tokens_details.reasoning_tokens`에 한해 `reasoning_tokens_present`와
`reasoning_tokens` 수치를 기록한다. 필드 부재는 false/null, 명시적인 0은 true/0으로
구분한다. 필드가 있어도 null·부적합 값이면 true/null이며 원문을 기록하지 않는다.
수치는 bool이 아닌 0 이상의 int만 허용한다. usage의 다른 값·원문은 기록하지 않는다.

DTO는 [data-model.md](../data-model.md)를 따른다. 소비자별 분기나 SDK 직접 호출은 만들지 않는다.
HTTP client·인증 제공자만 테스트에 주입하며 별도 DI 프레임워크는 도입하지 않는다.

## 공통 wire 계약

양 backend 모두 `POST https://api.openai.com/v1/responses`를 사용한다.
플랜은 선택 profile의 OAuth access token, 예비 방식은 OPENAI_API_KEY를 bearer로 전달한다.
SDK는 `AsyncOpenAI(max_retries=0)`로 만들고 HTTP transport의 재시도도 0회로 둔다.
플랜 인증 제공자는 complete·list_models의 매 요청 전에 유효 토큰을 확인·갱신하고 최신 access token을
그 요청의 bearer로 반영한다. 초기 토큰을 고정한 SDK client가 갱신 후 계속 사용하지 않게 한다.
list_models는 같은 공용 base URL의 GET /models를 사용한다. 플랜의 `models[].slug`와
일반 API의 `data[].id`를 각각 읽어 공통 모델 목록으로 반환한다.

| 요청 필드 | 계약 |
|---|---|
| model | 설정된 공통 모델명; 자동 교체 없음 |
| instructions | 호출자 문자열 그대로; 요청별 runtime context 포함 |
| input | 호출자 전체 input_items 배열 복사본 |
| tools | 아래 campus namespace wrapper 또는 빈 배열 |
| tool_choice | 요청값; 기본 auto |
| store | false |
| stream | true |
| parallel_tool_calls | false; 양 backend의 모든 요청에 명시 |
| include | ["reasoning.encrypted_content"] |
| reasoning | reasoning_effort 및 reasoning_summary 중 지정한 값만 포함; 모두 없으면 생략 |

reasoning_effort는 기본 medium인 low / medium / high 문자열이다(2026-11-19 사용자 요청).
일반 요청과 스모크는 medium을 명시해 전송한다. 호출자의 명시적 값은 우선하며,
명시적 None만 필드를 생략한다. A-04b 진단의 명시적 high는 유지한다.
모델별 지원 여부는 운영자가 확인하며 자동 변경하지 않는다.
이것은 추론 원문·요약을 요청하거나 출력하는 옵션이 아니다.
문자열 이외 값도 요청 전 LLM_INVALID_REQUEST로 거부한다.
reasoning_summary는 None 또는 auto다. auto는 A-04b의 조건부 마지막 1회에만 명시하며
일반 호출의 기본값은 None이다. reasoning.summary로 전달하고 응답 요약 내용은 기록하지 않는다.

추가 요청 인자는 allowlist로 제한한다.
`previous_response_id`, `conversation`, `background`, `max_output_tokens`, `max_tool_calls`,
`metadata`, `moderation`, `multi_agent`, `prompt`, `prompt_cache_retention`, `safety_identifier`,
`temperature`, `top_logprobs`, `top_p`, `truncation`, `user`는 보내지 않는다.
input에 명시적 system message를 받으면 호환성 오류로 처리한다.
임의 hosted tool·search·MCP 도구를 추가하지 않는다.
parallel_tool_calls를 공급자가 거부해도 필드를 제거해 재요청하거나 backend를 자동 전환하지 않는다.
여러 호출이 반환되면 A-01이 기준 설계 6.3의 순서와 승인 제한을 적용한다.

## namespace와 호출 대응

호출자가 넘긴 기존 function 정의를 다음과 같이 포장한다.
이는 전송 예시이며 새로운 업무 툴 등록이나 REST endpoint를 뜻하지 않는다.

```json
{
  "type": "namespace",
  "name": "campus",
  "description": "학사 행정 도구",
  "tools": [
    {
      "type": "function",
      "name": "get_my_grades",
      "description": "가상 성적 조회",
      "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": false},
      "strict": true
    }
  ]
}
```

응답의 `function_call`에서 `call_id`, `name`, `arguments`, `namespace`를 보존한다.
`id`와 `call_id`를 혼동하지 않는다. dispatcher는 namespace가 campus이고 업무 툴이
등록되어 있는지 확인한다. 어댑터는 unknown namespace도 원형 이력에서 삭제하지 않는다.
실행할 수 없는 호출의 안내·반환은 A-01 dispatcher가 담당한다.

호출자는 원래 output 뒤에 다음 결과를 붙인다.

```json
{
  "type": "function_call_output",
  "call_id": "<원래 call_id>",
  "namespace": "campus",
  "name": "get_my_grades",
  "output": "{\"demo_value\":\"가상 조회 결과\"}"
}
```

결과의 namespace·name은 원 호출과 일치시킨다. ToolCall.arguments는 문자열을 보존하고
업무별 입력 검증은 dispatcher에 맡긴다. A-04는 쓰기 툴을 실행하지 않는다.

## 완료와 이력 재생

1. raw stream의 delta는 내부에서만 소비하고 호출자에게 실행 가능한 결과로 게시하지 않는다.
2. `response.completed`와 `event.response.status == completed`를 모두 확인한다.
3. `response.output_item.done`의 완료 항목을 output_index별로 메모리에 보존한다.
   `response.completed`를 확인한 뒤 같은 ID·type·위치의 최종 output 항목을 완료 항목 원형으로
   대체한다. 완료 항목 이벤트가 없는 위치는 최종 response.output을 사용한다.
   모든 항목은 `model_dump(mode="json", by_alias=True, exclude_unset=True, exclude_none=False)`로
   직렬화한다. added/delta 항목은 재생하지 않고 중복·범위 밖 index·ID/type 불일치는 실패 처리한다.
   최종 스냅샷에서 생략될 수 있는 encrypted_content를 완료 항목에서 보존하기 위한 규칙이다.
4. 텍스트·tool call 목록은 projection으로 만든다. opaque reasoning, 확장 필드, null은
   원본 output_items에서 삭제·가공·정렬하지 않는다.
5. 호출자가 기존 input + output_items 전체 + function_call_output을 후속 input으로 전달한다.
   다음 사용자 요청도 누적 이력 뒤에 붙이고 최신 instructions를 별도로 전달한다.
6. 실패한 시도의 delta·부분 output은 이력에 추가하지 않는다. 성공·실패 모두 호출자의
   기존 컨테이너를 수정하지 않는다. 어댑터가 대화 ID별 캐시를 소유하지 않는다.

`response.failed`, `response.incomplete`, `error`, 완료 없는 EOF, 타임아웃·취소는 실패다.
취소 시 stream을 닫고 취소 신호를 상위에 전달한다. 실패 결과를 성공으로 변환하지 않는다.
context manager와 전체 deadline으로 연결을 정리한다.

## 오류 계약

| code | 조건 | retryable / 안내 |
|---|---|---|
| CONFIG_INVALID / CREDENTIALS_MISSING | 설정·선택 자격증명 누락 | false; 설정·로그인 안내 |
| AUTH_REQUIRED / PLAN_DISABLED | 인증 무효·scope 없음·terminal 갱신 실패 | false; 재로그인/동의 안내 |
| AUTH_STORAGE_UNSAFE / AUTH_BUSY | 권한 검증 실패·인증 파일 잠금 충돌 | false; 저장소/다른 프로세스 점검 |
| LLM_USAGE_LIMIT | 429 또는 subscription_sharing_usage_limit_exceeded | false; "사용량 한도에 도달했다" |
| LLM_NOT_ELIGIBLE | 403 또는 subscription_sharing_user_not_eligible | false; 계정·정책 자격 안내 |
| LLM_INVALID_REQUEST | 400, subscription_sharing_unsupported_capability, 잘못된 wire | false; 설정·요청 수정 |
| LLM_UNAVAILABLE | 5xx·subscription_sharing_usage_unavailable·연결 오류 | 스트림 시작 전만 true; 일시 장애 안내 |
| LLM_STREAM_FAILED | response.failed / error | false; 공급자 code가 있으면 위 분류를 먼저 적용 |
| LLM_INCOMPLETE / LLM_INTERRUPTED | incomplete / 완료 없는 EOF | false; 완료 실패 안내 |
| LLM_TIMEOUT | 읽기·전체 요청 제한 | 스트림 시작 전만 true; 일시 장애 안내 |

분류 전에 아래 메타데이터 검증을 적용한다. 분류 우선순위는 유효한 provider_code,
HTTP 상태, terminal event, 전송 오류 순이다. 유효한 provider_code가 없으면 HTTP 상태부터 적용한다.
분류 결과와 별도로 모든 HTTP 429·403은 최종 `retryable=false`로 고정한다.
provider_code가 다른 상태를 뜻해도 이 재시도 금지 규칙을 우선한다. `detail`에서 code를 추측하지 않는다.
오류에는 code·안전한 user_message·retryable·http_status·provider_code·request_id·
error_shape·stream_started만 포함한다. 원문 body·헤더·토큰·암호화된 이력은 로그에 남기지 않는다.
한도 안내에는 ChatGPT Usage 설정 링크를 붙일 수 있지만 잔량·리셋 시각은 추정하지 않는다.

SDK·어댑터는 재시도하지 않는다. retryable=true는 A-03이 docs/SPEC.md 6.4의
총 1회 재시도를 적용할 수 있다는 표시다. 재시도 때도 업무 툴 실행은 어댑터 바깥이다.
실패로 profile·model·backend를 자동 교체하지 않는다.

## 오류 메타데이터 검증

| 필드 | 허용 기준 | 누락·부적합 값 |
|---|---|---|
| provider_code | 문자열·ASCII 1~128자이며 아래 허용 목록과 정확히 일치 | None |
| request_id | 문자열·전체 길이 5~128자이며 `req_[A-Za-z0-9_-]+`에 전체 일치 | None |

provider_code 허용 목록은 이 오류 계약에 등록된 다음 네 값이다.

- `subscription_sharing_usage_limit_exceeded`
- `subscription_sharing_user_not_eligible`
- `subscription_sharing_unsupported_capability`
- `subscription_sharing_usage_unavailable`

대소문자 변환·공백 제거·잘라내기를 하지 않는다. 미등록 코드도 None으로 바꾼다.
거부한 원문은 출력·로그·예외 메시지에 포함하지 않는다.
목록을 확장하려면 이 계약과 오류 분류·테스트를 먼저 함께 갱신한다.

경계 검증은 등록 코드 허용·미등록 코드 거부, request ID 길이 5/128자 허용·129자 거부,
빈 값·문자열 이외 값·공백·CR/LF·잘못된 접두사 거부를 포함한다.
HTTP 429·403과 일시 장애 provider_code가 함께 와도 최종 retryable은 false여야 한다.

## 검증 계약

| 검증 | 증명할 동작 |
|---|---|
| wire | 양 backend의 인증 외 body 동일, parallel_tool_calls=false를 포함한 필수 플래그·namespace, 금지 필드 부재 |
| history | 가짜 암호화 sentinel·복수 reasoning·명시 null·확장 필드·call_id·배열 순서 보존 |
| stream | 분할 인자·혼합 output, done 원형·output 순서·completed 검증, 최종 스냅샷의 encrypted 누락 보완, done 중복/음수/범위 밖 index·ID/type 불일치와 completed 누락 실패, 모든 실패 경로 부분 결과 없음 |
| errors | HTTP/SSE quota·403 각각 요청 1회, 자동 fallback 0회, 비표준 detail·메타데이터 허용 목록/길이/형식·원문 비노출·충돌 시 재시도 금지 |
| isolation | 입력 객체 불변, 별도 호출자 이력 혼합 없음, 빈 이력에 과거 항목 부재 |
| auth refresh | 갱신 후 complete·list_models의 실제 Authorization 헤더가 새 토큰임 |

모든 계약은 MockTransport로 먼저 검증한다. 실제 플랜 2턴 스모크는 SC-001을 별도로 증명한다.
2026-11-17 사용자 지시로 실제 스모크는 chatgpt_plan만 허용한다.
api_key backend의 --live 실행은 외부 요청 전에 status=scope_out·종료 코드 2로 중단한다.
SC-002 실호출 인수는 "범위 외(크레딧 미사용 방침)"로 기록하고 설정 전환 계약은 mock으로 검증한다.
