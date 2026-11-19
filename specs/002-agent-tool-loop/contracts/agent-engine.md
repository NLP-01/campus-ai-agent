# Contract: AgentEngine 공개 라이브러리

모듈은 `backend.agent.orchestrator`다. DTO는 [data-model.md](../data-model.md),
의존성은 [dependency-ports.md](dependency-ports.md), 수명은 [conversation-lifecycle.md](conversation-lifecycle.md)를 따른다.
아래는 내부 Python 계약이며 신규 REST endpoint가 아니다.

## 1. 진입점

| 메서드 | 입력 | 결과 |
|---|---|---|
| submit | owner, message, conversation_id=None | TurnResult |
| resume | owner, conversation_id, action_id | TurnResult |
| view | owner, conversation_id | ConversationView |
| clear_conversation | owner, conversation_id | ClearResult |
| clear_session | 검증된 owner | ClearResult |
| reset_runtime | 신뢰된 관리자/시작 절차 | ResetResult |

모든 메서드는 async다. create는 submit의 ID 미지정 때만 허용한다.
명시한 ID가 없거나 다른 owner면 NOT_FOUND다. owner 누락은 UNAUTHENTICATED,
빈 message 등 형식 오류는 INVALID_PARAMETER이며 모델/도구를 호출하지 않는다.
resume는 confirmed/result 같은 클라이언트 payload를 받지 않고 G의 resolve를 조회한다.
API 소유권·관리자 검증은 P에서 수행하며 엔진도 owner/대화의 일치를 별도로 검사한다.
ClearResult/ResetResult와 G 정리 실패 표현은 [데이터 모델 8.1](../data-model.md#81-clearresult--resetresult--cleanupfailure)을 따른다.

## 2. submit의 반복 계약

1. 짧은 저장소 임계 구역에서 owner/세대 확인과 lease 발급. busy이면 notice만 반환한다.
2. 대기가 있으면 먼저 G의 supersede 완료 결과를 연결한다. 실패하면 새 메시지를 추가하지 않는다.
3. 사용자 항목을 raw/public 이력에 한 번 추가하고 새 TurnFrame의 예산을 0으로 시작한다.
   이 턴에서 사용할 카탈로그를 한 번 snapshot한다.
4. 모든 과거 호출 결과가 채워졌는지 확인하고 매번 최신 ContextProvider를 조회한다.
   카탈로그는 턴 시작 snapshot을 승인 재개까지 재사용한다.
5. A-04 LLMRequest에 전체 raw_items의 복사본, 렌더링된 instructions, 제공받은 function schemas를 보낸다.
   기본 medium을 그대로 사용한다. 이전 response ID·원격 대화·별도 SDK를 사용하지 않는다.
6. 정상 완료 output의 call_id 무결성을 배치 전체에서 먼저 검사한다. 실패 시 도구 실행 없이
   INVALID_TOOL_CALL에 해당하는 안전한 프로토콜 notice로 끝내며 직전 체크포인트를 유지한다.
7. 정상 output 전체를 private raw 이력과 BatchFrame에 한 번 기록하고 결과 슬롯을 만든다.
8. 아래 우선순위로 분류한 뒤 유효 읽기 전체→첫 쓰기 준비 순서로 처리한다.
   슬롯이 전부 닫히면 실행 순서와 무관하게 원 call 순서로 결과를 한 번 flush한다.
9. 도구가 없고 최종 텍스트가 있으면 completed다. 설명·도구·카드가 모두 없으면 stopped다.
   도구가 있었다면 한도/선택/대기 상태에 맞춰 반복하거나 종료한다.

매 외부 await 후와 다음 실행/commit/응답 게시 전에 lease를 검사한다. 무효하면 기존 대화를
다시 만들지 않고 NOT_FOUND로 종료한다. 이미 시작한 외부 동작을 취소/롤백한 것으로 표현하지 않는다.

## 3. 배치 예약과 처리 우선순위

배치 ingestion에서 각 call에 누적 ordinal을 배정한다. 1~8만 예약하고 9+는 한도 결과로 닫는다.
예약된 invalid·거절·hold도 예산에 포함한다. resume는 예약 ordinal을 재집계하거나 초기화하지 않는다.
ordinal과 첫 등록 write 위치는 원래 호출 순서에 고정하고 읽기 우선 실행을 이유로 재배정하지 않는다.

| 순서 | 판정 | 결과 |
|---|---|---|
| 1 | call_id 누락/중복/기존 충돌 | 배치 전체 실행 0회, 프로토콜 종료 |
| 2 | ordinal > 8 | TOOL_LOOP_LIMIT, executed=false, limit_pending=true |
| 3 | 미등록 이름/namespace, 신뢰된 descriptor 없음 | INVALID_TOOL_CALL, 실행 없음 |
| 4 | 같은 배치의 첫 등록 write 뒤에 나온 write | ONE_APPROVAL_AT_A_TIME, 준비/실행 없음 |
| 5 | JSON/validator 실패 | INVALID_TOOL_CALL, 실행 없음 |

첫 등록 write 위치는 인자 검증 전에 정한다. 이름이 미등록인 요청은 write로 추정하지 않는다.
스키마/서비스 결과·requires_approval은 서버 제공 값을 사용하고 함수 이름 접두사로 권한을 추정하지 않는다.

분류 후 실행 순서:

1. 유효한 reads를 원래 응답의 상대 순서대로 모두 execute_read한다. 원래 앞에 있던 write도 이 단계에서는 준비하지 않는다.
2. AMBIGUOUS_ENTITY이면 실행 단계상 남은 유효 reads와 아직 준비하지 않은 첫 write를 동일 선택 장벽으로 닫는다.
   첫 write의 원래 위치가 해당 read 앞이었어도 같다. 이미 확정한 invalid/extra-write/overflow와 완료된 reads는 유지한다.
   read 예외/취소이면 실패 경계로 중단하고 prepare하지 않는다.
3. 읽기가 모두 완료되고 선택/실패 장벽이 없으면 첫 valid write만 ApprovalPort.prepare에 전달한다.
   REJECTED면 원 결과로 닫고, HELD면 카드와 함께 멈춘다. 이때 같은 배치의 유효 read는 모두 RESOLVED다.
   HELD 카드의 action_id는 연결 action_id와 같고 status는 PREPARED여야 한다. 불일치는 카드를 공개하지 않고
   원 correlation의 G 정리를 요청한 뒤 안전하게 중단한다. presentation의 action_id·상태 enum도 검사한다.
4. `[write_A, read_B]`의 실행은 read_B→prepare_A이고 결과 flush는 A→B다.
   `[read_A, write_B, read_C]`는 read_A→read_C→prepare_B이고 결과 flush는 A→B→C다.
   raw output·CallSlot 배열을 실행 순서로 정렬하거나 읽기 결과를 승인 후 다시 조회하지 않는다.

## 4. 보류·한도·선택 장벽

- HELD: G 카드·고정 대기 안내·이미 완료된 읽기 activity만 공개한다.
  같은 모델 응답의 중간 텍스트는 성공 문구일 수 있어 public 응답/이력에 넣지 않는다.
  raw output에는 텍스트도 원형 보존한다. 결과 슬롯이 덜 채워진 상태에서 모델을 호출하지 않는다.
- overflow+hold: 유효 prefix의 카드를 유지하고 한도 초과 안내를 병기한다. 아직 턴이 끝난 것으로
  표시하지 않는다. 결정 후 보류 슬롯을 채우고 추가 모델 호출 없이 한도 종료한다.
- 8개까지 사용했으나 overflow가 없으면 결과 설명을 위한 요청은 tool_choice=none으로 보낸다.
  그래도 새 호출이 오면 실행 없이 한도 결과로 닫고 고정 안내한다.
- AMBIGUOUS_ENTITY: 해당 원 결과는 보존한다. 읽기 단계에서 아직 실행하지 않은 유효 reads와
  준비하지 않은 첫 write는 원래 위치와 무관하게 같은 코드와
  executed=false/requires_user_selection=true로 닫고 질문용 요청을 tool_choice=none으로 한 번 보낸다.
  이 응답에 도구가 있어도 실행하지 않고 고정 후보 선택 안내로 끝낸다.
- invalid/extra-write/overflow처럼 이미 확정한 거부 결과는 선택 장벽으로 덮어쓰지 않는다.
  overflow도 있으면 모델 질문 요청 대신 고정 한도·선택 필요 안내가 우선이다.

## 5. resume의 한 번 적용

1. owner·대화 확인 및 busy admission. 기존 receipt가 FINISHED면 결과 복사본을 반환한다.
2. G.resolve(owner, conversation_id, action_id)로 신뢰된 결과를 얻는다. G PREPARED면 계속 카드 대기다.
3. action_id/conversation_id/owner/call_id를 pending과 대조한다. 불일치는 실행/모델 호출 없이 거부한다.
4. terminal payload를 hold 슬롯에 한 번 넣고 receipt를 APPLIED로 만든다. G 카드 상태를 갱신한다.
5. 보류 슬롯 외의 결과는 이미 확정돼 있다. 같은 배치 읽기를 실행하지 않고 원 call 순서로 배치를 flush한다.
6. limit_pending이면 고정 안내로 끝낸다. 그렇지 않으면 최신 컨텍스트로 설명/후속 작업을 진행한다.
7. 결과(모델 설명 실패 포함)를 receipt FINISHED에 캐시한다. 업무 결과는 모델 오류로 취소/실패 처리하지 않는다.

G가 이미 확인한 action 메타데이터는 TurnResult에 그대로 포함할 수 있다. API의 action 필드와
설명 실패 notice를 분리해 성공한 업무를 재실행하거나 실패로 바꾸지 않는다.
중복 receipt는 해당 결정의 처리 회신이며 이후 다른 턴의 상태를 덮어쓰지 않는다.
P에 공개하기 전 카드 상태/awaiting 여부는 현재 대화·G presentation으로 다시 맞춘다.

## 6. 이력·실패·출력 경계

- Tool 결과는 `function_call_output`으로 원 call_id/name/namespace에 연결한다.
  output은 ToolResult.payload만의 JSON 문자열이며 내부 code 래퍼는 직렬화하지 않는다.
  한 슬롯에 하나만 만들고 모든 output_items를 먼저 보존한다.
- model.complete의 실패/취소에서는 부분 output을 기록하지 않는다. 이미 완료된 도구 결과·G 대기는 유지한다.
- 예기치 않은 도구 예외는 자동 재실행하지 않는다. 미완료 슬롯은 안전한 제어 payload로 닫되
  실행 여부가 불명확하면 UNKNOWN으로 남긴다. 해당 턴은 stopped로 종료한다.
- 일반 실패한 사용자 입력과 고정 오류 notice는 display 이력에 남긴다. 모델 실패 자체를 assistant 성공 항목으로 만들지 않는다.
- CancelledError는 cleanup 후 재전파한다. valid lease에 남은 슬롯을 정리하고 busy를 해제한다.
  이미 APPLIED인 승인 receipt는 stopped 결과로 FINISHED 처리해 다음 resume의 재적용을 막는다.
  이미 무효화된 레코드를 다시 저장하지 않는다.
- known LLMError의 안전한 code/retryable만 내부 failure에 전달한다. 원 예외·SDK body·토큰·raw reasoning은 공개/로그 금지다.
- P는 TurnResult를 기존 messages/awaiting_approval/action에 매핑한다. 이번 기능은 HTTP status나
  public message type을 새로 정의하지 않으며 A-03의 공통 재시도/로그도 구현하지 않는다.

## 7. 필수 계약 검증

SC-001: read→read→설명, mixed batch, 후보 질문.
SC-002: 0/1/8/9, 9개 배치, 8번째 hold, overflow+hold.
SC-004: `[write, read]`·`[read, write, read]`의 reads 우선 실행/원순서 결과 flush,
hold→resume의 같은 배치 read 재실행 0회, extra writes, 사전 거절, 중복 결정, 설명 실패 후 중복.
SC-005: reasoning 없음/복수·확장/null·ID/namespace·결과 순서의 실제 A-04 MockTransport wire 동일성.
SC-006: invalid·빈/중복 ID·도구 예외·quota/403·모델 중단·busy 및 결과 미확인 보존.

## 8. 초기화 결과와 외부 정리 실패

clear_conversation/clear_session은 ClearResult, reset_runtime은 ResetResult를 반환한다.
메모리 무효화·제거를 먼저 마친 뒤 모든 중복 제거된 pending/STARTED correlation의 G 정리를 시도한다.
반환 DTO의 memory_cleared는 true이고 invalidated_count는 이번에 제거한 대화 수다.
cleanup_status는 모든 정리를 확인했거나 대상이 없을 때 complete, 미확인/실패 참조가 있으면 incomplete다.
cleanup_failures에는 각 실패의 correlation과 안전한 기존 code 또는 None만 둔다.
G 미연결·예외·fencing 미확인도 실패 참조로 반환하며 삭제한 메모리는 복구하지 않는다.
scope는 clear_conversation=conversation, clear_session=session, reset_runtime=runtime이다.
경계 검증 실패는 BoundaryError로 거부하며, 빈 session/runtime 범위는 count=0·complete·빈 failures다.
P/G는 incomplete 결과의 참조로 재조정하고, 엔진은 자동 재시도·새 업무 코드·HTTP 상태를 추가하지 않는다.
이 내부 반환값을 학생용 응답으로 그대로 내보내지 않는다. ClearResult/ResetResult는 DB 시드·로그 리셋이나
업무 취소 성공의 증거가 아니며, CancelledError는 정상 반환 DTO로 바꾸지 않고 재전파한다.
