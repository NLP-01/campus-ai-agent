# Quickstart: A-04 검증 가이드

이 문서는 구현된 모듈·requirements·테스트의 검증 가이드다.
실제 인수는 chatgpt_plan만 진행하고 API 키 경로는 가짜 응답으로 검증한다.
프로젝트 루트에서 PowerShell을 사용한다.

## 1. 사전 준비

- Python 3.14와 로컬 venv. 현재 `.venv`는 CPython 3.14.3이다.
- 개인 계정과 플랜 연결 자격·사용량을 준비한다. API 키는 발급하지 않는다.
  이번 기능의 원격 확인은 사용자 지시로 제외하고 프론트는 로컬 전용으로 유지한다.
- 구현된 `.gitignore`가 비밀·인증·로그·DB를 제외하는지 먼저 확인한다.
- 자세한 설정은 [auth-cli.md](contracts/auth-cli.md), 결과·오류는
  [llm-adapter.md](contracts/llm-adapter.md)를 따른다.

구현된 의존성 고정 파일로 환경을 준비한다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item -LiteralPath .env.example -Destination .env
```

`.env`가 이미 있으면 복사하지 않고 기존 값을 편집한다. 실제 비밀값은 터미널 기록에 출력하지 않는다.
LLM_BACKEND=chatgpt_plan, LLM_MODEL=gpt-6.1-sol, CHATGPT_PROFILE=default,
CHATGPT_TOKEN_FILE=.local/chatgpt_auth.json을 확인하고 OPENAI_API_KEY는 비워 둔다.
환경변수가 .env보다 우선하므로 같은 이름의 기존 프로세스 설정도 확인한다.

## 2. 네트워크 없는 필수 검증

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit tests/contract -q
```

예상 결과: 모든 대상 테스트 통과. 이 테스트는 실제 자격증명·학교 DB·서버를 요구하지 않는다.
MockTransport의 미등록 외부 요청은 실패시키고 OAuth/JWKS·SSE를 가짜 응답으로 제공한다.

| 검증 묶음 | 기대 결과 |
|---|---|
| config/wire | 기본값·잘못된 설정·누락 인증, 동일 요청 body, namespace·금지 필드 검사 |
| stream/history | 암호화 항목·호출 ID·명시 null·확장 필드 보존, 분할 인자, 다음 메시지·빈 이력 |
| errors | HTTP/SSE quota·403 요청 1회, fallback 0회, 메타데이터 허용 목록·길이·형식·부적합 원문 비노출, incomplete/EOF/timeout 부분 결과 없음 |
| auth/storage | login·재사용·갱신·실패, 프로필 인자/환경/default 선택·활성 등록 불변, state/nonce/JWT/scope 거절, pending ID 보존·새 bearer 반영·경합·원자 저장·권한·비밀 비노출 |

실제 모델을 쓰지 않는 이 결과로 FR 계약과 SC-003~005의 오류·인증·격리 사례를 확인한다.
SC-001은 아래 실제 2턴 인수로 확인하며, 암호화 추론 항목 실왕복은 A-04b로 분리한다.

## 3. 개인 플랜 로그인과 모델 사전 확인

```powershell
.\.venv\Scripts\python.exe -m scripts.chatgpt_login login --profile default
.\.venv\Scripts\python.exe -m scripts.chatgpt_login status
.\.venv\Scripts\python.exe -m scripts.chatgpt_login models
```

브라우저에서 자기 계정으로 동의한다. callback은 loopback listener로 돌아온다.
status는 READY와 선택 label·scope/만료 상태만 보여야 하고 토큰을 표시하지 않아야 한다.
플랜 권한이 없으면 PLAN_DISABLED 또는 해당 인증 오류이며 추론을 보내지 않는다.
`login --profile`은 로그인 저장 대상만 지정한다. 생략 시 CHATGPT_PROFILE,
그 환경값도 없으면 default를 사용하며 명시적인 빈 인자는 설정 오류다.
예를 들어 활성 환경값이 alice일 때 `login --profile bob`은 bob을 등록하고 활성 alice를 유지한다.
완료 안내에서 저장한 프로필과 현재 활성 프로필을 각각 확인한다.
status·models·실제 추론에 bob을 사용하려면 CHATGPT_PROFILE=bob을 명시하고 새 프로세스를 실행한다.
로그인 자체는 환경이나 .env를 변경하지 않는다.
모델 목록에서 플랜 계정의 LLM_MODEL 가용성을 확인한다. 접근 불가 모델을 자동 교체하지 않는다.

## 4. 플랜 실제 2턴 스모크 — SC-001

T039 추가 진단(사용자 요청, SC-001 자체는 변경하지 않음):

```powershell
.\.venv\Scripts\python.exe -m scripts.smoke_llm_adapter --live --diagnose
```

진단 모드는 reasoning 항목이 없어도 받은 output 전체의 원형·순서와 대응 결과를
그대로 두 번째 요청에 전달한다. 정상 스모크도 개정 SC-001에 따라 같은 기준을 사용한다.
실제 전송 body의 키 목록, include의 reasoning.encrypted_content 포함 여부,
store 값과 reasoning.effort, SSE 이벤트/added/done 항목 타입별 개수,
reasoning 키 집합·암호화 존재 개수, completed와 반환 output 타입 순서를 남긴다.
fixture 내용·출력 텍스트·토큰·암호화 내용·ID는 기록하지 않는다.
2턴 완료·원형 replay·fixture 정답 여부만 불리언으로 표시한다.
실패 시 오류 코드를 기록하고 중단하며 자동 재호출하지 않는다.
done에만 reasoning이 있으면 문서와 collector를 먼저 보완해 보존한다.
어디에도 없고 2턴이 성공하면 SC-001 개정안을 제안하고 승인 전 명세를 수정하지 않는다.

```powershell
.\.venv\Scripts\python.exe -m scripts.smoke_llm_adapter --live
```

검증 스크립트의 제한된 계약:

1. `docs/DB_SPEC.md` 학생 A의 2026-1 성적 조회에 맞춘 고정 가상 fixture
   (평점 4.20, 18학점)와 `fixture_marker=A04-DEMO-420-18`을 사용한다.
   실제 DB나 쓰기 툴을 사용하지 않는다.
2. 첫 모델 요청은 검증용 get_my_grades 툴 하나와 tool_choice=auto를 사용하고
   instructions로 성적 툴 사용을 요구한다. 실제 호출 1개 여부는 완료 후 엄격히 검사한다.
   두 요청 모두 어댑터 기본값 reasoning.effort=medium을 사용한다.
   completed output 전체와 대응 툴 호출을 확인한다. reasoning이 있으면 암호화 내용까지 보존한다.
3. 그 output 전체를 순서대로 붙이고 call_id·name·namespace가 맞는 결과를 추가한다.
   두 번째 요청은 tool_choice=none으로 완료 응답을 받는다.
4. 후속 요청의 원형 reasoning·호출 대응, 최종 응답의 marker·평점·학점 반영을 검사한다.
   성공 판정은 completed·정답 fixture·이력 보존을 모두 만족해야 한다.
5. 정상 스모크는 모델 요청 2회다. 자동 재시도·계정 전환은 없다.
   예상 밖 추가 호출·한도·중단은 실패로 종료한다. reasoning 부재 자체는 실패가 아니다.

출력은 backend·model, completed_requests=2, 실제 encrypted_items_present 여부,
replay_equal=true, fixture_answer_verified=true, request IDs 등 비밀 없는 요약만 남긴다.
request ID도 [오류 메타데이터 검증](contracts/llm-adapter.md#오류-메타데이터-검증)의
길이·형식 기준을 적용해 부적합 값은 None으로 표시하고 원문을 남기지 않는다.
원본 transcript·암호화 내용·토큰을 저장하거나 출력하지 않는다. 실패는 비정상 종료 코드로 표시한다.
실패 요약에는 stage(첫 완료/암호화 확인/호출 확인/이력 확인/정답 확인),
completed_requests, encrypted_items_present, tool_call_count 등 개수·불리언만 추가할 수 있다.
JSON 검증 실패 때도 실제 완료한 요청 수를 유지하며, 완료 응답을 받은 뒤의 인수 실패는
stream_started=true로 표시한다. 이 값은 업무 실행을 뜻하지 않는다.
이 진단을 얻기 위한 수동 재검증은 기존 실패와 구분해 기록하며 스크립트의 자동 재시도는 하지 않는다.

## 5. 예비 방식 오프라인 검증 — SC-002 실호출 범위 외

SC-002 실호출 상태는 **범위 외(크레딧 미사용 방침)**다. API 키를 발급하거나 실제 호출하지 않는다.
설정 1개 전환·인증 외 동일 wire body·결과 계약은 아래 mock 테스트로 검증한다.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/contract/test_llm_wire.py tests/unit/test_llm_config.py -q
```

가짜 API 키와 가짜 응답만 사용한다. chatgpt_plan 스모크의 정상 실행 1건은 모델 요청 2회다.
api_key --live는 외부 요청 전에 scope_out·종료 코드 2로 중단한다.
원격 저장소 확인·공개 작업은 하지 않고 git check-ignore로 .env·토큰·DB·로그 제외를 확인한다.
미실행·실패·SKIP을 성공으로 보고하지 않는다.

## 6. 완료 판정과 장애 대응

- 네트워크 없는 검증 결과와 Windows 권한 검증을 남긴다.
- SC-001은 실제 플랜의 반환 항목 원형 보존·2턴 완료·fixture 정답으로 판정한다(2026-11-19 승인).
- SC-002 실호출은 "범위 외(크레딧 미사용 방침)"로 기록하고 오프라인 전환 증거를 남긴다.
- 만료 토큰 갱신·로그인 실패·격리는 SC-003~005의 mock 결과를 참조한다.
- 429·403은 즉시 중단하고 표시된 한도·자격 안내를 따른다. 자동 재시도나 API 키 전환을 하지 않는다.
- 인증 실패 시 비밀을 복사하거나 공유하지 않는다. 저장·권한·선택 profile을 로컬에서 점검한다.

## 구현 검증 기록 (2026-11-17)

- Setup: Python 3.14.3, openai 3.52.0, HTTPX2 2.16.2. 런타임·개발 의존성 고정, pip check 통과.
- US1: 미구현 import 실패 확인 후 구현, 가상 SSE·인증·스모크 12개 검증 통과.
- US2: 미구현 catalog 실패 확인 후 구현. 설정·전환·catalog와 US1 회귀 검증 통과.
- SC-001의 실제 연결은 오프라인 성공으로 대체하지 않는다. SC-002 실호출은 사용자 지시로 범위 외다.
- US3: 인증·저장·CLI·wire 34 passed, 1 skipped. Windows owner-only DACL 허용/거부와 프로세스 간 갱신 1회 검증 통과. SKIP은 POSIX mode 전용 1개.
- US4: 오류 분류 미구현 11건 실패 확인 후 보완. 오류·stream·스모크 47 passed. quota/403 재시도 0회, 메타데이터 허용/거부 경계·최종 retryable 우선 규칙·실패 시 부분 결과 폐기 통과.
- 최종 오프라인: `.venv/Scripts/python.exe -m pytest tests/unit tests/contract -q` → **101 passed, 1 skipped** (7.59s). SKIP은 Windows에서 실행할 수 없는 POSIX mode 검사 1개이며 Windows DACL 허용/거부 검증은 통과했다.
- `pip check`: No broken requirements found. `git check-ignore`로 .env, .local/chatgpt_auth.json, app.db, logs/test.log, frontend/src/App.jsx 제외를 확인했다. API 키·원격 저장소 확인은 사용자 지시로 진행하지 않는다.
- SC-002 실호출: **범위 외(크레딧 미사용 방침)**. 설정 전환·같은 body/DTO·catalog는 가짜 인증/응답으로 검증했고 api_key --live는 네트워크 전에 차단한다.
- SC-003~SC-005: 오프라인 검증 통과. SC-001은 개인 플랜 실제 인수 결과를 별도로 기록한다.
- T038: 본인 ChatGPT OAuth 완료, profile=default, state=READY, plan_enabled=true. 공식 models 조회에서 gpt-6.1-sol 가용 확인. 인증 파일의 내용은 출력하지 않았으며 로컬 사용자 전용 권한으로 저장했다.
- 실호출 진단: 첫 completed 응답에 툴 호출 1개가 있었지만 reasoning 항목이 0개인 실행은 SC-001 실패로 처리했다. 기본 추론 설정 대신 명시적 high를 사용하는 인수 계약을 먼저 추가한다. 수동 재검증과 최초 실패를 성공 횟수에 합산하지 않는다.
- high + required도 reasoning 항목 0개로 실패했다. 강제 툴 선택에 의존하지 않는 auto 시나리오로 수정하고 동일한 툴 1개·암호화 존재·2턴 완료 조건을 유지한다. 원인이 required라고 단정하지 않으며 결과로만 판정한다.
- high + auto에서도 gpt-6.1-sol의 reasoning 항목은 0개였다. 실제 catalog에 있는 gpt-6-astra를 별도 명시 설정으로 한 번 검증한다. CLI의 자동 모델 전환은 추가하지 않으며 기본 LLM_MODEL은 유지한다.

## 추가 진단 전 검증 결과 (2026-11-17)

상태: **40/41 작업 완료, T039 / SC-001 미완료. A-04 전체 완료로 선언하지 않는다.**

최종 명령 `python -m pytest tests/unit tests/contract -q` 결과는 **109 passed, 1 skipped (9.93s)**다.
Windows owner-only DACL 정상·광범위 권한 거절, 프로세스 간 rotating refresh 경합 테스트가 통과했다.
SKIP 1개는 Windows에서 실행할 수 없는 Unix mode 전용 검사다.
가짜 전송·JWT·토큰만 사용했으며 외부 네트워크와 실제 학사 DB는 사용하지 않았다.

실제 OAuth와 catalog 조회는 성공했다. 보관한 비밀 없는 실호출 진단은 다음과 같다.
각 실행은 첫 completed 응답 뒤 암호화 항목 부재로 종료 코드 2로 중단했으며
두 번째 요청은 보내지 않았다. 토큰·원본 transcript·암호화 내용은 저장하지 않았다.

| 명시 설정 | completed | 툴 호출 | reasoning 항목 | 결과 |
|---|---:|---:|---:|---|
| gpt-6.1-sol, 기본 effort, required | 1 | 1 | 0 | 실패 |
| gpt-6.1-sol, high, required | 1 | 1 | 0 | 실패 |
| gpt-6.1-sol, high, auto | 1 | 1 | 0 | 실패 |
| gpt-6-astra, high, auto | 1 | 1 | 0 | 실패 |

이 표는 결과가 보관된 진단별 요약이며 초기 조사 호출을 포함한 전체 과금·플랜 차감량 표가 아니다.
초기 실패 이후 수동 진단 호출을 수행했으며 SDK·스크립트의 자동 재시도는 0회다.
실제 플랜 사용량이나 서비스 내부 원인은 추정하지 않는다.
gpt-6-astra는 해당 명령의 환경값으로만 선택했고 기본 설정은 gpt-6.1-sol이다.
동일한 부재가 반복되어 추가 실호출은 중단했다. 계정·모델이 실제 reasoning 항목을 반환하는
조건을 확인한 뒤 명시적으로 다시 인수해야 한다. 없던 항목을 만들거나 mock으로 대체하지 않는다.

| 요구사항 | 증거 | 상태 |
|---|---|---|
| FR-001 | test_llm_wire: 양 backend 같은 요청·결과 | 오프라인 통과 |
| FR-002 | test_llm_config / test_backends_body_identical | 오프라인 통과 |
| FR-003 | 설정·누락 인증·부적합 요청의 전송 전 거부 | 오프라인 통과 |
| FR-004 | test_chatgpt_auth / CLI, 실제 개인 로그인 | 오프라인·실제 인증 통과 |
| FR-005 | 저장 원자성·Windows DACL·비밀 비노출, git check-ignore | 통과 |
| FR-006 | test_llm_wire / test_llm_history: instructions·전체 input | 오프라인 통과 |
| FR-007 | 호출자 runtime context 변경 없음 | 오프라인 통과 |
| FR-008 | test_llm_stream: completed 확인·중단/취소 정리 | 오프라인 통과 |
| FR-009 | test_llm_history, done의 암호화 필드 보존 회귀 | 오프라인 통과; 실제 인수 미완료 |
| FR-010 | 가상 2턴·call_id/name/namespace 보존 | 오프라인 통과; 실제 인수 미완료 |
| FR-011 | 업무 툴 정의 전달·요청 반환, 어댑터의 직접 실행 없음 | 통과 |
| FR-012 | test_llm_errors: quota/403·요청 1회 | 오프라인 통과 |
| FR-013 | 자동 모델/계정/backend 전환·재시도 없음 | 통과 |
| FR-014 | typed error·부분 결과 없음·호출자 상태 불변 | 오프라인 통과 |
| FR-015 | 복수/없는 reasoning·확장/null·순서·빈 이력 격리 | 오프라인 통과 |
| FR-016 | 실제 자격증명 없이 전체 테스트, 암호화 부재 성공 오인 방지 | 통과 |

| 성공 기준 | 판정 |
|---|---|
| SC-001 | **미완료** — 실제 첫 응답에 reasoning 항목이 없어 암호화 이력 2턴 왕복 증거 없음 |
| SC-002 실호출 | **범위 외(크레딧 미사용 방침)** — api_key 경로는 가짜 응답 검증만 통과 |
| SC-003 | 오프라인 통과 — 한도/자격/실패/중단의 성공 오인·부분 실행·자동 재시도 0건 |
| SC-004 | 오프라인 통과 — 로그인·재사용·갱신·실패와 보호 저장, 실제 로그인도 성공 |
| SC-005 | 오프라인 통과 — 원형 이력·다음 사용자 메시지·빈 이력·다른 대화 격리 |

`git check-ignore -v .env .local/chatgpt_auth.json app.db logs/test.log frontend/src/App.jsx`
로 모두 제외됨을 확인했고 `.env.example`은 제외되지 않았다. 원격 저장소 검증·공개·배포는
사용자 지시로 수행하지 않았다. 원본 인증 파일은 읽어 출력하지 않았다.

## 개정 전 T039 추가 진단 결과 (2026-11-17, 이력)

`--live --diagnose` 1회로 실제 응답 2회 completed, replay_equal=true,
fixture_answer_verified=true를 확인했다. 두 턴의 added/done/completed에서 reasoning은
모두 0개였다. 본문 키·지정 요청 옵션·SSE 타입별 개수와 SC-001 개정안은
[t039-diagnosis.md](t039-diagnosis.md)에 기록했다. 전체 오프라인 검증은
112 passed, 1 skipped다. 현재 SC-001과 spec.md는 바꾸지 않았고 T039는 승인 대기로 남긴다.

## 개정 전 reasoning_tokens 추가 진단 (2026-11-19, 이력)

실제 플랜 2턴에서 completed 2개를 받았다. 두 턴 모두
`usage.output_tokens_details.reasoning_tokens` 필드가 존재했고 수치는 명시적 0이었다.
부재와 0을 구분하며 다른 usage 값·응답 내용은 출력하지 않는다.
상세 기록은 [t039-diagnosis.md](t039-diagnosis.md)를 따른다.
전체 오프라인 회귀: **121 passed, 1 skipped (10.15s)**.
spec.md 및 현재 SC-001은 변경하지 않았다.

## 승인 개정 후 A-04 완료 (2026-11-19, 최신)

SC-001 개정안과 연동 문구를 사용자 승인으로 반영했다. 실제 completed 2회,
replay_equal=true, fixture_answer_verified=true의 기존 실호출 증거로 SC-001은 통과다.
반환된 암호화 추론 항목의 원형 보존은 계속 필수이며, 항목 부재는 실패가 아니다.
A-04 작업은 41/41 완료다. SC-002 실호출은 범위 외(크레딧 미사용 방침)를 유지한다.
추론 항목의 실제 왕복은 [A-04b](a04b-diagnostic.md)의 별도 후속 진단으로 진행한다.
개정 기준과 A-04b의 예산/타임라인/재생/요약 분기를 포함한 전체 오프라인 검증:
**130 passed, 1 skipped (10.22s)**. SKIP은 Windows에서 해당하지 않는 Unix mode 검사다.

## 별도 A-04b 완료 (2026-11-19)

실호출은 최대 예산인 3회만 사용했고 모두 completed였다. 추론 토큰은 순서대로
0 / 40 / 15였다. 두 번째 응답의 실제 암호화 reasoning 항목 1개를 원형·순서 그대로
세 번째 요청에 재전송했고 completed·fixture 정답·wire input 동일성을 모두 확인했다.
summary=auto는 사용하지 않았다. 일반 timeout은 변경하지 않았다.
자세한 타임라인과 판단은 [A-04b 기록](a04b-diagnostic.md)을 따른다.

## 최종 재검증·완료 판정 (2026-11-19)

추가 실호출 없이 전체 오프라인 회귀 **130 passed, 1 skipped (10.77s)** 및 pip check를
다시 통과했다. 기존 실제 암호화 항목 왕복 증거·41/41 작업·비밀 제외·일반 timeout 유지도
재확인했다. 승인된 범위에서 **001-llm-adapter COMPLETE**로 확정한다.
상세 증거와 범위 한계는 [최종 완료 판정](completion-review.md)에 기록했다.

## 기본 effort 조정 (2026-11-19)

사용자 요청으로 일반 요청과 스모크의 기본 reasoning.effort를 medium으로 명시했다.
호출자가 명시한 high/low는 우선하며 None은 필드를 생략한다. 완료된 A-04b 진단의
명시적 high와 실호출 이력은 유지한다. 실호출 없이 전체 오프라인 회귀를 실행해
**130 passed, 1 skipped (11.20s)**를 확인했다.

## SPEC v3.9 교차 검증 반영 (2026-11-19, 최신)

공통 요청의 parallel_tool_calls:false 누락을 수정하고 양 backend wire 계약에 반영했다.
SPEC·백로그는 done 원형 보존/완료 확인, 개정 SC-001·A-04b 완료, API 키 실호출·원격 확인 제외 범위와 일치시켰다.
done 순서·원형 보존과 불일치/완료 누락에 대한 회귀 사례 7개를 추가했다.
전체 오프라인 검증 **137 passed, 1 skipped (8.56s)** 및 pip check 통과.
실행 명령·Windows 임시 폴더 권한 대응·각 불일치의 해소 근거는 [완료 판정](completion-review.md#spec-v39-교차-검증-반영-2026-11-19)에 기록했다.
추가 실호출은 없으며 새 parallel_tool_calls 옵션의 플랜 실호출 수용 여부는 미검증이다.
기존 실제 2턴 및 A-04b 왕복 증거와 새 요청 body의 오프라인 검증을 구분한다.
