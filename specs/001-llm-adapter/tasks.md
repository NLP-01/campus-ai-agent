---
description: "A-04 LLM 어댑터의 사용자 시나리오별 구현·검증 작업"
---

# Tasks: A-04 LLM 어댑터

**Input**: `specs/001-llm-adapter/`의 설계 문서
**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [LLM 계약](contracts/llm-adapter.md),
[인증 계약](contracts/auth-cli.md), [quickstart.md](quickstart.md),
[헌장](../../.specify/memory/constitution.md)
**Created**: 2026-11-17

**Tests**: spec.md FR-016·각 Independent Test와 헌장 VI가 요구하므로 테스트 작업을 포함한다.
사용자 시나리오의 테스트를 먼저 작성하고 해당 기능 미구현으로 실패하는지 확인한 뒤 구현한다.
오프라인 테스트는 실제 토큰·학교 DB·인터넷을 사용하지 않는다.
**Organization**: US1(P1), US2(P1), US3(P2), US4(P2) 순서로 구성한다.
이 명령은 작업 목록만 생성하며 아래 구현·설치·인증·실제 호출은 실행하지 않는다.

## Format: `[ID] [P?] [Story] Description`

각 작업은 미완료 체크박스, 연속 ID, 선택적 [P], 시나리오별 [USn], 정확한 파일 경로를 갖는다.
[P]는 아래 명시된 선행 작업이 끝난 상태에서 다른 파일의 작업과 병렬 진행할 수 있음을 뜻한다.
같은 파일을 수정하는 작업은 ID·명시 의존성 순서로 진행한다. 파일 경로는 프로젝트 루트 기준이다.
작업의 완료 표시는 구현과 해당 검증을 마쳤을 때만 갱신한다.

## Path Conventions

- 애플리케이션 모듈: `backend/agent/llm_client.py`, `backend/agent/chatgpt_auth.py`.
- 명시 실행 CLI: `scripts/chatgpt_login.py`, `scripts/smoke_llm_adapter.py`.
- 검증: `tests/unit/`, `tests/contract/`, 공통 가상 응답은 `tests/conftest.py`.
- 설계·인수 기록: `specs/001-llm-adapter/quickstart.md`.
- 이번 기능은 REST endpoint·학사 DB·업무 툴 레지스트리·프론트를 생성하지 않는다.

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: 비밀 제외를 먼저 적용하고 Python 3.14 기반의 최소 패키지·의존성을 준비한다.

- [X] T001 `C:/dev/campus-ai-agent/.gitignore`에 `.env`, `.local/`, 토큰·lock·temp, DB·로그·가상환경·Python 캐시·프론트 소스와 빌드 산출물 제외 규칙을 작성하고 `.env.example`은 추적 가능하게 한다. Git 초기화·커밋·원격 공개는 수행하지 않는다.
- [X] T002 [P] `backend/__init__.py`, `backend/agent/__init__.py`, `scripts/__init__.py`와 `tests/unit/`, `tests/contract/`를 준비해 프로젝트 루트에서 `python -m scripts.*` 및 `backend.agent.*` import가 가능하게 한다. T001 이후 진행한다.
- [X] T003 `requirements.in`에 `openai==3.52.0`, `httpx2>=2.12,<3`, `PyJWT[crypto]>=2.15.1,<3`, `python-dotenv>=1.2,<2`를 선언하고 `requirements-dev.in`에 런타임 목록과 `pytest>=9,<10`을 선언한다. Python 3.14 환경에서 해석한 전이 의존성까지 `requirements.txt`, `requirements-dev.txt`에 고정하고 설치·`pip check`로 호환성을 확인한다. T001·T002 이후 진행하며 별도 테스트 플러그인·FastAPI·DB·검색 패키지는 추가하지 않는다.
- [X] T004 [P] `.env.example`에 `LLM_BACKEND=chatgpt_plan`, `LLM_MODEL=gpt-6.1-sol`, `CHATGPT_TOKEN_FILE=.local/chatgpt_auth.json`, `CHATGPT_PROFILE=default`, 비어 있는 `OPENAI_API_KEY`를 기록하고 프로세스 환경 우선·재시작 적용을 설명한다. T001 이후 진행하며 실제 비밀값은 넣지 않는다.

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: 모든 시나리오가 사용하는 DTO·설정·가상 전송 기반을 준비한다.
**Gate**: Phase 1 전체와 T005~T007을 마친 후 시나리오 구현을 시작한다.

- [X] T005 [P] `backend/agent/llm_client.py`에 AdapterSettings·LLMRequest·LLMResult·ToolCall·LLMError의 공통 타입을 정의한다. `instructions`의 "비어 있지 않은 문자열", `input_items`의 "JSON 객체 배열", `tools`의 "function 정의 배열", `tool_choice`의 "auto / none / required"와 기본 auto를 명시한다. ToolCall의 `call_id`는 "툴 결과 대응용 필수 식별자; item.id와 구분", `arguments`는 "원 JSON 문자열; 업무 검증·파싱은 dispatcher 책임"으로 정의하고 namespace·name을 별도 필드로 둔다. LLMError는 code·user_message·retryable·선택적 http_status/provider_code/request_id/error_shape·stream_started를 갖는 typed exception이며 "성공 결과·부분 output을 포함하지 않는다"를 적용한다.
- [X] T006 `backend/agent/llm_client.py`에 `load_settings()`를 구현한다. backend는 기본 chatgpt_plan이고 "다른 값은 CONFIG_INVALID", model은 후보 gpt-6.1-sol이며 "빈 값 거부; 사전 catalog 점검은 운영자 명시 실행", profile은 기본 default이며 "status·models·추론의 활성 등록; CHATGPT_PROFILE로 선택", api_key는 "api_key 방식에서 필수; repr·로그 제외"를 적용한다. token_file 기본 `.local/chatgpt_auth.json`의 상대 경로는 프로젝트 루트 기준으로 해석한다. connect_timeout=10초의 "양수; SDK/HTTP 설정으로 전달", read_timeout=120초의 "양수; 스트림 읽기 제한", request_deadline=180초의 "전체 모델 요청 시간 제한"을 고정하고 `.env`가 기존 환경을 덮어쓰지 않게 한다. T005 이후 진행한다.
- [X] T007 [P] `tests/conftest.py`에 HTTPX2 MockTransport 요청 계수기·가상 SSE·가상 JWT/JWKS·가상 인증 제공자·주입 가능한 UTC 시계·임시 디렉터리 fixture를 만든다. 미등록 요청과 실제 네트워크는 실패시키고 실제 `.env`·토큰 파일을 읽지 않게 한다. auth.py·llm_client.py의 미구현 함수에 의존하지 않는 fixture로 작성한다.

**Checkpoint**: 공통 계약과 네트워크 없는 테스트 기반이 준비됐다. 인증 registry의 실제 저장·로그인·갱신은 US3에서 구현한다.

## Phase 3: User Story 1 - 플랜 연결로 툴 호출을 이어서 완료하기 (Priority: P1) 🎯 MVP

**Goal**: 가상 인증 제공자를 주입해 플랜 요청·완료 결과·암호화된 이력의 2턴 왕복을 완성한다.
**Independent Test**: 가상 읽기 툴·SSE로 2턴을 실행하고 원형 output·call_id·순서를 비교한다.
다음 사용자 메시지의 최신 instructions, 빈 이력, 대화 분리와 부분 결과 비공개도 검증한다.
실제 개인 계정의 SC-001은 US3·US4 이후 T039에서 확인한다.

### Tests for User Story 1

- [X] T008 [P] [US1] `tests/contract/test_llm_wire.py`에 플랜 wire 계약 테스트를 작성한다. 공식 endpoint, instructions·전체 input·store=false·stream=true·encrypted include·campus namespace의 필수 type/name/description/tools, 금지 필드·system message·중복 툴 이름 거절, 호출자 입력 불변을 검사한다.
- [X] T009 [P] [US1] `tests/contract/test_llm_history.py`에 2턴·다음 사용자 요청·빈 이력·별도 대화 검증을 작성한다. 복수/부재 reasoning, 암호화 sentinel, 명시적 null·alias·확장 필드·unknown namespace를 보존하고 ToolCall의 "기존 업무 툴 이름; namespace 접두사를 합치지 않음", name·namespace·call_id 대응과 최신 instructions를 검사한다. projection 변경이 원본 이력을 바꾸지 않는지도 확인한다.
- [X] T010 [P] [US1] `tests/contract/test_llm_stream.py`에 혼합 output·분할 인자·output_item.done 완성 항목 보존·completed 확정 검증을 작성한다. completed event와 최종 status가 모두 completed일 때만 결과가 나오고, delta·output_item.added 단계에는 실행 가능한 결과가 노출되지 않음을 확인한다.

### Implementation for User Story 1

- [X] T011 [US1] `backend/agent/llm_client.py`에 LLMRequest 검증과 공통 요청 builder를 구현한다. "이름 중복 거부"를 적용하고 업무 function 정의를 campus namespace로 포장하며 tool_choice·instructions·전체 input을 보존한다. 현재·다음 학기와 demo_date를 포함한 호출자 지침을 실제 시계로 대체하지 않는다. contracts/llm-adapter.md의 allowlist만 전송하고 hosted tool·원격 conversation·previous_response_id·sampling 필드는 보내지 않는다. T008~T010 작성 후 진행한다.
- [X] T012 [US1] `backend/agent/llm_client.py`에 `create_llm_client()`와 플랜 `complete()` 경로를 구현한다. 주입 인증 제공자의 최신 bearer를 요청마다 사용하고 AsyncOpenAI·HTTP 전송의 재시도를 0회로 설정하며 공식 TLS·연결 제한·async 자원 정리를 적용한다. SDK 추론 호출은 이 파일 하나에 둔다. 기본 인증 제공자가 준비되지 않았으면 명시적 인증 오류로 종료하며 비공식 인증 경로를 만들지 않는다. T011 이후 진행한다.
- [X] T013 [US1] `backend/agent/llm_client.py`에 raw stream 완료 수집과 LLMResult projection을 구현한다. output_item.done 완성 항목과 최종 completed output은 `model_dump(mode="json", by_alias=True, exclude_unset=True, exclude_none=False)`로 원형·순서를 유지하고 usage는 "공급자가 제공한 사용량의 선택적 값; 없으면 추정하지 않음"을 적용한다. 원형 이력과 읽기용 projection을 분리하고 미완료 응답은 typed error로 종료한다. 호출자의 이력·승인 상태·업무 데이터는 변경하지 않는다. T012 이후 진행한다.
- [X] T014 [US1] `scripts/smoke_llm_adapter.py`와 `tests/unit/test_smoke_llm_adapter.py`에 최소 2턴 인수 호출자와 가상 응답 검증을 구현한다. 학생 A의 2026-1 평점 4.20·18학점·marker=A04-DEMO-420-18 fixture, 첫 요청 auto·두 번째 none, 두 요청 기본 reasoning_effort=medium, 원형 output+대응 결과, 반환된 encrypted 항목 보존·정답 반영 검사를 사용한다. `--live` 없이는 외부 추론을 실행하지 않고 성공·실패·추가 호출·encrypted 부재를 구분하며 비밀 없는 요약과 종료 코드만 출력한다. T013 이후 진행한다.
- [X] T015 [US1] `tests/contract/test_llm_wire.py`, `tests/contract/test_llm_history.py`, `tests/contract/test_llm_stream.py`, `tests/unit/test_smoke_llm_adapter.py`를 가상 인증으로 실행하고 결과를 `specs/001-llm-adapter/quickstart.md`에 기록한다. 이력·순서·호출 대응 누락/변형 0건, 부분 툴 실행 0건을 확인하고 실제 SC-001은 미실행으로 구분한다. T014 이후 진행한다.

**Checkpoint**: US1의 연결·이력 계약을 실제 인증 없이 독립 검증할 수 있다. 전체 OAuth 구현이나 A-01 툴 루프를 요구하지 않는다.

## Phase 4: User Story 2 - 설정 하나로 예비 연결로 전환하기 (Priority: P1)

**Goal**: 두 방식의 자격증명·모델을 준비한 상태에서 LLM_BACKEND 하나로 선택한다.
**Independent Test**: 가상 OAuth·API 키로 같은 요청을 보내고 인증 외 body·결과 계약이 동일한지,
기본값·잘못된 설정·선택 자격증명 누락·자동 전환 금지를 검증한다.

### Tests for User Story 2

- [X] T016 [P] [US2] `tests/unit/test_llm_config.py`에 기본 backend·모델·profile·경로·시간 제한, 환경/.env 우선순위, 빈 모델·미지원 backend·api_key 누락·선택 profile 누락을 검증한다. 잘못된 설정·선택 인증 누락에서는 외부 요청이 0회이고, api_key 선택에는 플랜 파일을 요구하지 않아야 한다. T015 이후 진행한다.
- [X] T017 [P] [US2] `tests/contract/test_llm_wire.py`에 두 backend를 매개변수화한 비교와 가상 catalog 테스트를 추가한다. bearer 외 body·DTO 동일성, 설정 1개 전환, 플랜 models[].slug·API data[].id 파싱과 다른 backend/model/profile로 자동 전환하지 않음을 검증한다. T015 이후 진행한다.

### Implementation for User Story 2

- [X] T018 [US2] `backend/agent/llm_client.py`의 factory에 api_key 경로를 연결하고 backend·공통 model을 시작 시 고정한다. api_key 방식은 OPENAI_API_KEY만 사용하고 플랜 인증 저장소를 읽지 않으며, 선택 자격증명 누락은 요청 전에 구분한다. 동일 builder·완료 수집·DTO를 재사용하고 실패해도 backend/model/profile을 바꾸지 않는다. T016·T017 이후 진행한다.
- [X] T019 [US2] `backend/agent/llm_client.py`에 명시적인 `list_models()`를 구현한다. 같은 공식 base의 GET /models에서 backend별 catalog 형식을 공통 목록으로 정규화하고 플랜은 요청 직전 최신 bearer를 사용한다. 목록에 없는 공통 모델의 사전 점검 결과를 숨기거나 모델을 자동 교체하지 않는다. T018 이후 진행한다.
- [X] T020 [US2] `tests/unit/test_llm_config.py`, `tests/contract/test_llm_wire.py`와 동일 스모크의 가상 API 키 경로를 실행하고 결과를 `specs/001-llm-adapter/quickstart.md`에 기록한다. 같은 fixture·툴·모델에 LLM_BACKEND만 변경하고 업무 코드·툴 변경 0건을 확인하며 SC-002 실호출은 "범위 외(크레딧 미사용 방침)"로 기록한다. T019 이후 진행한다.

**Checkpoint**: US2는 개인 OAuth 없이 두 가상 인증으로 검증할 수 있다. SC-002 실호출은 T040에서 범위 외로 기록한다.

## Phase 5: User Story 3 - 자기 계정으로 로그인하고 연결 유지하기 (Priority: P2)

**Goal**: 개인별 공식 OAuth, 보호된 등록·토큰 저장, 갱신과 CLI를 완성한다.
**Independent Test**: 가상 OAuth/JWKS·임시 인증 파일·주입 UTC로 로그인·재사용·갱신·실패를
검증한다. Windows 권한, pending 등록, 프로세스 간 경합과 새 bearer 반영도 확인한다.

### Tests for User Story 3

- [X] T021 [P] [US3] `tests/unit/test_chatgpt_auth.py`에 신규/재로그인·scope 거절·state/nonce/JWT 서명/issuer/audience/만료 불일치·기존 신원 변경·취소·300초 제한 테스트를 작성한다. 최초 issued ID 보존·교환 실패 후 재사용, 만료 60초 전 갱신·scope 생략 시 유지·terminal 실패와 임시 장애 구분도 검증한다. T020 이후 진행한다.
- [X] T022 [P] [US3] `tests/unit/test_chatgpt_storage.py`에 registry 형식·미지원 버전, Unix 0700/0600·Windows owner-only DACL, symlink/reparse/손상 거절, 원자 교체 실패, 5초 잠금 제한과 다중 프로세스 갱신 경합 검증을 작성한다. 잠금 후 재조회와 rotating token 교환 1회, 임시 파일까지 비밀 기록 전 보호, host·기존 등록 보존을 확인한다. T020 이후 진행한다.
- [X] T023 [P] [US3] `tests/unit/test_chatgpt_cli.py`에 login/status/accounts/models, label·계정 마스킹·종료 코드·status의 네트워크 0회 검증을 작성한다. CHATGPT_PROFILE=alice에서 login --profile bob은 bob에 저장·활성 alice 유지, login은 alice 사용, 환경 미설정 login은 default 사용을 검사하고 명시적 빈 --profile은 CONFIG_INVALID·종료 코드 2로 거부한다. 로그인 성공 후 환경·.env·활성 등록 불변과 저장/활성 프로필 각각의 완료 안내를 확인한다. 가짜 비밀 sentinel을 사용해 출력·로그·exception·repr·callback 안내·authorize URL의 토큰 비노출을 확인하고 CLI가 추론을 보내지 않음을 검사한다. T020 이후 진행한다.

### Implementation for User Story 3

- [X] T024 [US3] `backend/agent/chatgpt_auth.py`에 CredentialRegistry·PendingRegistration·CredentialRecord와 보호 저장·OS 잠금을 구현한다. schema_version=1의 "미지원 버전 거부", token_file의 "읽기·쓰기 전 보호·형식 검사", client_id의 "발급받은 ID; dynamic_agent_client 저장 금지", token_type의 "Bearer; 그 밖의 유형은 거부."를 적용한다. PendingRegistration은 "profile_label, client_id, ext_agent_host_id, created_at"만 보존하고 code·verifier·nonce·토큰을 저장하지 않는다. Unix 0700/0600·Windows ctypes owner-only DACL, msvcrt/fcntl 잠금·5초 AUTH_BUSY·보호된 임시 파일·fsync·원자 교체·재검증을 적용한다. T021~T023 이후 진행한다.
- [X] T025 [US3] `backend/agent/chatgpt_auth.py`에 공식 OAuth 공개 클라이언트 흐름을 구현한다. 안정 host ID·시도별 state/nonce/PKCE S256, 선행 bind한 127.0.0.1 임시 포트와 /auth/callback, 신규 dynamic_agent_client/agent_name_hint·재로그인 issued ID, 계약의 전체 scope/resource와 동일 redirect URI를 사용한다. callback 검증 뒤 issued ID를 교환 전에 pending으로 저장하고 잠금을 해제하며, 실패해도 활성 등록을 교체하지 않는다. client secret·다른 앱 client ID·비공식 endpoint는 사용하지 않는다. T024 이후 진행한다.
- [X] T026 [US3] `backend/agent/chatgpt_auth.py`에 공식 discovery/JWKS와 PyJWT 검증을 연결하고 서명·issuer·issued client audience·exp·nonce·subject를 확인한 후만 pending을 활성 등록으로 승격한다. issuer/subject는 "검증된 계정 신원. 이메일을 신원 키로 쓰지 않는다.", email은 "검증된 표시용 정보; 진단 로그에는 포함하지 않는다.", 모든 토큰은 "비밀; repr·출력·로그 제외.", expires_at/saved_at은 "실제 UTC 시각; demo_date와 무관."를 적용한다. 실제 granted scope에 chatgpt.tokens.use.direct가 없으면 PLAN_DISABLED로 기록하고 추론을 금지하며 다른 신원은 기존 profile에 덮어쓰지 않는다. T025 이후 진행한다.
- [X] T027 [US3] `backend/agent/chatgpt_auth.py`에 READY 재사용·실제 만료 60초 전 갱신·프로세스 내/간 직렬화·잠금 후 재조회·rotating token 원자 교체를 구현한다. 발급 ID와 최신 refresh token으로 scope 없이 교환하고 생략 scope는 보존한다. 새 ID token은 기존 신원으로 검증하고 terminal 오류는 토큰만 중지·제거해 REAUTH_REQUIRED로 전환하며 임시 네트워크/5xx에는 host·등록·토큰을 보존한다. T026 이후 진행한다.
- [X] T028 [US3] `scripts/chatgpt_login.py`에 계약의 login [--profile LABEL]/status/accounts/models를 연결한다. 로그인 저장 대상은 명시적 --profile→CHATGPT_PROFILE→default 순으로 선택하고 빈 명시 인자는 CONFIG_INVALID·종료 코드 2로 거부한다. status·models·실제 추론의 활성 등록은 CHATGPT_PROFILE 또는 미설정 시 default를 유지하며 로그인 성공으로 환경·.env를 바꾸지 않는다. 저장한 프로필과 현재 활성 프로필을 각각 안내하고 label 추가·재로그인 시 기존 신원 검증을 지키며 status는 로컬 검사만 한다. 성공 0·설정/인증/취소 2·일시 네트워크 3의 종료 코드와 마스킹 안내를 제공하고 callback listener·임시 인증 값을 정리한다. T027·T019 이후 진행한다.
- [X] T029 [US3] `backend/agent/llm_client.py`의 기본 auth_provider를 실제 인증 모듈에 연결하고 `tests/contract/test_llm_wire.py`에 갱신 후 complete·list_models의 Authorization이 새 토큰인지 검사하는 계약 테스트를 먼저 추가한다. 프로필·플랜 권한·파일 보호 확인에 실패하면 요청 전에 중단하고 SDK 생성 시 초기 토큰을 고정하지 않는다. T028 이후 진행한다.
- [X] T030 [US3] `tests/unit/test_chatgpt_auth.py`, `tests/unit/test_chatgpt_storage.py`, `tests/unit/test_chatgpt_cli.py`, `tests/contract/test_llm_wire.py`를 실행하고 SC-004의 네 사례·비밀 노출 0건·pending/경합/새 bearer 결과를 `specs/001-llm-adapter/quickstart.md`에 기록한다. Windows DACL 검증을 필수로 통과시키고 다른 OS 전용 검증의 SKIP은 구분한다. 실제 브라우저 로그인은 T038로 남긴다. T029 이후 진행한다.

**Checkpoint**: US3는 실제 모델 없이 인증·갱신·저장 계약을 독립 검증할 수 있다.
최소 호출자에 실제 개인 인증을 제공할 준비가 됐다.

## Phase 6: User Story 4 - 한도와 불완전한 응답을 안전하게 처리하기 (Priority: P2)

**Goal**: quota·eligibility·불완전 응답·일시 장애를 구분하고 기존 이력·승인 상태를 보존한다.
**Independent Test**: 가상 HTTP/SSE 오류를 주입해 안내·코드·요청 횟수·재시도 여부와
부분 결과 미반환을 확인한다. 실제 한도를 소진하는 테스트는 하지 않는다.

### Tests for User Story 4

- [X] T031 [P] [US4] `tests/contract/test_llm_errors.py`에 HTTP/SSE quota·403, 400·401·5xx·usage_unavailable, 비표준 detail 오류·code 우선순위·redaction 테스트를 작성한다. provider_code는 계약의 네 등록 코드·ASCII 1~128자만 허용하고 미등록 값은 None으로 제거하는지, request_id는 전체 길이 5/128자와 req_[A-Za-z0-9_-]+ 전체 일치를 허용하고 129자·빈 값·문자열 이외 값·공백·CR/LF·잘못된 접두사를 거부하는지 검사한다. 거부한 원문을 잘라내거나 출력/로그/예외에 남기지 않고 유효한 provider_code가 없으면 HTTP 상태·terminal로 분류하는지 확인한다. 모든 429/403은 provider_code 충돌 시에도 retryable=false, 요청 1회·자동 재시도/계정·모델·유료 전환 0회이며 "사용량 한도에 도달했다" 고정 안내를 검사한다. T030 이후 진행한다.
- [X] T032 [P] [US4] `tests/contract/test_llm_stream.py`에 response.failed/incomplete/error, completed 없는 EOF, 상태 불일치, 읽기·전체 제한·취소 테스트를 추가한다. 부분 output 미반환·stream 종료·호출자의 이력/승인 상태 불변을 검사하고 stream_started에 따른 retryable 차이를 확인한다. T030 이후 진행한다.

### Implementation for User Story 4

- [X] T033 [US4] `backend/agent/llm_client.py`에 contracts/llm-adapter.md 오류 표와 메타데이터 검증을 구현한다. provider_code는 계약의 네 등록 코드·문자열·ASCII 1~128자, request_id는 문자열·전체 길이 5~128자·req_[A-Za-z0-9_-]+ 전체 일치만 허용하고 누락/부적합 값은 None으로 바꾼다. 대소문자 변환·공백 제거·잘라내기를 하지 않고 거부 원문·body/헤더/토큰/이력을 출력/로그/예외에 노출하지 않는다. 유효한 provider_code→HTTP 상태→terminal→전송 순으로 분류하되 code가 없으면 HTTP부터 적용하며 `detail`에서 code를 추정하지 않는다. HTTP 429·403은 code 충돌과 무관하게 최종 retryable=false이고 스트림 전 일시 장애만 retryable이며 실제 재시도는 A-03 책임으로 남긴다. T031·T032 이후 진행한다.
- [X] T034 [US4] `backend/agent/llm_client.py`와 `scripts/smoke_llm_adapter.py`에 모든 비정상 terminal·EOF·timeout·취소 경로의 실패 전파와 자원 정리를 마무리한다. 전체 요청 180초·읽기 120초·연결 10초를 적용하고 실패 시 부분 결과/이력을 게시하지 않으며 기존 승인 대기 상태를 건드리지 않는다. 스모크의 실패는 비정상 종료로 드러내고 자동 재호출하지 않는다. T033 이후 진행한다.
- [X] T035 [US4] `tests/contract/test_llm_errors.py`, `tests/contract/test_llm_stream.py`, `tests/unit/test_smoke_llm_adapter.py`를 실행하고 SC-003의 네 오류 사례·성공 오인 0건·부분 실행 0건·quota/403 재시도 0회의 결과를 `specs/001-llm-adapter/quickstart.md`에 기록한다. T034 이후 진행한다.

**Checkpoint**: 모든 시나리오의 오프라인 구현·오류 계약이 검증됐으며 실제 인수를 수행할 수 있다.

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: 문서·비밀 제외·통합 검증을 마무리하고 실제 2턴과 설정 전환의 증거를 남긴다.

- [X] T036 `specs/001-llm-adapter/quickstart.md`의 설치·로그인·모델 목록·스모크 명령을 구현된 CLI와 맞추고 `.env.example`, `.gitignore`, `requirements*.txt`의 일치·비밀 제외를 확인한다. SDK 추론 호출이 `backend/agent/llm_client.py`에만 있는지, 추가 업무 툴·SQL·endpoint·프론트가 없는지 검토한다. 명세/설계 변경이 필요하면 코드보다 문서를 먼저 수정한다. T035 이후 진행한다.
- [X] T037 `tests/unit/`, `tests/contract/` 전체를 `python -m pytest tests/unit tests/contract -q`로 실행하고 통합 결과·Windows 권한 검증·해당 OS 전용 SKIP을 `specs/001-llm-adapter/quickstart.md`에 기록한다. 네트워크 0회·SC-003~005 충족과 실제 인수 미실행 여부를 확인한다. T036 이후 진행한다.
- [X] T038 `scripts/chatgpt_login.py`의 login/status/models와 `specs/001-llm-adapter/quickstart.md`를 따라 본인 ChatGPT 계정의 실제 인증·사용 권한과 reasoning 모델 가용성을 확인한다. 사용자 지시로 원격 확인은 제외하고 로컬 .gitignore·git check-ignore로 비밀 제외만 검증한다. API 키 발급·공유·원격 공개·배포는 수행하지 않는다. 로그인 인계나 플랜 자격이 해결되지 않으면 관련 live 작업은 미완료로 유지한다. T037 이후 진행한다.
- [X] T039 개정 SC-001(2026-11-19 사용자 승인)에 따라 실제 플랜 completed 2회·반환 output 전체의 원형/순서/호출 대응 보존·replay_equal/fixture_answer_verified=true를 확인한다. 기존 T039 진단의 실제 2턴 증거로 충족했다. reasoning 항목이 있으면 보존하고 부재 자체는 실패가 아니다. 암호화 항목 실제 왕복은 별도 A-04b로 분리한다.
- [X] T040 `specs/001-llm-adapter/quickstart.md`에 SC-002 실호출을 "범위 외(크레딧 미사용 방침)"로 기록하고 `tests/contract/test_llm_wire.py`, `tests/unit/test_llm_config.py`의 오프라인 API 키 전환 증거를 연결한다. `scripts/smoke_llm_adapter.py`의 api_key --live는 외부 요청 전에 중단하는지 확인하며 실제 키 발급·추론 호출은 하지 않는다. T037 이후 진행한다.
- [X] T041 `specs/001-llm-adapter/quickstart.md`에 FR-001~016·SC-001~005의 검증 결과와 미완료 사유를 정리하고 `specs/001-llm-adapter/tasks.md`의 실제 완료 상태를 갱신한다. mock 검증·실제 연결 인수·환경 전제 미충족을 구분하고 증거 없는 완료 표시를 하지 않는다. 사용자 지시로 제외된 SC-002 실호출은 성공과 구분해 범위 외로 기록하고, SC-001이 미완료이면 A-04 완료로 선언하지 않는다.

## Dependencies & Execution Order

### Phase Dependencies

```mermaid
flowchart LR
    S[Setup T001-T004] --> F[Foundation T005-T007]
    F --> U1[US1 T008-T015]
    U1 --> U2[US2 T016-T020]
    U2 --> U3[US3 T021-T030]
    U3 --> U4[US4 T031-T035]
    U4 --> V[정합성·오프라인 T036-T037]
    V --> A[인증·모델 사전 준비 T038]
    A --> L1[플랜 실제 2턴 T039]
    V --> L2[SC-002 범위 외 기록 T040]
    L1 --> R[증거·완료 상태 T041]
    L2 --> R[증거·완료 상태 T041]
```

T041은 앞선 작업의 실행 결과를 정리하는 작업이다. 환경 때문에 live 실행이 불가능해도
현재 상태와 미완료 사유를 기록할 수 있지만 T038~T040의 미충족 요건을 면제하지 않는다.

### User Story Dependencies

| 시나리오 | 구현 선행 | 독립 검증 조건 | 실제 인수 선행 |
|---|---|---|---|
| US1 | Foundation | 주입 가상 인증·읽기 툴·SSE만 사용 | US3 인증 + US4 안전 처리 + T037~T038 |
| US2 | US1의 공통 builder·결과 계약 | 양 backend 가상 인증, 동일 요청 비교 | 없음; SC-002 실호출은 범위 외 |
| US3 | Foundation과 US2의 adapter/catalog 인터페이스 | 가상 OAuth/JWKS·임시 파일·시계 | 본인 로그인 T038, 실제 추론은 별도 |
| US4 | US1 collector와 US3 인증 연결 | 가상 HTTP/SSE, 실제 한도 소진 없음 | live 인수 전 완료 |

단일 `llm_client.py`와 `chatgpt_auth.py`를 여러 작업이 수정하므로 구현은 위 순서로 진행한다.
스토리 간 무제한 병렬 개발을 가정하지 않는다. US1·US2의 독립 검증은 US3의 실제 로그인을 요구하지 않는다.

### Within Each User Story

테스트 작성·실패 확인 → 데이터/서비스 구현 → 최소 호출자·CLI 연결 → 해당 테스트 실행·결과 기록 순서다.
실제 모델 호출은 마지막 인수 단계로 제한한다. 실패 경로 검증을 실제 quota 소진으로 대체하지 않는다.

### Parallel Opportunities

| 묶음 | 준비 조건 | 동시에 가능한 작업 | 충돌 방지 |
|---|---|---|---|
| Setup | T001 완료 | T002 + T004 | 패키지 경로와 환경 예시 파일 분리 |
| Foundation | Phase 1 완료 | T005 + T007 | DTO 모듈과 독립 fixture 파일 분리 |
| US1 | Foundation 완료 | T008 + T009 + T010 | wire/history/stream 테스트 파일 분리 |
| US2 | T015 완료 | T016 + T017 | config와 wire 테스트 파일 분리 |
| US3 | T020 완료 | T021 + T022 + T023 | auth/storage/CLI 테스트 파일 분리 |
| US4 | T030 완료 | T031 + T032 | errors와 stream 테스트 파일 분리 |

[P] 작업도 준비 조건을 생략할 수 없다. T011~T013·T018~T019·T024~T027·T033~T034의
같은 파일 구현과 quickstart.md 결과 기록은 직렬로 수행한다.

## Parallel Example: User Story 1

Foundation 완료 후 T008(wire), T009(history), T010(stream) 테스트 작성을 동시에 진행할 수 있다.
그 다음 T011~T015를 순서대로 실행한다.

### User Story 2

T015 완료 후 T016(config)과 T017(양 backend wire/catalog)을 동시에 작성한다.
둘 다 준비되면 T018~T020을 순서대로 실행한다.

### User Story 3

T020 완료 후 T021(auth), T022(storage), T023(CLI)를 동시에 작성한다.
인증 모듈 구현 T024~T027은 하나의 파일이므로 순서대로 실행하고, CLI·어댑터 연결 후 검증한다.

### User Story 4

T030 완료 후 T031(errors)와 T032(stream 실패)를 동시에 작성한다.
이후 같은 모듈의 분류·자원 정리 구현 T033~T034와 T035 검증을 순서대로 수행한다.

## Implementation Strategy

### MVP First (User Story 1 Only)

Phase 1·2와 US1을 먼저 완료하면 가상 인증으로 암호화된 이력 왕복을 검증하는 최소 연결 MVP가 된다.
실제 계정 시연은 개인 인증과 오류 처리가 필요한 US1 + US3 + US4 및 T038~T039까지 포함한다.
A-04 전체 성공에는 US2의 오프라인 설정 전환 검증과 T040의 SC-002 실호출 범위 외 기록도 필요하다.

### Incremental Delivery

1. Setup/Foundation → 공통 계약·테스트 기반.
2. US1 → 원형 이력·2턴 완료의 오프라인 MVP.
3. US2 → 공통 요청 유지·설정 전환 검증.
4. US3 → 개인 인증·보호 저장·갱신·CLI.
5. US4 → 한도·자격·불완전 응답 처리.
6. 전체 오프라인 통과 → 실제 플랜 2턴 → SC-002 실호출 범위 외 기록 → 증거 기록.

### Parallel Team Strategy

테스트 파일이 분리된 위 6개 묶음에서만 병렬 작업 기회를 사용한다.
공통 소스 모듈을 동시에 수정하지 않고 스토리별 준비 조건을 지킨다.
이 작업 문서는 병렬 가능성을 설명하며 별도 에이전트나 새 채팅을 실행하지 않는다.

## Requirements Traceability

| 요구사항 | 구현·테스트 작업 | 인수 |
|---|---|---|
| FR-001~003 | T005~T006, T008, T011~T013, T016~T020 | T039~T040 / SC-001~002 |
| FR-004~005 | T001, T004, T021~T030, T033 | T030·T038 / SC-004 |
| FR-006~007 | T008~T009, T011~T013 | T015·T037 / SC-005 |
| FR-008~010 | T009~T015, T032~T035 | T039 / SC-001, SC-003 |
| FR-011 | T008, T011~T014, T036 | T015·T037 / 업무 툴 직접 실행 0건 |
| FR-012~014 | T017~T018, T031~T035 | T035·T037 / SC-003 |
| FR-015 | T009, T013, T015 | T037 / SC-005 |
| FR-016 | T007~T010, T014~T017, T021~T023, T029~T032 | T037·T039~T040 |

## Notes

- 총 41개: Setup 4, Foundation 3, US1 8, US2 5, US3 10, US4 5, 마무리 6.
- 14개 [P] 작업을 6개 독립 묶음으로 표시했다. 선행·공유 파일 조건은 Dependencies를 따른다.
- 새 의존성·테이블·툴·endpoint가 필요해지면 관련 설계를 먼저 갱신한다.
- 완료 체크박스는 구현 증거를 뜻하며 작업 목록 생성만으로 체크하지 않는다.
- 구현 시작 시 사용자 로컬 Git 브랜치 001-llm-adapter를 확인했다. 새 브랜치·커밋·원격 작업은 수행하지 않는다.
- 실제 플랜을 준비할 수 없어도 관련 코드·mock 검증은 완료할 수 있다.
  SC-001은 실제 플랜 인수가 필수이며 미완료 시 필요한 사용자 행동을 보고한다.
  SC-002 실호출만 "범위 외(크레딧 미사용 방침)"로 기록한다.

## 개정 전 구현 상태 (2026-11-17, 이력)

40/41 완료. T039만 미완료다. 전체 오프라인 테스트는 109 passed, 1 skipped이며
Windows DACL 검증은 통과, Unix mode 전용 1개는 해당 OS가 아니어서 SKIP이다.
실제 개인 OAuth·catalog 확인은 성공했다. gpt-6.1-sol(기본/high, required/auto)과
명시적 gpt-6-astra(high/auto)의 첫 completed 응답에 툴 호출 1개·reasoning 항목 0개가
관찰되어 SC-001을 통과시키지 않았다. 암호화 이력의 실제 2턴 replay 증거는 없다.
SC-002 실호출은 사용자 지시대로 범위 외(크레딧 미사용 방침)다.
A-04 전체 완료를 선언하지 않는다. 자세한 증거와 재개 조건은 quickstart.md를 따른다.

### 개정 전 T039 추가 진단 (2026-11-17, 이력)

사용자 요청의 별도 진단 모드로 reasoning 부재에도 실제 2턴을 진행했다.
두 응답 completed·원형 replay·fixture 정답 확인은 통과했으며
added/done/completed의 reasoning 항목은 두 턴 모두 0개였다.
전체 오프라인 회귀 112 passed, 1 skipped. 상세 개수와 개정안은 t039-diagnosis.md에 있다.
현재 SC-001을 충족한 것으로 처리하지 않는다. spec.md는 미수정이고
T039는 명세 개정 승인 대기로 계속 미완료다.

## 승인 개정 후 최종 상태 (2026-11-19)

A-04 완료, 41/41 작업 완료. 사용자가 SC-001 개정안을 승인했다.
실제 completed 2회·반환 output 원형 보존·정답 검증의 기존 실호출 증거를 인정한다.
SC-002 실호출은 계속 범위 외(크레딧 미사용 방침)이며 오프라인 전환 검증은 통과했다.
reasoning 실왕복은 별도 A-04b 진단으로 분리하고 a04b-diagnostic.md에 기록한다.

A-04b 후속 진단도 완료했다. 실제 요청 3회·completed 3회, 두 번째 응답의 실제 암호화
추론 항목 1개를 세 번째에 원형 재생해 정답을 확인했다. summary는 사용하지 않았다.
전체 오프라인 회귀는 130 passed, 1 skipped다.

최종 재검증(2026-11-19): 130 passed, 1 skipped (10.77s), pip check 통과.
추가 실호출 없이 기존 실제 왕복 증거를 확인했으며 41/41 완료를 확정한다.
승인 범위에서 차단 항목은 없다. 근거는 [completion-review.md](completion-review.md)를 따른다.

SPEC v3.9 교차 검증 반영(2026-11-19): 공통 요청의 parallel_tool_calls:false 누락을 수정하고
done/완료 확인 계약 및 승인된 인수·범위 예외를 상위 SPEC·백로그와 정합화했다.
전체 오프라인 회귀 137 passed, 1 skipped, pip check 통과. 기존 41/41 작업 집합과
A-04b 완료 증거를 유지한다. 추가 실호출은 없고 새 옵션의 플랜 실호출 수용 여부는 미검증이다.
구체적인 재현·수정·검증 범위는 completion-review.md의 SPEC v3.9 교차 검증 절을 따른다.
