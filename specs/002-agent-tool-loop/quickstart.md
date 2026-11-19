# Quickstart: A-01 구현 후 검증 안내

2026-11-19 계획 산출물이다. 아래 소스/테스트는 구현 단계에서 생성한다.
현재 이 명령을 실행해 기능 통과를 확인했다는 뜻이 아니다.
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

## 2. 읽기 루프와 예산

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_agent_loop.py tests/unit/test_agent_limits.py -q
```

| 시나리오 | 기대 결과 |
|---|---|
| 한 번 조회, 조회→추가 조회→설명 | 모든 결과가 원 호출에 대응되고 최종 설명을 받음 |
| mixed text+복수 reads | 원순서 실행, 중간 텍스트로 조기 종료하지 않음 |
| 도구 없는 텍스트, reasoning 없음 | 불필요한 호출/항목 생성 없이 정상 완료 |
| 0/1/8/9개, 한 응답에 9개 | 8개까지만 처리, 9+ 실행 0회, 결과 슬롯 종료 사유 대응 |
| 8번째 hold→resume | 같은 예산 유지, 추가 도구 실행 0회, 결과 설명은 가능 |
| 중복/빈 call_id | 배치 실행 0회, 기존 이력 손상 없음 |
| 이름/namespace/인자 invalid | 실행 0회, INVALID_TOOL_CALL, 같은 한도 안에서만 수정 가능 |
| AMBIGUOUS_ENTITY 뒤 상세조회 | 학생 선택 전 후속 실행 0회, 질문 또는 고정 선택 안내 |

## 3. 승인 중단·재개

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_agent_approval.py tests/contract/test_agent_ports.py -q
```

가짜 G는 승인 실행을 대신 시연하는 production 도구가 아니라 계약 검증용이다.

| 시나리오 | 기대 결과 |
|---|---|
| read→hold→tail read | 보류에서 모델·tail 실행 0회, 결정 후 tail 순서 유지 |
| 첫 write 사전 거절 + 다음 write | 카드 0개, 다음 write는 ONE_APPROVAL_AT_A_TIME |
| hold+extra writes+overflow | 카드 최대 1개 유지, 추가 writes 준비 0회, 재개 후 한도 안내 |
| CONFIRMED/CANCELLED/EXPIRED/FAILED | G tool payload 원형 소비, HTTP 오류와 혼동 없음 |
| 클라이언트 위조 result, 다른 owner/action/call | 실행/재개 불가, 신뢰된 G 결과만 사용 |
| 중복 CONFIRMED, 설명 실패 후 동일 결정 | payload 반영 1회, 도구·모델 재실행 0회 |
| 채팅 "응 해줘" | 승인 0회, G supersede→USER_SUPERSEDED 뒤 새 메시지 |
| G 연결 없음/대체 실패 | 쓰기 실행 0회, 안전한 중단·유효 pending 유지 |

## 4. 이력·격리·동시 처리

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_agent_conversations.py tests/contract/test_agent_history.py -q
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
- 승인 결과 APPLIED 뒤 tail/설명 대기에서 취소한다. 유효 대화의 receipt는 FINISHED/stopped이고,
  같은 결정 재전송에 도구·모델 추가 호출이 없어야 한다. 삭제된 대화의 receipt는 복구하지 않는다.
- submit/resume를 동시에 진입시켜 하나만 admission 성공하는지 확인한다.
  오래된 finally가 새 operation의 busy를 해제하면 실패다.
- view/notice/예외/로그에 raw reasoning·토큰·원 예외가 포함되지 않아야 한다.

## 5. 라이브러리 통합 및 전체 회귀

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/test_agent_scenarios.py -q
.\.venv\Scripts\python.exe -m pytest tests/unit tests/contract tests/integration -q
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
