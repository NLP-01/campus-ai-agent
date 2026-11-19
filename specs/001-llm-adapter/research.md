# Research: A-04 LLM 어댑터

기준일: 2026-11-17. 저장소의 설계 문서·헌장을 우선하고 공식 문서와 공식 SDK를 조사했다.
현재 소스·의존성 선언은 없으며 `.venv/pyvenv.cfg`는 CPython 3.14.3,
설치된 패키지 메타데이터는 pip만 확인했다. 자격증명은 읽지 않았다.

## R1. 공식 직접 연결과 인증

**Decision**: Python 공개 OAuth 클라이언트로 Sign in with ChatGPT를 연결한다.
최초 등록의 `dynamic_agent_client`와 이후 사용하는 issued client ID를 구분한다.
PKCE S256·state·nonce, loopback callback, ID token 서명·issuer·audience·만료 검증을 적용한다.
실제로 부여된 scope에 플랜 권한이 있어야 추론을 허용한다.

**Rationale**: 공식 직접 연결이 있어 기존 단일 어댑터 설계를 유지할 수 있다.
로그인 성공만으로 플랜 사용 권한을 추정하지 않는다.

**Alternatives considered**: Node devkit·Codex app-server는 추가 런타임과 별도 이력 계약이 생긴다.
기존 Codex 토큰 재사용, 비공식 프록시와 고정 타 앱 client ID는 사용하지 않는다.

**Sources**: [Registration and sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in),
[OIDC discovery](https://auth.openai.com/.well-known/openid-configuration).
상세 wire 계약은 [auth-cli.md](contracts/auth-cli.md)에 정리한다.

## R2. SDK·의존성과 테스트 접점

**Decision**: 현재 정식 릴리스 `openai==3.52.0`과 HTTPX2를 사용한다.
직접 의존성은 `httpx2>=2.12,<3`, `PyJWT[crypto]>=2.15.1,<3`,
`python-dotenv>=1.2,<2`; 개발 의존성은 `pytest>=9,<10`으로 정한다.
SDK의 전이 의존성을 직접 import하는 HTTPX2도 명시적으로 선언한다.
구현 시 대상 Python 3.14에서 전이 의존성까지 고정한 requirements 파일을 생성한다.

**Rationale**: SDK는 Python 3.14를 지원하고 HTTPX2를 사용한다.
OAuth·JWKS 요청도 같은 HTTP 계열로 처리한다. JWT 암호 연산은 검증된 라이브러리에 맡긴다.
`httpx2.MockTransport`와 `pytest`의 `asyncio.run`을 사용해 네트워크 없는 계약 검증이 가능하다.

**Alternatives considered**: 구 SDK·httpx 조합, 수제 SSE 파서, 별도 비동기 테스트 플러그인은 필요하지 않다.
프로젝트의 FastAPI·SQLAlchemy·검색 의존성은 A-04에서 설치하지 않는다.

**Sources**: [Release v3.52.0](https://github.com/openai/openai-python/releases/tag/v3.52.0),
[SDK metadata](https://raw.githubusercontent.com/openai/openai-python/v3.52.0/pyproject.toml),
[HTTPX2 migration](https://github.com/openai/openai-python/blob/main/httpx2.md),
[PyJWT usage](https://pyjwt.readthedocs.io/en/stable/usage.html).

## R3. 공통 요청과 툴 namespace

**Decision**: 두 backend가 같은 공용 Responses endpoint와 같은 제한된 요청 builder를 사용한다.
`instructions`, 전체 `input`, `store:false`, `stream:true`, `parallel_tool_calls:false`,
`include:["reasoning.encrypted_content"]`를 사용한다.
기존 flat function 정의는 전송할 때 `campus` namespace 하나로 감싼다.
호출자의 업무 툴 이름은 바꾸지 않고 응답의 namespace를 별도 필드로 보존한다.

**Rationale**: 플랜 preview의 namespace 제약을 양 backend에 공통 적용하면 설정만으로 전환할 수 있다.
현재 stateless reasoning은 암호화 내용을 기본 포함하며, 명시적 include도 호환 지원되므로
인수 검증 의도를 요청에 남긴다. 외부 규정 검색 도구는 추가하지 않는다.

**Alternatives considered**: backend마다 flat/namespace 계약을 달리하거나 additional_tools를
동적으로 주입하는 방식은 이력·툴 대응을 복잡하게 한다.

**Sources**: [Preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations),
[Reasoning guide](https://developers.openai.com/api/docs/guides/reasoning),
[Namespace schema](https://github.com/openai/openai-python/blob/main/src/openai/types/responses/namespace_tool_param.py).

## R4. 완료 응답과 원형 이력

**Decision**: `AsyncOpenAI.responses.create(stream=True)`의 raw event iterator를 소비한다.
`response.completed`이고 최종 response 상태도 completed일 때만 결과를 반환한다.
최종 `event.response.output`의 각 항목은 `model_dump(mode="json", by_alias=True,
exclude_unset=True, exclude_none=False)`로 직렬화해 원래 순서의 배열로 보존한다.
호출자는 기존 input 뒤에 이 output 전체와 대응 function_call_output을 순서대로 붙인다.

**Rationale**: 텍스트만 추출하거나 delta로 이력을 재조립하면 reasoning·호출 식별자·확장 필드를 잃는다.
명시된 null과 SDK alias를 보존하고, 호출자에게는 별도 읽기용 projection만 제공한다.
원형 보존은 JSON 항목·값·배열 순서의 동일성을 뜻하며 JSON 공백·객체 키 순서 동일성은 요구하지 않는다.

**Alternatives considered**: parsed stream helper, 이전 응답 ID와 원격 conversation 저장,
이력 요약·절단은 이번 계약에 사용하지 않는다.

**구현 보완**: SDK reasoning item 문서의 지시에 따라 response.output_item.done의 완료 항목도
보존한다. 최종 completed가 확인될 때만 동일 위치·ID·type의 완료 항목을 반환한다.
최종 response 스냅샷만 참조해 암호화 필드를 잃는 경우를 방지하며 delta를 재조립하지 않는다.

**Sources**: [Streaming events](https://developers.openai.com/api/reference/resources/responses/streaming-events),
[SDK serialization](https://github.com/openai/openai-python/blob/main/src/openai/_models.py),
[Function call schema](https://github.com/openai/openai-python/blob/main/src/openai/types/responses/response_function_tool_call.py),
[Input item schema](https://github.com/openai/openai-python/blob/main/src/openai/types/responses/response_input_item_param.py).

## R5. 오류와 재시도 소유권

**Decision**: SDK·HTTP 전송의 자동 재시도는 0회다. 한도 429와 자격 403은 비재시도 오류다.
HTTP 오류와 SSE terminal 오류를 같은 어댑터 오류로 정규화한다.
일시적 전송·503 오류의 재시도 가능 여부만 상위에 전달하고 A-03의 총 1회 정책에 맡긴다.
부분 응답을 받은 뒤 실패한 요청은 자동 재시도하지 않는다.

**Rationale**: 한도 오류는 스트림 중에도 발생한다. 요청 중첩 재시도나 자동 유료 전환을 막아야 한다.
`detail` 형태 오류와 표준 `error` 형태를 모두 처리하되 원문은 로그에 남기지 않는다.
상태·안전한 code·request ID·오류 형태만 남긴다. 전체 한도 잔량·리셋 시각은 추정하지 않는다.

**Alternatives considered**: SDK 기본 재시도와 상위 재시도의 중첩, 모든 503을 자격 실패로 분류,
네트워크 장애 때 토큰을 삭제하는 방식은 거부한다.

**Sources**: [Errors and recovery](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery),
[Models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference).

## R6. 인증 저장과 Windows 권한

**Decision**: 보호된 로컬 JSON registry에 host ID와 계정별 등록을 저장한다.
계정은 검증된 issuer·subject·issued client ID 조합으로 구분한다.
동일 세션 갱신은 프로세스 간 파일 잠금으로 직렬화하고 원자적 파일 교체로 저장한다.
신규 issued client ID는 코드 교환 전에 pending 등록으로 보존하며 검증된 활성 토큰과 분리한다.
추론·모델 목록의 매 요청에 갱신된 최신 bearer를 반영한다.
Unix 디렉터리 0700·파일 0600을 적용한다. Windows는 상속을 끊은 owner-only DACL로
동등한 접근 제한을 검증한다. 보호를 설정·검증할 수 없으면 토큰을 기록하지 않는다.

**Rationale**: Windows의 chmod만으로 사용자별 접근을 제한할 수 없다.
임시 파일에도 비밀 기록 전에 보호를 적용하고, 교체 후 보호를 다시 검사한다.
OS 파일 잠금·ACL은 표준 라이브러리와 Windows 기본 보안 API를 사용해 별도 서비스 없이 구현한다.
갱신된 rotating refresh token·scope·만료를 함께 교체하고 임시 장애에는 기존 등록을 보존한다.

**Alternatives considered**: 무잠금 토큰 덮어쓰기, 넓은 상속 ACL, 대화용 DB에 토큰 저장은 거부한다.

**Sources**: [Accounts and sessions](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions),
[Python os.chmod](https://docs.python.org/3.14/library/os.html#os.chmod),
[Windows DACLs](https://learn.microsoft.com/en-us/windows/win32/secauthz/dacls-and-aces).

## R7. 모델과 실제 인수 전제

**Decision**: 공통 `LLM_MODEL`의 초기 후보는 공식 예시의 `gpt-6.1-sol`이다.
운영자가 양 backend에서 사용 가능한 reasoning 모델을 사전에 선택하고 같은 값으로 고정한다.
플랜 catalog는 `models[].slug`, 일반 API catalog는 `data[].id`로 구분한다.
자동 모델 교체·계정 회전·backend 전환은 하지 않는다.

**Rationale**: 계정별 실제 권한은 정적 문서로 보장할 수 없다.
암호화된 추론 항목이 관찰되지 않은 실행은 핵심 인수 성공으로 인정할 수 없다.

**Alternatives considered**: 계정별 가용성 확인 없이 모델을 하드코딩하거나 mock 성공으로
SC-001을 통과시키지 않는다.

**Sources**: [Model catalog and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference),
[Reasoning guide](https://developers.openai.com/api/docs/guides/reasoning).

## 연구 결과

설계 미결정은 없다. 계정별 플랜 권한·사용량, 백엔드 공개 배포 조건 충족,
모델의 양 방식 가용성과 암호화 출력은 실제 인수의 외부 전제다.
이번 단계에서는 로그인·외부 추론·의존성 설치·저장소 공개를 수행하지 않았다.
상위 설계의 공개 백엔드 조건을 유지하며 프론트는 로컬 전용이다.

## 구현 단계 범위 변경 (2026-11-17 사용자 지시)

실제 인수는 본인 ChatGPT 로그인에 의한 chatgpt_plan만 진행한다.
API 키를 발급하지 않으며 SC-002 실호출은 "범위 외(크레딧 미사용 방침)"로 기록한다.
api_key 구현·설정 전환은 가짜 응답 검증을 유지한다.
이번 기능에서 원격 저장소 확인은 요구하지 않는다. 로컬 Git 제외 규칙으로 비밀 제외만 확인하고
원격 공개·배포는 하지 않는다. 이 범위 변경은 위 연구 당시의 실제 인수 준비 조건보다 우선한다.

## 실제 인수 보완: 명시적 reasoning effort

기본 요청으로 완료된 툴 호출에 reasoning 항목이 없는 경우를 실제로 확인했다.
모델 기본값이 암호화 항목 생성을 보장한다고 가정하지 않는다. LLMRequest에 선택적
reasoning_effort(low/medium/high)를 두고 명시된 경우에만 reasoning.effort로 전달한다.
스모크의 두 요청은 high를 사용하고 암호화 항목 부재는 계속 실패로 처리한다.
이 변경으로 통과가 보장된다고 주장하지 않으며 실제 재검증 결과를 별도로 남긴다.
근거: [공식 reasoning effort 문서](https://developers.openai.com/api/docs/guides/reasoning).

high + required에서도 reasoning 항목 0개가 관찰됐다. 인수 호출자의 첫 tool_choice는
auto로 바꾸고 툴 사용 요구는 instructions와 완료 후 호출 수 검증으로 보장한다.
required가 원인이라는 가정은 검증되지 않았으며 암호화 항목이 없으면 계속 실패다.

## reasoning 부재 원인 대조 진단 (2026-11-19)

기존 스모크는 고정 조회와 값 복사만 요구하므로 난이도의 영향을 분리하지 못했다.
개인 플랜·동일 모델·high·store=false·include를 유지하고, 합계 조건을 만족하는
정수 부분집합 문제를 도구 정의 없이/기존 검증용 도구 정의가 있는 경우로 1회씩 비교한다.
두 요청 모두 tool_choice=none이며 실제 업무 툴은 실행하지 않는다. 추가 의존성·API·업무 도구는 없다.
HTTP 응답 hook에서 수신 SSE를 메모리로만 읽고 이벤트 타입별 개수, reasoning 항목 개수,
reasoning_tokens의 실제 JSON 필드 존재·수치와 완료 횟수만 기록한다.
SDK 관측과 비교하고 응답 모델 일치 여부·허용된 reasoning.effort 메타데이터만 확인한다.
본문·답안·토큰·ID·암호화 내용은 출력/저장하지 않는다. 정답은 로컬 계산으로 확인하고
불리언만 남긴다. 합계 계산은 연결 진단용이며 학사 자격 판정이 아니다.
실호출은 최대 2회, 자동 재시도·유료 전환 없이 진행한다. SC-001과 spec.md는 변경하지 않는다.

첫 고난도·도구 없는 대조 요청은 LLM_TIMEOUT으로 종료되어 유효한 완료 응답·usage를
확보하지 못했다. 이를 reasoning=0의 증거로 사용하지 않는다. 두 번째 진단은 난이도 비교 대신
원래 첫 조회 요청을 사용해 raw SSE와 SDK 관측의 일치 여부를 확인한다.
응답 바이트는 증분 관측 후 그대로 SDK에 전달하며 원문을 저장/출력하지 않는다.

원래 조회의 추가 실제 요청은 정상 완료됐다. raw SSE와 SDK의 이벤트 개수가 일치하고
reasoning 항목은 모두 0개, reasoning_tokens는 양쪽 모두 필드 존재/명시적 0이었다.
완료 응답 모델은 요청과 같고 effort=high였다. 수집 계층 유실은 이번 원인에서 배제하지만
서비스 내부 원인은 확정하지 않는다. 상세 판단은 [원인 분석](reasoning-cause-analysis.md)을 따른다.

## A-04 완료·A-04b 성공 (2026-11-19)

사용자가 개정 SC-001을 승인해 A-04는 41/41 완료했다. 별도 A-04b는 300초 진단 설정과
6과목 계산 fixture로 실제 요청 3회만 수행했다. reasoning_tokens는 0/40/15였고 두 번째
응답의 실제 암호화 reasoning 1개를 세 번째 요청에 원형 재전송해 완료·정답을 확인했다.
summary=auto는 사용하지 않았다. 기존 단순 조회의 0과 계산 단계의 양수·실제 항목 관측은
과제·단계별 추론 사용 차이와 부합한다. 플랜 경로 전체의 추론 비지원으로 볼 근거는 없다.
상세 타임라인·개수는 [A-04b](a04b-diagnostic.md)에 남겼다.
