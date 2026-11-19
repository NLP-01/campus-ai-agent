# Quickstart: A-01 구현 및 오프라인 검증

2026-11-19 구현 인수 완료. 아래 소스/테스트가 존재하며 전체 오프라인 241 passed, 1 skipped를 확인했다.
완료 범위는 A-01 라이브러리와 가짜 외부 포트의 계약이다. 실제 G/S/P 합류는 6절에 남긴다.
명세는 [spec.md](spec.md), 결정은 [research.md](research.md), 상세 계약은 [contracts](contracts/agent-engine.md)를 따른다.

## 1. 사전 조건

- 저장소 루트 `C:/dev/campus-ai-agent`에서 실행한다.
- 기존 Python 3.14 가상환경과 고정된 requirements-dev.txt를 사용한다. 추가 패키지는 없다.
- A-04의 기존 테스트가 통과하는 기준을 유지한다. 개인 토큰·API 키·업무 DB는 필요 없다.
- ModelPort/ToolAccess/ApprovalPort/ContextProvider는 정해진 응답을 주는 가짜 공급자를 사용한다.
- tests/conftest.py의 실제 네트워크 차단을 유지한다. 실제 한도를 소진하는 테스트는 하지 않는다.

필요한 환경 준비(이미 설치됐으면 생략):

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
```

테스트 파일이 아직 없다는 오류를 통과 또는 SKIP으로 기록하지 않는다.

Windows의 기존 pytest 임시 폴더/캐시 ACL 충돌을 피하도록 아래 함수를 먼저 정의한다.
테스트는 네트워크 차단 fixture를 유지하며, Windows 샌드박스에서 임시 폴더 접근이 거부되면
동일한 오프라인 명령을 샌드박스 밖에서 실행한다. 실제 인증·네트워크 사용을 허용하는 변경은 하지 않는다.

```powershell
function Invoke-AgentTests {
    param([string[]]$TestPaths)
    $agentTestTemp = Join-Path 'C:\dev\campus-ai-agent' ('pytest-cache-files-agent-' + [guid]::NewGuid().ToString('N'))
    if (Test-Path -LiteralPath $agentTestTemp) { throw 'Expected a new test directory' }
    & .\.venv\Scripts\python.exe -m pytest @TestPaths -q --tb=short -p no:cacheprovider --basetemp $agentTestTemp
    if ($LASTEXITCODE -ne 0) { throw 'Agent tests failed' }
}
```

## 2. 읽기 루프와 예산

```powershell
Invoke-AgentTests @('tests/unit/test_agent_loop.py', 'tests/unit/test_agent_limits.py')
```

| 시나리오 | 기대 결과 |
|---|---|
| 한 번 조회, 조회→추가 조회→설명 | 모든 결과가 원 호출에 대응되고 최종 설명을 받음 |
| mixed text+복수 reads | 원순서 실행, 중간 텍스트로 조기 종료하지 않음 |
| `[write_A, read_B]` | read_B→prepare_A 실행, 결과 이력 A→B; 원래 ordinal 유지 |
| `[read_A, write_B, read_C]` | read_A→read_C→prepare_B 실행, 결과 이력 A→B→C |
| 도구 없는 텍스트, reasoning 없음 | 불필요한 호출/항목 생성 없이 정상 완료 |
| 0/1/8/9개, 한 응답에 9개 | 8개까지만 처리, 9+ 실행 0회, 결과 슬롯 종료 사유 대응 |
| 8번째 hold→resume | 같은 예산 유지, 추가 도구 실행 0회, 결과 설명은 가능 |
| 중복/빈 call_id | 배치 실행 0회, 기존 이력 손상 없음 |
| 이름/namespace/인자 invalid | 실행 0회, INVALID_TOOL_CALL, 같은 한도 안에서만 수정 가능 |
| AMBIGUOUS_ENTITY 뒤 상세조회 | 학생 선택 전 후속 실행 0회, 질문 또는 고정 선택 안내 |

## 3. 승인 중단·재개

```powershell
Invoke-AgentTests @('tests/unit/test_agent_approval.py', 'tests/contract/test_agent_ports.py')
```

가짜 G는 승인 실행을 대신 시연하는 production 도구가 아니라 계약 검증용이다.

| 시나리오 | 기대 결과 |
|---|---|
| 혼합 배치의 reads→hold→resume | 같은 배치 reads는 모두 보류 전에 완료; 보류 중 추가 작업/모델 0회, 재개 시 read 재실행 0회 |
| `[write, ambiguous_read, read]` 또는 읽기 예외 | 첫 write prepare 0회; 남은 유효 요청은 선택/실패 사유로 닫고 기존 읽기·거부 결과 보존 |
| 첫 write 사전 거절 + 다음 write | 카드 0개, 다음 write는 ONE_APPROVAL_AT_A_TIME |
| hold+extra writes+overflow | 카드 최대 1개 유지, 추가 writes 준비 0회, 재개 후 한도 안내 |
| CONFIRMED/CANCELLED/EXPIRED/FAILED | G tool payload 원형 소비, HTTP 오류와 혼동 없음 |
| 클라이언트 위조 result, 다른 owner/action/call | 실행/재개 불가, 신뢰된 G 결과만 사용 |
| 중복 CONFIRMED, 설명 실패 후 동일 결정 | payload 반영 1회, 도구·모델 재실행 0회 |
| 채팅 "응 해줘" | 승인 0회, G supersede→USER_SUPERSEDED 뒤 새 메시지 |
| G 연결 없음/대체 실패 | 쓰기 실행 0회, 안전한 중단·유효 pending 유지 |

## 4. 이력·격리·동시 처리

```powershell
Invoke-AgentTests @('tests/unit/test_agent_conversations.py', 'tests/contract/test_agent_history.py')
```

- A학생 세션1의 대화를 A학생 세션2/B학생 세션에서 조회·추가·재개한다.
  모두 동일 NOT_FOUND, 모델/도구/G 호출 0회여야 한다.
- 같은 대화 후속 메시지에는 전체 이력을 유지하고, 새 대화/로그아웃/재시작/리셋은 해당 범위를 비운다.
  업무 결과 삭제 호출은 0회다.
- 각 모델 호출 직전에 업무 날짜/학기를 변경한다. 최신 지침과 불변 원형 이력이 함께 전달돼야 한다.
- reasoning 없음/복수·확장 필드·명시 null·call_id/name/namespace·배열 순서를 보존한다.
  A-04 MockTransport가 받은 후속 input과 기대 이력을 비교한다. 암호화 sentinel을 출력하지 않는다.
- 반환 view/가짜 모델 입력을 변경해도 store가 바뀌지 않는지 확인한다.
- asyncio.Event로 모델/read/prepare를 각각 멈춘 뒤 삭제/로그아웃/리셋하고 해제한다.
  이력 부활·후속 도구·늦은 카드 게시는 0회여야 한다. 늦은 hold는 G 정리 참조가 남아야 한다.
  정리 참조에는 STARTED prepare도 포함하고 G 정리 완료 뒤 늦은 PREPARED 생성도 없어야 한다.
- 승인 결과 APPLIED 뒤 모델 설명/후속 배치 read 대기에서 취소한다. 유효 대화의 receipt는 FINISHED/stopped이고,
  같은 결정 재전송에 도구·모델 추가 호출이 없어야 한다. 삭제된 대화의 receipt는 복구하지 않는다.
- submit/resume를 동시에 진입시켜 하나만 admission 성공하는지 확인한다.
  오래된 finally가 새 operation의 busy를 해제하면 실패다.
- view/notice/예외/로그에 raw reasoning·토큰·원 예외가 포함되지 않아야 한다.

초기화 반환 DTO는 [데이터 모델 8.1](data-model.md#81-clearresult--resetresult--cleanupfailure)에 맞춰 검증한다.

| 초기화 사례 | 기대 결과 |
|---|---|
| 정리 대상 없음 | memory_cleared=true, cleanup_status=complete, 빈 cleanup_failures, G 호출 0회 |
| 모든 정리 성공 | 제거한 대화 수와 invalidated_count 일치, complete, 빈 failures |
| 일부/전부 정리 실패·완료 미확인 | memory_cleared=true, incomplete, 실패/미확인 참조만 failures에 포함; 성공 참조 제외 |
| G 미연결인데 정리 대상 있음 | incomplete와 모든 미확인 참조 반환, 메모리 복구 0회 |
| pending/STARTED의 중복 correlation | 정리 호출 1회; 성공/실패 참조 중복 없음 |
| 빈 세션/런타임 초기화 | count=0, complete, 빈 failures; 해당 epoch 무효화 |
| 미존재/타 소유자 단일 대화 삭제 | 동일 NOT_FOUND, 삭제 성공 DTO/이력 접근/G 호출 없음 |

ClearResult.scope는 conversation/session, ResetResult.scope는 runtime이다. failures는 P/G 재조정용 내부
복사본이며 원문·인자·토큰을 담거나 학생 messages로 직렬화하지 않는다. 정리 실패 후에도 다른 참조의 정리를 시도한다.
취소는 성공 반환으로 바꾸지 않고 재전파하며 메모리를 복구하지 않는다.

## 5. 라이브러리 통합 및 전체 회귀

```powershell
Invoke-AgentTests @('tests/integration/test_agent_scenarios.py')
Invoke-AgentTests @('tests/unit', 'tests/contract', 'tests/integration')
.\.venv\Scripts\python.exe -m pip check
```

통합 테스트는 실제 A-01 라이브러리와 가짜 외부 포트를 사용한다. HTTP 서버/프론트·실제 DB를
연결한 전체 학교 업무 E2E는 아니다. 전체 회귀에서 기존 A-04 테스트를 제외하거나 약화하지 않는다.

SC-001은 대표 조회/질문 4종, SC-002는 예산 경계, SC-003은 문맥·초기화·소유권·최신 컨텍스트,
SC-004는 결정/대체/중복, SC-005는 원형/비노출, SC-006은 실패/경합, SC-007은 네트워크 없는
재현으로 각각 증명한다. 결과에는 실제 실행한 명령·통과/실패·OS 전용 SKIP을 구분해 기록한다.

## 6. 후속 합류 검증

- A-02 연결: 전체 16개 등록·스키마·지침과 readonly/write 구분을 같은 포트에 제공한다.
- G/S/P 연결: DB_SPEC의 좌석 조회→승인/거절→Verify→동일 대화 재개와 휴학 신청을 확인한다.
  서버 제공 카드와 실제 대상 일치, 중복 승인 1회 실행, 다른 세션 재개 거절도 포함한다.
- 새 대화/로그아웃/재시작/리셋과 실제 G 초안 수명 정리의 합류는 그 기능 구현 뒤 재검증한다.
- A-03 연결: 재시도가 단일 계층에서만 적용되고, quota/403·부분 스트림에는 재시도하지 않는지 확인한다.
- 새로운 실제 모델 호출은 이 계획에서 요구하지 않는다. 필요할 때 별도 시나리오·예산을 정한다.
  API 키 실호출 범위 외 방침과 A-04b의 소진된 3회 예산을 그대로 유지한다.

## Implementation progress (2026-11-19)

- T001 baseline: 137 passed, 1 skipped (11.31s); pip check passed. Secret ignore rules verified.
- T003 RED: missing conversation module confirmed before implementation. Foundation checkpoint: 90 passed, 1 skipped (9.68s), including DTO contracts and existing A-04 unit/wire tests.
- T012-T014 RED: missing orchestrator confirmed. US1 checkpoint: 26 passed; read-only loop, ambiguity, JSON/call-ID rejection, fresh context, ninth-call stop, raw history and actual adapter MockTransport verified.
- Approval tests written before implementation: 10 failed, 27 passed (US1 and initial rejection already pass).
- Tests use fake providers and network guard. Windows temporary-directory ACL requires running pytest outside the sandbox with a unique ignored workspace basetemp and cacheprovider disabled. No live inference or credential reads.

## 최종 인수 결과 (2026-11-19)

**판정: A-01 라이브러리 COMPLETE, T001~T054 54/54 완료.**

- 승인 경계 체크포인트: 38 passed (2.07s).
- 수명·경합 체크포인트: 58 passed (2.25s). 초기화 구현 전 16 failed를 재현한 뒤 통과했다.
- 한도·예외·취소 및 카드 조회 실패 보완 후 전체: 219 passed, 1 skipped (12.40s).
- 식별자 결속·busy·승인 적용 후 삭제·세션 범위·조회 경합 추가 후: 236 passed, 1 skipped (11.93s).
- 잘못 연결된 카드 공개를 2 failed로 재현한 뒤 action_id/status 검사를 보완했다.
- 최종 명령: `Invoke-AgentTests @('tests/unit', 'tests/contract', 'tests/integration')`와 같은 pytest 인자,
  고유 basetemp·`-q --tb=short -p no:cacheprovider` 사용 → **241 passed, 1 skipped (11.46s)**.
- `pip check`: No broken requirements found. SKIP 1개는 Windows에 해당하지 않는 Unix mode 검사다.
- 신규 A-01 테스트 104개와 기존 A-04 테스트 137개가 통과했다. 기존 네트워크 차단 fixture를 유지했다.

| 요구사항 | 구현·검증 근거 | 결과 |
|---|---|---|
| FR-001·014 | SessionOwner·ConversationStore; test_agent_ports/conversations의 owner·동일 NOT_FOUND·busy 검증 | 통과 |
| FR-002~003·006 | 읽기 반복·서비스 payload 보존; loop/approval/scenarios의 reads 우선 실행·원순서 flush | 통과 |
| FR-004~005 | JSON/중복 키/비유한 값/namespace/call_id·ordinal; ports/loop/limits | 통과 |
| FR-007~010 | G prepare/resolve/supersede·receipt; approval/ports/scenarios의 모든 결정·위조·중복·대체 실패 | 통과 |
| FR-011·020 | 원형/공개 이력 분리·깊은 복사; history의 실제 A-04 MockTransport·cipher·확장/null·변경 격리 | 통과 |
| FR-012~013 | 매 요청 서버 컨텍스트·전체 메모리 이력; loop/history/scenarios | 통과 |
| FR-015~016 | ClearResult/ResetResult·CleanupFailure; conversations/scenarios의 초기화 범위·부분 실패·G 미연결·fencing | 통과 |
| FR-017~019 | 안전한 실패·취소·lease·단일 어댑터; loop/approval/conversations/limits와 소스 정적 검사 | 통과 |
| FR-021 | 가짜 공급자·Event·MockTransport·기존 네트워크 차단 fixture | 통과 |

| 성공 기준 | 재현된 사례 | 결과 |
|---|---|---|
| SC-001 | 단일·연속·복수 조회·후보 선택 및 후속 선택 메시지 | 통과 |
| SC-002 | 0/1/8/9, 9개 배치, 8번째 hold/resume, 원래 ordinal과 읽기 우선 실행 | 통과 |
| SC-003 | 같은 대화·새 대화·로그아웃·새 store·리셋·타 학생·타 세션·컨텍스트 변경 | 통과 |
| SC-004 | reads 우선/첫 쓰기만 카드·거절/만료/실패/확정·대체·중복·새 카드 보존 | 통과 |
| SC-005 | reasoning 없음/복수·혼합 출력·확장/null·원순서 및 public 비노출 | 통과 |
| SC-006 | invalid/모델 오류 7종/도구 예외/UNKNOWN/busy/취소/삭제 경합·정리 없음/성공/일부·전부 실패 | 통과 |
| SC-007 | 전체 외부 호출을 가짜 응답으로 재현하고 실제 네트워크를 차단 | 통과 |

소스 검사에서 SDK 직접 호출·write executor·SQL/DB·eval·자격증명 파일 읽기·로그 파일 추가는 없었다.
git check-ignore로 .env·토큰·진단·DB·로그·프론트 제외를 재확인했다. 요구사항 체크리스트 해시는 유지했다.
확장 후크 파일은 없으며 Git 커밋·브랜치·원격 작업은 수행하지 않았다.

추가 실호출은 0회다. A-04b 시작 표식과 3회 소진 기록은 유지했고 진단의 high/300초를 재사용하지 않았다.
실제 G의 버튼 승인·트랜잭션·DB Verify·재시작 초안 만료, A-02 전체 등록, A-03 정책, P/F 연동은
이번 가짜 포트 인수로 완료 처리하지 않는다. 6절의 후속 합류 검증이 필요하다.

검증기 참조 보존의 추가 계약 테스트에서 서비스 객체 복제를 1 failed로 재현했다. 불변 ToolDescriptor의
복사는 검증기 참조를 유지하도록 보완했으며, 위 최종 241 passed 결과는 이 수정과 추가 테스트를 포함한다.
