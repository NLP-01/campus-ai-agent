# Data Model: A-04 LLM 어댑터

이 문서의 모델은 Python 런타임 값과 로컬 인증 파일이다.
학사 DB의 테이블·학생 데이터·action_drafts 스키마를 추가하거나 변경하지 않는다.

## 1. AdapterSettings

| 필드 | 형식 / 기본값 | 검증 |
|---|---|---|
| backend | chatgpt_plan / api_key; 기본 chatgpt_plan | 다른 값은 CONFIG_INVALID |
| model | 문자열; 후보 gpt-6.1-sol | 빈 값 거부; 사전 catalog 점검은 운영자 명시 실행 |
| token_file | 로컬 경로; .local/chatgpt_auth.json | 읽기·쓰기 전 보호·형식 검사 |
| profile | 문자열; default | status·models·추론의 활성 등록; CHATGPT_PROFILE로 선택 |
| api_key | 비밀 문자열 | api_key 방식에서 필수; repr·로그 제외 |
| connect_timeout | 10초 | 양수; SDK/HTTP 설정으로 전달 |
| read_timeout | 120초 | 양수; 스트림 읽기 제한 |
| request_deadline | 180초 | 전체 모델 요청 시간 제한 |

환경변수와 `.env`의 관계는 [인증·설정 계약](contracts/auth-cli.md)을 따른다.
base URL은 공식 공용 endpoint로 고정하며 임의 프록시 설정을 제공하지 않는다.

## 2. LLMRequest

| 필드 | 형식 | 의미 |
|---|---|---|
| instructions | 비어 있지 않은 문자열 | 호출자가 생성한 현재 요청 지침·demo_date·학기 정보 |
| input_items | JSON 객체 배열 | 사용자 입력·과거 output·툴 결과를 순서대로 포함 |
| tools | function 정의 배열 | 호출자가 소유한 업무 툴 정의; 이름 중복 거부 |
| tool_choice | auto / none / required | 기본 auto; 최소 스모크의 첫 요청도 auto이며 실제 호출 1개를 검사 |
| reasoning_effort | low / medium / high / None | 기본 medium을 wire에 전달; 명시적 None은 생략; A-04b 진단만 high 명시 |
| reasoning_summary | auto / None | 기본 None은 생략; A-04b 조건부 마지막 1회에만 auto |

요청 입력은 복사본으로 취급한다. 어댑터는 호출자의 컨테이너를 수정하지 않는다.
`instructions`는 input의 system message로 바꾸지 않는다.
툴의 입력 스키마와 식별자는 기존 등록을 따르고 namespace 전송 포장만 추가한다.

## 3. LLMResult와 ToolCall

| 모델 / 필드 | 의미 |
|---|---|
| LLMResult.response_id | 진단용 ID; 다음 요청의 previous_response_id로 사용하지 않음 |
| LLMResult.output_items | done 완료 항목과 최종 output을 LLM 계약대로 결합한 전체 JSON output; completed 후만 반환 |
| LLMResult.output_text | output_text 표시용 projection; 이력 재생에 쓰지 않음 |
| LLMResult.tool_calls | function_call의 읽기용 목록; 임의 실행 권한 없음 |
| LLMResult.usage | 공급자가 제공한 사용량의 선택적 값; 없으면 추정하지 않음 |
| ToolCall.call_id | 툴 결과 대응용 필수 식별자; item.id와 구분 |
| ToolCall.namespace | campus 또는 공급자가 반환한 원 값 |
| ToolCall.name | 기존 업무 툴 이름; namespace 접두사를 합치지 않음 |
| ToolCall.arguments | 원 JSON 문자열; 업무 검증·파싱은 dispatcher 책임 |

`output_items`는 opaque reasoning과 알 수 없는 확장 필드·명시적 null도 보존한다.
읽기용 projection 변경이 원본 이력을 바꾸어서는 안 된다. 출력의 순서·값·호출 관계로
무손실을 비교하며 원래 HTTP JSON의 공백·키 정렬을 재현할 필요는 없다.

## 4. LLMError

필드: `code`, `user_message`, `retryable`, `http_status?`, `provider_code?`,
`request_id?`, `error_shape?`, `stream_started`.
오류는 typed exception이며 성공 결과·부분 output을 포함하지 않는다.
`provider_code`는 문자열·ASCII 1~128자이며
[오류 계약의 허용 목록](contracts/llm-adapter.md#오류-메타데이터-검증)에 정확히 일치할 때만 보존한다.
`request_id`는 문자열·전체 길이 5~128자이며 `req_[A-Za-z0-9_-]+`에 전체 일치할 때만 보존한다.
누락·부적합 값은 `None`으로 바꾸고 잘라내거나 공백을 제거해 보존하지 않는다.
거부한 원문·토큰·응답 body·authorize URL은 출력·로그·예외 메시지에서 제외한다.
유효한 provider_code가 없으면 HTTP 상태·terminal event·전송 오류 순으로 분류한다.
HTTP 429·403은 provider_code와 충돌해도 최종 `retryable=false`다.
[오류 표](contracts/llm-adapter.md#오류-계약)가 code·재시도 의미를 정의한다.

## 5. CredentialRegistry (보호된 JSON, schema_version=1)

| 필드 | 의미 |
|---|---|
| schema_version | 형식 검증용 버전; 미지원 버전 거부 |
| ext_agent_host_id | 같은 호스트에서 계속 재사용하는 무작위 UUID 기반 ID |
| profiles | profile label에서 CredentialRecord로 연결되는 사전 |
| pending_registrations | 검증 전 issued client ID를 보존하는 등록 목록; 활성 인증으로 사용하지 않음 |

PendingRegistration은 `profile_label`, `client_id`, `ext_agent_host_id`, `created_at`만 가진다.
state를 검증한 신규 callback의 issued ID를 코드 교환 전에 보호 저장한다.
code·PKCE verifier·nonce·토큰은 이 레코드에 저장하지 않는다.
교환 실패·코드 만료 후에는 같은 issued ID로 새 OAuth 시도를 시작할 수 있다.
ID token·신원·scope 검증이 끝나야 CredentialRecord로 승격하고 pending 항목을 제거한다.
pending 등록만으로 추론하거나 기존 활성 profile을 교체할 수 없다.

CredentialRecord 필드:

- `issuer`, `subject`: 검증된 계정 신원. 이메일을 신원 키로 쓰지 않는다.
- `client_id`: 발급받은 ID; dynamic_agent_client 저장 금지.
- `email?`: 검증된 표시용 정보; 진단 로그에는 포함하지 않는다.
- `id_token`, `access_token`, `refresh_token`: 비밀; repr·출력·로그 제외.
- `token_type`: Bearer; 그 밖의 유형은 거부.
- `scopes`: 실제 부여된 문자열 목록; 계획 사용 scope가 없으면 PLAN_DISABLED.
- `expires_at`, `saved_at`: 실제 UTC 시각; demo_date와 무관.

관계: 한 host에 여러 등록을 분리 저장할 수 있으며, 런타임은 설정으로 선택한 profile 하나만 쓴다.
`login --profile LABEL`은 로그인 저장 대상만 지정하며, 생략 시 CHATGPT_PROFILE,
그 환경값도 없으면 default를 사용한다. 명시적으로 빈 LABEL은 CONFIG_INVALID로 거부한다.
로그인 성공은 CHATGPT_PROFILE·.env·활성 등록을 변경하지 않는다.
반환 신원과 선택 등록이 다르면 덮어쓰지 않고 별도 profile 로그인을 안내한다.
같은 토큰 세션의 갱신·저장은 OS 잠금으로 직렬화하고, 잠금 후 파일을 다시 읽는다.
리셋용 가상 DB 시드는 인증 registry나 host ID를 초기화하지 않는다.

## 6. 생명주기

- 인증: ABSENT → AUTHORIZING → READY 또는 PLAN_DISABLED.
  코드 교환 전 issued ID만 받은 상태는 REGISTRATION_PENDING이며 아직 계정 인증이 아니다.
- 갱신: READY → REFRESHING → READY. 만료 60초 전부터 갱신한다.
- 갱신의 terminal invalid-grant 계열 → REAUTH_REQUIRED. 사용할 수 없는 토큰만 제거하고
  host·issued client·검증된 등록 관계는 유지한다.
- 일시적 인증 네트워크 오류 → 연결 오류. 기존 유효 등록을 지우지 않는다.
- 응답: CREATED → RECEIVING → COMPLETED만 LLMResult를 반환한다.
  FAILED / INCOMPLETE / INTERRUPTED / TIMEOUT은 LLMError로 종료한다.
- 이력: 호출자 메모리에 요청과 LLM 계약의 done/최종 output 선택 규칙으로 수집한 output을 추가한다. completed 확인 전에는 추가하지 않는다.
  A-01의 새 대화·로그아웃·프로세스 종료는 그 메모리를 지운다.
  A-04에는 대화 저장소·초안 상태 전이를 구현하지 않는다.

실제 wire 필드와 인증 처리 순서는 [LLM 계약](contracts/llm-adapter.md),
[인증 계약](contracts/auth-cli.md)을 따른다.
