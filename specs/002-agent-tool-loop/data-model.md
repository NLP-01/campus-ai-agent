# Data Model: A-01 메모리 대화와 처리 상태

이 문서는 Python 메모리 DTO와 불변식을 정의한다. DB 테이블·저장 컬럼·마이그레이션을 추가하지 않는다.
외부 포트와 공개 형식은 [contracts](contracts/agent-engine.md)를 따른다.

## 1. 공통 검증

- JSON 값은 깊은 복사로 경계를 넘긴다. 원형 보존은 항목/값/배열 순서 동일성이며 키 정렬이나 공백 동일성이 아니다.
- owner는 P의 검증된 세션에서만 만든다. message·tool arguments·브라우저 decision에서 가져오지 않는다.
- 모델의 arguments는 원 문자열로 이력에 남긴다. 실행 검증용으로만 JSON 객체로 파싱한다.
  잘못된 JSON, 중복 키, 비유한 수, 객체 이외 루트는 INVALID_TOOL_CALL이다.
- call_id는 비어 있지 않은 문자열이며 같은 대화에서 이미 사용한 ID와 충돌하지 않아야 한다.
  한 배치 내 중복/누락은 모든 실행 전 프로토콜 오류로 중단한다. 임의 ID를 만들어 대체하지 않는다.

## 2. SessionOwner / RuntimeContext

| DTO·필드 | 타입 | 규칙 |
|---|---|---|
| SessionOwner.session_key | str | 서버 내부 세션 식별자, 인증 쿠키/토큰 자체 아님 |
| SessionOwner.student_id | int | 인증에서 확정한 양수, bool 거부 |
| RuntimeContext.base_instructions | str | A-02 제공 비어 있지 않은 지침 |
| demo_date | str | 유효한 ISO 날짜, 서버 업무 컨텍스트 |
| current_term_id / next_term_id | str | 기준 문서의 학기 식별자, 모델 추정 금지 |

owner는 불변 DTO다. ContextProvider.current(owner)는 매 모델 요청 직전 새 컨텍스트를 반환한다.
A-01은 고정된 런타임 블록을 지침에 더해 A-04 instructions로 전달하며 원형 이력은 바꾸지 않는다.

## 3. Conversation / OperationLease

| 필드 | 타입 | 규칙 |
|---|---|---|
| conversation_id | str | c_ 접두사+새 UUID, caller가 정한 ID로 새 대화를 생성하지 않음 |
| owner | SessionOwner | 세션과 학생 모두 일치해야 접근 가능 |
| generation | int | 저장소가 발급한 세대, 되살리기/재사용 금지 |
| raw_items | list[dict] | 모델에 재생할 완료 이력; 학생용 반환/로그 금지 |
| display_messages | list[PublicMessage] | 사용자·최종 텍스트·도구 activity·G 카드·고정 notice |
| active_turn | TurnFrame 또는 None | 보류·질문 생성·오류 경계 포함 |
| busy_operation_id | str 또는 None | 동시 submit/resume admission 하나만 허용 |
| inflight_prepares | set[PrepareCorrelation] | prepare 호출 직전에 등록한 정리 참조, 실행 인자/본문은 없음 |
| receipts | dict[DecisionKey, ResumeReceipt] | 적용된 결정의 재개 결과 캐시 |

OperationLease는 conversation_id/generation/operation_id/store_epoch/session_epoch를 가진다.
소유권 확인과 busy 발급은 메타데이터 잠금 안에서 처리한다. 레코드 동일성·세대·epoch가
모두 맞는 동안에만 외부 결과를 적용하거나 다음 작업을 시작한다. store는 외부 호출 동안 잠그지 않는다.
반환된 view/items는 복사본이며 저장소 객체 자체를 공개하지 않는다.

PrepareCorrelation은 owner/conversation_id/call_id와 필요 시 action_id만 담는다.
삭제는 pending 및 STARTED prepare의 상관관계를 CleanupPlan으로 복사한 뒤 엔트리를 제거한다.
G 정리 완료는 같은 correlation의 in-flight prepare가 나중에 PREPARED를 만들지 못하는
종료 동기화 또는 fencing 보장을 뜻한다. 단순히 현재 초안 조회가 비었다는 응답은 완료가 아니다.

## 4. TurnFrame / BatchFrame

| 필드 | 규칙 |
|---|---|
| turn_id | 사용자 메시지 하나의 내부 UUID |
| phase | RUNNING / WAITING_APPROVAL / QUESTION_ONLY / CLOSED |
| reserved_calls | 0~8, 성공/실패와 무관한 예약 개수 |
| observed_calls | 들어온 호출 총수; 9+가 있어도 실행 권한은 늘지 않음 |
| limit_pending | overflow 관측 여부, 승인 재개까지 유지 |
| batch | 현재 BatchFrame 또는 None |
| catalog_snapshot | 턴 시작 시 받은 schemas/descriptor 스냅샷, 승인 재개까지 유지 |
| pending | PendingApproval 또는 None |
| checkpoint | 마지막 대응 완료 raw_items 경계 |

BatchFrame은 완료 output 전체의 복사본, 원순서 CallSlot 목록, 결과 flush 여부를 가진다.
raw output을 projection으로 다시 만들지 않는다. 슬롯이 모두 닫힐 때 대응 결과를 원순서로
덧붙이고 checkpoint를 전진시킨다. 보류 동안 결과가 덜 채워진 이력은 모델에 보내지 않는다.

## 5. CallSlot

| 필드 | 규칙 |
|---|---|
| output_index / call_id | 원래 output 위치와 호출 ID, item.id와 구분 |
| namespace / name / arguments_raw | 원형 메타데이터; 파싱 인자는 별도로 보관 |
| ordinal | 턴 누적 개별 요청 순서 |
| descriptor | A-02 제공 이름·requires_approval·validator 참조, 없으면 invalid |
| phase | READY / HELD / RESOLVED |
| execution_state | NOT_STARTED / STARTED / UNKNOWN / FINISHED |
| result | ToolResult 또는 None; 서비스 payload는 원형 유지 |

첫 등록된 write 위치는 인자 검사 전에 확정한다. 첫 write가 잘못된 인자/사전 거절이어도
후속 write는 카드 대상이 되지 않는다. ordinal 9+ 결과가 extra-write/invalid 처리보다 우선한다.
유효한 읽기는 원래 위치와 무관하게 상대 순서대로 먼저 완료하고 첫 write를 준비한다.
HELD 시 같은 배치에 READY read는 없으며, 이미 정해진 read/invalid/extra-write/overflow 결과는 유지한다.
ordinal은 실행 순서가 아니라 원래 호출 순서에 고정한다. 읽기 단계의 선택 장벽은 아직 준비하지 않은
첫 write가 원래 앞에 있어도 차단한다.

## 6. PendingApproval / TrustedDecision / ResumeReceipt

| DTO | 필드·규칙 |
|---|---|
| PendingApproval | action_id, conversation_id, turn_id, call_id, owner, G가 준 card, reserved_calls |
| TrustedDecision | 위 연결 ID·owner, G status, tool_result: ToolResult, 검증된 action 표시 메타데이터 |
| ResumeReceipt | DecisionKey, APPLIED/FINISHED, 복사 가능한 TurnResult; 원래 결정 재적용 금지 |

DecisionKey는 (conversation_id, generation, action_id, call_id)다. G의 terminal 결과를 해당 슬롯에
한 번 반영한 뒤 receipt를 APPLIED로 만든다. 후속 모델 설명 실패도 FINISHED 결과로 캐시한다.
중복은 캐시 결과를 돌려주며 도구·모델을 다시 실행하지 않는다. 진행 중 중복은 busy다.
G의 아직 PREPARED 결과는 receipt를 만들지 않고 대기 카드를 다시 반환한다.
APPLIED 뒤 모델 설명/후속 배치에서 예외·취소가 나도 살아 있는 대화의 receipt는 안전한 stopped 결과로
FINISHED 처리한다. 그 뒤 CancelledError는 재전파한다. 이미 삭제됐다면 receipt를 되살리지 않는다.

| G status | 원 도구 결과 예 | A-01 동작 |
|---|---|---|
| CONFIRMED | SUCCESS + Verify 데이터 | 결과 소비·재개, 업무 재실행 없음 |
| CANCELLED | USER_DECLINED | 결과 소비·재개 |
| EXPIRED | EXPIRED | 결과 소비·재개; HTTP DRAFT_EXPIRED로 치환하지 않음 |
| SUPERSEDED | USER_SUPERSEDED | 보류 호출을 닫고 완료된 읽기·거부 결과를 보존한 뒤 새 메시지 처리 |
| FAILED | FAILED + error_code | 실패 결과 소비·재개, 성공으로 추정하지 않음 |

## 7. ToolResult / ControlResult

ToolResult는 payload(JSON 객체)와 code(기존 업무 코드 또는 None)를 가진 내부 DTO다.
code는 S/G 연결 공급자가 확정하며, payload의 코드와 다르게 설정할 수 없다.
엔진은 code로 분기하고 모델에는 payload만 직렬화해 전달한다. 오류 문장에서 코드를 추측하지 않는다.
A-01은 학생 수치·정책 source·원 payload를 고치지 않는다.
미실행 제어 결과는 A-01이 만든다: INVALID_TOOL_CALL, ONE_APPROVAL_AT_A_TIME,
TOOL_LOOP_LIMIT, USER_SUPERSEDED, 또는 선택 장벽의 AMBIGUOUS_ENTITY.
이 경우 executed=false를 명시할 수 있다. 예상 밖 예외/취소로 실행 여부를 알 수 없으면
execution_state=UNKNOWN 및 안전한 고정 설명을 사용하고 성공/미실행으로 단정하지 않는다.
그 제어 payload에는 새 전역 업무 오류 코드를 만들지 않는다. 원 예외 문자열은 넣지 않는다.
표준 제어 오류 payload는 error.code/error.message와 executed=false를 사용한다.
코드를 알 수 없는 예외는 error.message의 고정 설명과 execution_state=UNKNOWN을 사용하고
code를 만들지 않는다. 미시작 tail은 executed=false다. 원 서비스 payload를 이 형식으로 재작성하지 않는다.

## 8. TurnResult / ConversationView / BoundaryError

TurnResult.kind는 completed / needs_input / awaiting_approval / stopped / busy다.
conversation_id, messages, awaiting_approval, 필요 시 G의 검증된 action 메타데이터를 가진다.
내부 failure에는 origin(model/dependency/protocol), 알려진 안전한 code, retryable 메타데이터만 둔다.
A-01은 retryable=true여도 재시도하지 않는다. P는 내부 failure를 기존 API 계약으로 매핑한다.
BoundaryError는 UNAUTHENTICATED/NOT_FOUND/INVALID_PARAMETER를 안전하게 전달하며 raw 이력을 갖지 않는다.

PublicMessage는 type=user/text/tool_activity/approval_card/notice를 내부 표시 분류로 사용한다.
채팅 응답의 서버 메시지는 기존 API의 text/tool_activity/approval_card/notice에 맞춘다.
raw output, arguments, encrypted_content, 토큰은 어느 public DTO에도 포함하지 않는다.
카드 내용은 G의 원본 템플릿과 최신 상태를 사용한다. hold를 포함한 중간 모델 텍스트는 표시하지 않는다.
ConversationView는 conversation_id/messages/awaiting_approval과 선택적 failure를 가진다.
카드 갱신 의존성이 실패하면 failure(origin=dependency)를 명시하고 승인 카드를 제외한 완료 이력과
고정 notice를 반환한다. 이 응답의 awaiting_approval=false는 조회 실패와 함께 해석하며 정상 카드 상태로
간주하지 않는다. 저장소의 실제 pending·카드·업무 결과는 바꾸지 않고 원 예외는 노출하지 않는다.

### 8.1 ClearResult / ResetResult / CleanupFailure

초기화의 정상 반환은 아래 불변 DTO를 사용한다. G 정리 실패도 반환 결과에 포함하며 메모리를 복구하지 않는다.

| DTO·필드 | 타입 | 규칙 |
|---|---|---|
| ClearResult.scope | str | conversation / session |
| ResetResult.scope | str | runtime |
| memory_cleared (공통) | bool | 정상 반환에서는 항상 true; 대상 메모리는 G 정리 전에 무효화·제거 완료 |
| invalidated_count (공통) | int | 이번 호출의 무효화 시점에 제거한 대화 수, 0 이상, bool 거부 |
| cleanup_status (공통) | str | complete / incomplete; 실패 참조가 없을 때만 complete |
| cleanup_failures (공통) | tuple[CleanupFailure, ...] | 실패하거나 완료를 확인하지 못한 정리 참조만 보관; 성공 참조는 제외 |
| CleanupFailure.correlation | PrepareCorrelation | 실패한 pending/STARTED prepare의 정리 참조; 원문·실행 인자·토큰 없음 |
| CleanupFailure.code | str 또는 None | 알려진 안전한 기존 코드만 허용; 알 수 없는 코드·원 예외는 None |

ClearResult와 ResetResult는 scope 이외의 공통 필드를 동일하게 가진다. 참조는 깊은 복사한 불변 값이며
P/G 재조정용 내부 정보다. 이 DTO를 REST 응답으로 그대로 직렬화하거나 참조를 학생용 messages에 넣지 않는다.
정리 대상은 (owner, conversation_id, call_id)로 중복 제거하며 pending과 STARTED가 같은 작업이면 한 번만 정리한다.
G의 종료 동기화/fencing 또는 기존 terminal 상태를 확인한 참조만 성공이다. 한 참조 실패 후에도 나머지 정리를
시도하고 미확인 참조 전부를 cleanup_failures에 남긴다. G 미연결 상태에 정리 대상이 있으면 incomplete다.
대상이 없으면 G 호출 없이 complete/빈 tuple이다. clear_session/reset_runtime의 빈 범위는 count=0으로 반환하며,
세션/store epoch 무효화는 수행한다. 미존재/타 소유자 clear_conversation이나 인증/형식 오류는 기존 BoundaryError로
거부하며, 초기화 성공 DTO를 반환하거나 G를 호출하지 않는다. 정리 실패에 대한 자동 재시도는 하지 않는다.
작업 취소는 기존 CancelledError 전파 계약을 따르며 성공 DTO로 변환하거나 제거한 대화를 복구하지 않는다.

## 9. 상태 전이

| 이벤트 | 전이 |
|---|---|
| 새 메시지 admission 성공 | IDLE → RUNNING, 새 TurnFrame |
| 읽기 결과 | RUNNING → RUNNING, 배치 완료 후 다음 모델 요청 |
| 후보 모호성 | RUNNING → QUESTION_ONLY → CLOSED/needs_input |
| G hold | RUNNING → WAITING_APPROVAL, busy lease는 해제 |
| 신뢰된 terminal 결정 | WAITING_APPROVAL → RUNNING, 같은 예산·같은 턴 |
| 완료/한도/오류 | RUNNING → CLOSED → IDLE, 이력·receipt 유지 |
| 새 메시지로 대체 | WAITING_APPROVAL → 이전 턴 CLOSED → 새 RUNNING |
| 삭제/로그아웃/리셋 | 어느 상태든 무효화·제거, 지연 결과 폐기 |

IDLE/RUNNING 같은 엔진 상태는 DB 초안 상태가 아니다. 재시작 후 메모리는 비어 있고,
남은 PREPARED의 만료 처리는 G/P 시작 절차 책임이다.
