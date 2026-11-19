---
description: "A-01 에이전트 툴 루프·대화 기록의 사용자 시나리오별 구현 작업"
---

# Tasks: A-01 에이전트 툴 루프와 대화 기록

**Input**: `specs/002-agent-tool-loop/` 설계 산출물
**Prerequisites**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[엔진 계약](contracts/agent-engine.md), [의존 포트 계약](contracts/dependency-ports.md),
[수명 계약](contracts/conversation-lifecycle.md), [quickstart.md](quickstart.md), [헌장](../../.specify/memory/constitution.md)
**Created**: 2026-11-19

**Tests**: 명세 FR-021·SC-007·각 Independent Test와 헌장 VI가 독립 검증을 요구하므로 테스트 작업을 포함한다.
테스트 작성·미구현 실패 확인 → 구현 → 해당 테스트 통과 순서로 진행한다. 실제 네트워크/토큰/학교 DB를 쓰지 않는다.
**Organization**: Setup → Foundation → US1(P1) → US2(P1) → US3(P1) → US4(P2) → Polish.
이 문서는 작업 목록이며 구현·설치·테스트·실호출을 지금 실행하지 않는다.

## Format: `[ID] [P?] [Story] Description`

- 각 작업은 미완료 체크박스·연속 ID·해당 시나리오 label·정확한 파일 경로를 가진다.
- [P]는 같은 선행 조건 이후 서로 다른 파일에서 진행 가능한 작업이다. 같은 파일 수정은 순서대로 한다.
- 선행 ID는 실행 의존성이다. 구현 중 검증이 끝난 작업만 완료 체크한다.

## Path Conventions

- source: `backend/agent/conversation.py`, `ports.py`, `conversations.py`, `orchestrator.py`.
- tests: `tests/agent_fakes.py`, `tests/conftest.py`, `tests/unit/`, `tests/contract/`, `tests/integration/`.
- 모든 경로는 프로젝트 루트 기준이다. 기존 A-04는 소비하며 새 SDK/REST/DB/업무 도구/프론트는 만들지 않는다.
- G fencing은 외부 포트 계약과 가짜 공급자에서 검증한다. 실제 초안 구현과 재시작 DB 정리는 G/P의 후속 합류 범위다.

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: 완료된 A-04 기준을 고정하고 가상 데이터 준비만 한다.

- [ ] T001 `requirements-dev.txt`, `.gitignore`, `tests/conftest.py`와 기존 A-04 기본 medium·10/120/180초·단일 SDK 경계를 확인한다. 기존 환경으로 `python -m pytest tests/unit tests/contract -q`와 `pip check`를 실행해 기준 결과를 `specs/002-agent-tool-loop/quickstart.md`에 기록한다. 새 의존성·Git 초기화/커밋·원격 확인·실제 자격증명 읽기·실호출은 하지 않는다.
- [ ] T002 [P] `tests/agent_fakes.py`에 기존 설계 도구 이름과 가상 학생/조회/후보/카드/결정 payload의 복사 가능한 기본 fixture를 준비한다. 실제 S/G나 모델을 호출하지 않고, 신규 업무 도구·학사 판정 계산을 만들지 않는다. 이 단계는 JSON fixture만 작성해 아직 없는 A-01 클래스를 import하지 않는다.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: 공유 DTO·비동기 의존 계약·격리된 가상 공급자를 준비한다.

- [ ] T003 `tests/contract/test_agent_ports.py`에 공유 DTO의 owner/날짜/enum/JSON/None 경계, raw/private와 public 분리, ToolResult payload/code 및 비동기 포트·쓰기 executor 부재 계약 검증을 먼저 작성하고 미구현 import 또는 계약 실패를 확인한다. 실제 모델·DB·토큰을 쓰지 않는다. 선행: T001·T002.
- [ ] T004 `backend/agent/conversation.py`에 불변 SessionOwner와 RuntimeContext를 구현한다. data-model.md 필드 제약을 그대로 적용한다: `SessionOwner.session_key`=「str」 / 「서버 내부 세션 식별자, 인증 쿠키/토큰 자체 아님」; `SessionOwner.student_id`=「int」 / 「인증에서 확정한 양수, bool 거부」; `RuntimeContext.base_instructions`=「str」 / 「A-02 제공 비어 있지 않은 지침」; `demo_date`=「str」 / 「유효한 ISO 날짜, 서버 업무 컨텍스트」; `current_term_id / next_term_id`=「str」 / 「기준 문서의 학기 식별자, 모델 추정 금지」. owner를 모델 인자나 브라우저 결정으로 만들지 않고 raw 업무 컨텍스트를 실제 시계로 대체하지 않는다. 선행: T003.
- [ ] T005 `backend/agent/conversation.py`에 Conversation·OperationLease·PrepareCorrelation·CleanupPlan을 정의한다. 필드 제약: `conversation_id`=「str」 / 「c_ 접두사+새 UUID, caller가 정한 ID로 새 대화를 생성하지 않음」; `owner`=「SessionOwner」 / 「세션과 학생 모두 일치해야 접근 가능」; `generation`=「int」 / 「저장소가 발급한 세대, 되살리기/재사용 금지」; `raw_items`=「list[dict]」 / 「모델에 재생할 완료 이력; 학생용 반환/로그 금지」; `display_messages`=「list[PublicMessage]」 / 「사용자·최종 텍스트·도구 activity·G 카드·고정 notice」; `active_turn`=「TurnFrame 또는 None」 / 「보류·질문 생성·오류 경계 포함」; `busy_operation_id`=「str 또는 None」 / 「동시 submit/resume admission 하나만 허용」; `inflight_prepares`=「set[PrepareCorrelation]」 / 「prepare 호출 직전에 등록한 정리 참조, 실행 인자/본문은 없음」; `receipts`=「dict[DecisionKey, ResumeReceipt]」 / 「적용된 결정의 재개 결과 캐시」. 「OperationLease는 conversation_id/generation/operation_id/store_epoch/session_epoch를 가진다.」 및 「PrepareCorrelation은 owner/conversation_id/call_id와 필요 시 action_id만 담는다.」를 적용하고 정리 계획에 원문/실행 인자를 넣지 않는다. 선행: T004.
- [ ] T006 `backend/agent/conversation.py`에 TurnFrame·BatchFrame·CallSlot을 정의한다. 필드 제약: `turn_id`=「사용자 메시지 하나의 내부 UUID」; `phase`=「RUNNING / WAITING_APPROVAL / QUESTION_ONLY / CLOSED」; `reserved_calls`=「0~8, 성공/실패와 무관한 예약 개수」; `observed_calls`=「들어온 호출 총수; 9+가 있어도 실행 권한은 늘지 않음」; `limit_pending`=「overflow 관측 여부, 승인 재개까지 유지」; `batch`=「현재 BatchFrame 또는 None」; `catalog_snapshot`=「턴 시작 시 받은 schemas/descriptor 스냅샷, 승인 재개까지 유지」; `pending`=「PendingApproval 또는 None」; `checkpoint`=「마지막 대응 완료 raw_items 경계」; `output_index / call_id`=「원래 output 위치와 호출 ID, item.id와 구분」; `namespace / name / arguments_raw`=「원형 메타데이터; 파싱 인자는 별도로 보관」; `ordinal`=「턴 누적 개별 요청 순서」; `descriptor`=「A-02 제공 이름·requires_approval·validator 참조, 없으면 invalid」; `phase`=「READY / HELD / RESOLVED」; `execution_state`=「NOT_STARTED / STARTED / UNKNOWN / FINISHED」; `result`=「ToolResult 또는 None; 서비스 payload는 원형 유지」. 「BatchFrame은 완료 output 전체의 복사본, 원순서 CallSlot 목록, 결과 flush 여부를 가진다.」를 적용한다. 첫 등록 write 위치는 인자 검사 전에 확정하고 ordinal 9+ 거부는 extra-write/invalid보다 우선하도록 표현한다. 선행: T005.
- [ ] T007 `backend/agent/conversation.py`에 PendingApproval·TrustedDecision·ResumeReceipt·ToolResult·ControlResult·TurnResult·ConversationView·BoundaryError 및 계약의 CatalogSnapshot/ToolDescriptor/ValidatedCall/ValidationFailure·Held/Rejected DTO를 정의한다. 필드 제약: `PendingApproval`=「action_id, conversation_id, turn_id, call_id, owner, G가 준 card, reserved_calls」; `TrustedDecision`=「위 연결 ID·owner, G status, tool_result: ToolResult, 검증된 action 표시 메타데이터」; `ResumeReceipt`=「DecisionKey, APPLIED/FINISHED, 복사 가능한 TurnResult; 원래 결정 재적용 금지」; `CONFIRMED`=「SUCCESS + Verify 데이터」 / 「결과 소비·재개, 업무 재실행 없음」; `CANCELLED`=「USER_DECLINED」 / 「결과 소비·재개」; `EXPIRED`=「EXPIRED」 / 「결과 소비·재개; HTTP DRAFT_EXPIRED로 치환하지 않음」; `SUPERSEDED`=「USER_SUPERSEDED」 / 「이전 턴 미실행 tail도 닫고 새 메시지 처리」; `FAILED`=「FAILED + error_code」 / 「실패 결과 소비·재개, 성공으로 추정하지 않음」. 「ToolResult는 payload(JSON 객체)와 code(기존 업무 코드 또는 None)를 가진 내부 DTO다.」 「TurnResult.kind는 completed / needs_input / awaiting_approval / stopped / busy다.」 「내부 failure에는 origin(model/dependency/protocol), 알려진 안전한 code, retryable 메타데이터만 둔다.」 「BoundaryError는 UNAUTHENTICATED/NOT_FOUND/INVALID_PARAMETER를 안전하게 전달하며 raw 이력을 갖지 않는다.」 「PublicMessage는 type=user/text/tool_activity/approval_card/notice를 내부 표시 분류로 사용한다.」를 적용한다. DecisionKey=(conversation_id, generation, action_id, call_id), raw output/인자/암호화/토큰의 public 노출 금지와 깊은 복사를 반영한다. 선행: T006.
- [ ] T008 `backend/agent/ports.py`에 ModelPort.complete, ContextProvider.current, ToolAccess.snapshot/validate/execute_read, ApprovalPort.prepare/resolve/supersede/presentation의 async Protocol을 작성한다. DTO는 conversation.py에서 가져와 순환 import를 피한다. 카탈로그는 flat schemas와 campus/name/requires_approval(bool)/validator·선택 activity_label을 함께 제공하고 쓰기 executor나 confirm/decline 메서드를 A-01에 노출하지 않는다. ToolResult.code는 공급자가 확정하고 payload만 모델에 전달한다. 선행: T007.
- [ ] T009 `tests/agent_fakes.py`에 호출/이력 복사 기록과 asyncio.Event 제어가 가능한 FakeModel·가상 ToolAccess·ContextProvider·ApprovalPort를 구현한다. G의 PREPARED 1개·terminal 결정·correlation fencing/늦은 prepare·카드 갱신·정리 실패를 가상 상태로 제공한다. 정답을 모델이 생성했다고 가장하지 않고 정해진 응답을 반환하며 actual write/DB/네트워크를 사용하지 않는다. 선행: T008·T002.
- [ ] T010 `tests/conftest.py`에 가상 공급자/새 저장소 생성용 fixture를 연결하고 `tests/integration/`를 준비한다. 기존 네트워크 차단과 A-04 fixture는 유지한다. 이벤트 루프·저장소·가상 G 상태는 테스트별로 생성하며 실제 .env/토큰/학교 데이터를 읽는 기본 fixture를 추가하지 않는다. 선행: T009.
- [ ] T011 `tests/contract/test_agent_ports.py`의 공유 계약 검증과 기존 A-04 테스트를 실행하고 결과를 `specs/002-agent-tool-loop/quickstart.md`에 기록한다. 공통 DTO 경계·기존 회귀가 통과해야 다음 단계를 시작하며 실제 S/G 연결 성공으로 표시하지 않는다. 선행: T010.

**Checkpoint**: Setup 및 이 단계 전체 완료 후 사용자 시나리오 작업을 시작한다. 이 단계의 DTO는 후속 상태 전이를 표현할 수 있지만 업무/루프 구현을 대신하지 않는다.

---

## Phase 3: User Story 1 - 필요한 조회를 이어서 수행하고 결과 받기 (Priority: P1)

**Purpose**: 읽기 요청을 순서대로 반복하고 결과·질문·원형 이력을 반환하는 MVP를 만든다.

**Goal**: 단일/연속/복수 읽기와 후보 질문을 처리하고, 없는 reasoning을 만들지 않으며 완료 출력 전체를 보존한다.

**Independent Test**: 가짜 모델·읽기 도구로 단일 조회, read→read→설명, mixed output, 모호한 후보, 도구 없는 응답을 검증한다. 실제 A-02/G/S·LLM은 필요 없다.

### Tests

- [ ] T012 [P] [US1] `tests/unit/test_agent_loop.py`에 단일/연속/복수 읽기·mixed text+calls·도구 없는 응답·reasoning 없음·빈 최종 안내·최신 컨텍스트 전달과 최소 9번째 요청 차단 검증을 먼저 작성한다. 호출/결과 순서와 중간 텍스트 조기 종료 방지를 검사하고 미구현 실패를 확인한다. 선행: T011.
- [ ] T013 [P] [US1] `tests/contract/test_agent_history.py`에 복수 reasoning·암호화 sentinel·확장 필드·명시 null·call_id/name/namespace·배열 순서 보존과 public 비노출 검증을 먼저 작성한다. 실제 A-04 MockTransport가 받은 후속 input과 기대 이력을 비교하고 출력 내용은 기록하지 않는다. 선행: T011.
- [ ] T014 [P] [US1] `tests/contract/test_agent_ports.py`에 카탈로그 턴당 1회 snapshot·async 공급자·인자 검증 전후 실행 격리·ToolResult 원 payload/source 보존·동일 owner 전달 및 write의 execute_read 진입 금지를 추가한다. 빈/중복/기존 충돌 call_id 배치는 실행 0회임을 검증하고 미구현 실패를 확인한다. 선행: T011.
### Implementation

- [ ] T015 [US1] `backend/agent/conversations.py`에 메모리 생성/소유 조회/admission/lease 검사·해제·기본 invalidate 원시 동작을 구현한다. 명시 ID의 get_or_create 금지, 미존재/타 세션 모두 NOT_FOUND, owner 누락 UNAUTHENTICATED를 적용한다. 짧은 메타데이터 Lock으로 소유권+busy를 함께 확인하고 외부 await 중 잠그지 않는다. raw/public을 분리하고 복사본만 넘긴다. 선행: T012·T013·T014.
- [ ] T016 [US1] `backend/agent/orchestrator.py`에 AgentEngine 의존 주입·submit의 새/기존 대화 경로·TurnFrame 시작을 구현한다. 매 모델 요청 직전 ContextProvider.current의 지침/demo_date/학기를 반영하고 카탈로그는 턴 snapshot을 유지한다. A-04 LLMRequest 기본 medium·정규 timeout을 쓰며 완료된 LLMResult만 소비한다. 승인 연결 전 쓰기는 실행/가짜 승인 없이 안전하게 중단한다. 선행: T015.
- [ ] T017 [US1] `backend/agent/orchestrator.py`에 배치 전체의 call_id 문자열/중복/기존 충돌 사전 검사와 이름/namespace/descriptor·arguments 검증을 구현한다. 「call_id는 비어 있지 않은 문자열이며 같은 대화에서 이미 사용한 ID와 충돌하지 않아야 한다.」를 적용한다. 원 arguments는 보존하고 파싱용 객체만 validate에 넘긴다. 「잘못된 JSON, 중복 키, 비유한 수, 객체 이외 루트는 INVALID_TOOL_CALL이다.」를 적용하고, 식별자 모호성은 배치 실행 0회로 종료한다. 서비스 NOT_FOUND/NOT_ELIGIBLE을 인자 오류로 바꾸지 않는다. 선행: T016.
- [ ] T018 [US1] `backend/agent/orchestrator.py`에 완료 output 원형 저장·원순서 CallSlot·순차 execute_read·결과 1회 flush/checkpoint와 반복을 구현한다. ordinal 1~8만 예약하며 invalid도 소모하고 9+는 TOOL_LOOP_LIMIT으로 닫는다. 모든 슬롯이 닫히기 전 모델 재호출 금지, ToolResult.payload만 function_call_output으로 직렬화, 호출 식별 대응 유지, 정상 모델 요청 최대 9회를 적용한다. 선행: T017.
- [ ] T019 [US1] `backend/agent/orchestrator.py`에 AMBIGUOUS_ENTITY 장벽을 구현한다. 원 결과를 보존하고 뒤의 미실행 유효 슬롯은 동일 코드·executed=false·requires_user_selection=true로 닫는다. 이미 정해진 invalid/extra-write/overflow는 유지한다. 슬롯 완료 후 tool_choice=none 질문 요청 1회만 허용하고 추가 도구를 받아도 실행하지 않는다. overflow 동반 시 고정 한도/선택 안내를 우선한다. 선행: T018.
- [ ] T020 [US1] `backend/agent/orchestrator.py`에 completed/needs_input/stopped/busy의 public 메시지 projection을 구현한다. 최종 설명과 제공 activity_label만 사용하고 raw items·arguments·암호화/인증 비밀·원 예외를 노출하지 않는다. 원형 이력은 요약·절단하지 않고 DTO/포트가 원본 목록을 변경해도 저장 이력이 바뀌지 않게 한다. 선행: T019.
- [ ] T021 [US1] `tests/unit/test_agent_loop.py`, `tests/contract/test_agent_history.py`, `tests/contract/test_agent_ports.py`를 실행하고 SC-001/005의 관측 결과와 남은 범위를 `specs/002-agent-tool-loop/quickstart.md`에 기록한다. 단일·연속·복수 조회·후보 질문 4종, 원형/결과 대응 누락 0건, public 원문 노출 0건을 확인한다. 선행: T020.

**Checkpoint**: 읽기 MVP. 승인 연결 미완성 시 쓰기는 미실행으로 종료하며, 실제 신청·발급 기능 완료로 선언하지 않는다.

---

## Phase 4: User Story 2 - 승인 대기에서 멈추고 결과로 이어가기 (Priority: P1)

**Purpose**: G의 보류·검증된 결정과 엔진 턴을 연결한다.

**Goal**: 쓰기 executor 없이 첫 쓰기만 준비하고 보류/결정/대체/중복을 같은 예산과 호출 대응으로 처리한다.

**Independent Test**: 가상 G로 hold, confirmed/declined/expired/failed, extra writes, supersede, duplicate를 검증하며 실제 초안 DB·업무 실행은 전제로 하지 않는다.

### Tests

- [ ] T022 [P] [US2] `tests/unit/test_agent_approval.py`에 read→hold→tail read·첫 write 인자/사전 검사 거절 후 추가 write 차단·쓰기 여러 개·PREPARED/terminal 5종·중복·G 없음·대체 실패를 먼저 검증한다. 보류 중 모델/쓰기 실행 0회, 카드 최대 1개, hold와 함께 온 성급한 성공 텍스트 비노출을 확인한다. 선행: T021.
- [ ] T023 [P] [US2] `tests/integration/test_agent_scenarios.py`에 기존 좌석/학사 도구 이름의 가상 read→hold→결정→동일 대화 설명과 read→hold→tail read를 작성한다. 8번째 hold 및 overflow+hold에서도 예산·카드·검증된 action 결과가 보존되는지, 새 컨텍스트·원형 이력으로 재개하는지 먼저 검사한다. 선행: T021.
- [ ] T024 [P] [US2] `tests/contract/test_agent_ports.py`에 prepare/resolve/supersede/presentation의 owner/대화/action/call 결속과 신뢰 경계를 추가한다. G의 결과만 수용하고 위조/불일치 결과는 적용 0회, EXPIRED 도구 결과를 HTTP DRAFT_EXPIRED로 바꾸지 않음, 첫 write만 prepare 가능함을 검증한다. 선행: T021.
### Implementation

- [ ] T025 [US2] `backend/agent/orchestrator.py`에 첫 등록 write 식별·ApprovalPort.prepare 경로와 STARTED PrepareCorrelation 등록을 구현한다. prepare는 초안 준비만 요청한다. 추가 writes는 ONE_APPROVAL_AT_A_TIME, hold 뒤 valid reads는 READY 유지, 카드/고정 안내만 공개하고 루프를 멈춘다. prepare 뒤 lease가 무효면 카드를 게시하지 않고 correlation으로 G 정리를 요청한다. 선행: T022·T023·T024.
- [ ] T026 [US2] `backend/agent/orchestrator.py`에 Rejected(ToolResult)·G 미연결·prepare 오류의 안전한 미실행/미확인 종료를 연결한다. 첫 write 인자 오류나 사전 거절로 후속 write를 카드로 승격하지 않는다. G의 원 업무 payload/code와 source를 유지하고 업무 성공을 생성하지 않는다. 선행: T025.
- [ ] T027 [US2] `backend/agent/orchestrator.py`에 resume(owner, conversation_id, action_id)를 구현하고 G.resolve를 조회한다. PREPARED는 대기 유지, terminal은 pending의 owner/conversation/action/call과 대조한다. 브라우저 status/result를 신뢰하지 않으며 CONFIRMED/CANCELLED/EXPIRED/SUPERSEDED/FAILED의 tool_result 및 검증된 action 메타데이터를 원형 소비한다. 선행: T026.
- [ ] T028 [US2] `backend/agent/orchestrator.py`와 `backend/agent/conversations.py`에 DecisionKey 중복 검사·terminal 1회 반영·APPLIED/FINISHED receipt 캐시를 구현한다. 중복은 캐시 복사본, 진행 중 중복은 busy로 반환한다. 모델 설명 실패도 완료된 처리 회신으로 캐시해 도구·모델 재실행을 막고, 이미 Verify된 업무를 실패/취소로 바꾸지 않는다. 선행: T027.
- [ ] T029 [US2] `backend/agent/orchestrator.py`에 승인 후 READY tail 순차 처리·슬롯 flush·같은 reserved_calls 유지·최신 컨텍스트 설명을 연결한다. overflow+hold는 유효 카드를 유지하며 결정 뒤 tail 정리 후 추가 모델 호출 없이 한도 안내한다. 8번째 hold 뒤 설명은 none으로 허용하되 9번째 실행은 금지한다. 선행: T028.
- [ ] T030 [US2] `backend/agent/orchestrator.py`에 보류 중 새 메시지의 G.supersede 완료→원 hold 결과→미실행 tail USER_SUPERSEDED→새 턴 시작 순서를 구현한다. "응 해줘"도 이 경로이며 승인으로 처리하지 않는다. 이미 terminal인 결정과 경합하면 실제 결과를 보존하고, 대체 실패면 pending을 유지하며 새 메시지를 추가/처리하지 않는다. 선행: T029.
- [ ] T031 [US2] `backend/agent/orchestrator.py`와 `backend/agent/conversations.py`에 G의 최신 카드 presentation과 결정별 응답 projection을 연결한다. 카드 템플릿/payload를 GPT 문구로 바꾸지 않고 duplicate receipt가 현재 턴·새 카드·awaiting 여부를 덮어쓰지 않게 한다. 카드 갱신 실패를 오래된 PREPARED의 정상 조회로 가장하지 않는다. 선행: T030.
- [ ] T032 [US2] `tests/unit/test_agent_approval.py`, `tests/contract/test_agent_ports.py`, `tests/integration/test_agent_scenarios.py`와 US1 검증을 실행하고 SC-004 결과를 `specs/002-agent-tool-loop/quickstart.md`에 기록한다. 승인 전 업무 변경/추가 모델 호출 0건, 카드 최대 1개, 결정 중복 반영/재실행 0건을 확인하고 실제 G/S 완성 여부와 구분한다. 선행: T031.

**Checkpoint**: 엔진 승인 경계 완료. 실제 G/S의 버튼·Commit·Verify는 후속 합류 인수로 남긴다.

---

## Phase 5: User Story 3 - 같은 대화는 기억하고 새 대화는 분리하기 (Priority: P1)

**Purpose**: 메모리 수명·세션 소유권·무효화 우선과 지연 결과 처리를 완성한다.

**Goal**: 대화 초기화는 즉시 무효화하며 늦은 결과/prepare/receipt가 이력을 복구하지 못하게 한다.

**Independent Test**: 가상 학생 둘과 동일 학생의 세션 둘을 사용하고 Event로 모델/read/prepare를 멈춘 채 초기화한다. 실제 DB·인증 서버 없이 유출/부활 0회를 검증한다.

### Tests

- [ ] T033 [P] [US3] `tests/unit/test_agent_conversations.py`에 동일/다른 학생의 교차 세션 조회·추가·재개 NOT_FOUND와 호출 0회, 대화 유지·새 대화·로그아웃·재시작·리셋 범위를 먼저 검증한다. caller 지정 ID의 자동 생성 금지, 전체 이력 무요약/무절단, 업무 결과 삭제 호출 0회와 busy admission 1개를 포함한다. 선행: T032.
- [ ] T034 [P] [US3] `tests/contract/test_agent_history.py`에 view/모델 입력 mutation 후 store 불변, public 카드 최신 상태, 각 모델 호출과 승인 재개 직전 변경한 demo_date/현재·다음 학기 반영을 추가한다. 서로 다른 대화/세션 이력 섞임과 암호화 데이터 노출이 0건인지 검사한다. 선행: T032.
- [ ] T035 [P] [US3] `tests/integration/test_agent_scenarios.py`에 Event로 멈춘 모델/read/prepare와 clear/logout/reset의 경합을 추가한다. pending뿐 아니라 action_id 없는 STARTED correlation도 G 정리로 전달하고 정리 완료 뒤 늦은 PREPARED/카드/이력 생성 0회를 검증한다. G 정리 실패·기존 terminal 업무 보존도 포함한다. 선행: T032.
### Implementation

- [ ] T036 [US3] `backend/agent/conversations.py`에 대상 대화/세션/전체 초기화와 generation·session_epoch·store_epoch 무효화를 구현한다. pending/STARTED prepare를 CleanupPlan으로 복사한 후 레코드·receipt를 제거하고 작업 종료를 기다려 삭제하지 않는다. 메모리 삭제를 위해 실제 신청·발급/DB/로그를 지우지 않는다. 선행: T033·T034·T035.
- [ ] T037 [US3] `backend/agent/orchestrator.py`에 clear_conversation/clear_session/reset_runtime을 연결한다. 검증된 owner/관리자 경계를 따르고 메모리 무효화 후 G 정리를 수행한다. G의 종료 동기화/fencing 완료를 요구하며 빈 초안 조회만으로 정리 성공으로 보지 않는다. 실패는 상위에 안전하게 반환하되 대화 복원/DB 직접 보정은 금지한다. 선행: T036.
- [ ] T038 [US3] `backend/agent/orchestrator.py`와 `backend/agent/conversations.py`에 모든 외부 await 복귀·도구 실행 직전·이력 변경/응답 게시 전 lease 재검사를 적용한다. 늦은 모델/read 결과는 버리고 후속 실행을 막는다. 늦은 Held는 correlation으로 G.supersede 정리하며 외부 실행의 취소/롤백을 완료했다고 추정하지 않는다. 선행: T037.
- [ ] T039 [US3] `backend/agent/orchestrator.py`에 view의 public-only 깊은 복사와 G.presentation 갱신을 완성한다. busy 처리 중에도 완료된 표시 이력만 보여주고 raw_items를 반환하지 않는다. 삭제된/타 세션 대화는 동일 NOT_FOUND이며 조회 중 지연 G 결과가 도착해도 세대 재검사로 게시를 차단한다. 선행: T038.
- [ ] T040 [US3] `backend/agent/conversations.py`와 `backend/agent/orchestrator.py`에 현재 operation_id/세대/epoch가 같은 lease만 finally에서 해제하도록 보강한다. 오래된 작업이 새 작업의 busy를 해제하거나 reset 후 레코드/receipt를 복구하지 못하게 한다. 취소만으로 무효화를 대신하지 않고 CancelledError는 정리 후 재전파한다. 선행: T039.
- [ ] T041 [US3] `tests/unit/test_agent_conversations.py`, `tests/contract/test_agent_history.py`, `tests/integration/test_agent_scenarios.py` 및 US1~2 회귀를 실행하고 SC-003/005의 결과를 `specs/002-agent-tool-loop/quickstart.md`에 기록한다. 컨텍스트 변경 포함 8가지 수명/격리 사례·지연 결과·fencing에서 이력 부활/유출 0건을 확인한다. 선행: T040.

**Checkpoint**: 대화/승인 상태 연결의 로컬 경합 검증 완료. 실제 G fencing·재시작 초안 만료와 P 인증 연결은 후속 통합에서 다시 확인한다.

---

## Phase 6: User Story 4 - 반복 한도와 오류에서 안전하게 멈추기 (Priority: P2)

**Purpose**: 기본 한도·안전 경계의 전체 음성/취소/경합 행렬을 완성한다.

**Goal**: 한도/모델/도구 실패·취소를 성공과 구분하고 완료 이력·실제 업무 결과·유효 대기를 보호한다.

**Independent Test**: 가짜 응답으로 한도·invalid·quota/403·중단·예외·취소를 주입해 실행 횟수, raw 이력, pending/receipt의 최종 상태를 검증한다.

### Tests

- [ ] T042 [P] [US4] `tests/unit/test_agent_limits.py`에 0/1/8/9·9개 동시 배치·invalid/사전 거절/hold 소모·8번째 hold·overflow+hold·선택 장벽+overflow의 우선순위를 작성한다. 9+ 결과 슬롯 완결·초과 실행 0회·정상 모델 요청 최대 9회와 none 응답의 추가 도구 거부를 검사한다. 선행: T041.
- [ ] T043 [P] [US4] `tests/unit/test_agent_loop.py`에 A-04의 실패/불완전/중단/timeout·quota/403·retryable 5xx와 도구 예외를 주입한다. 모델 자동 재시도/계정·모델·유료 전환 0회, 부분 출력 실행/저장 0회, 원 예외·가짜 비밀 sentinel 비노출을 검증한다. 미확인 실행 UNKNOWN과 미시작 tail의 executed=false를 구분한다. 선행: T041.
- [ ] T044 [P] [US4] `tests/unit/test_agent_approval.py`에 APPLIED 이후 tail read/모델 설명 취소와 삭제 경합을 추가한다. 살아 있는 대화는 FINISHED/stopped receipt 후 CancelledError 재전파·동일 결정 재실행 0회, 삭제된 대화는 receipt 부활 0회여야 한다. prepare 예외/취소의 STARTED correlation G 정리도 검사한다. 선행: T041.
### Implementation

- [ ] T045 [US4] `backend/agent/orchestrator.py`에 안전한 모델/도구/의존/프로토콜 실패 경계를 완성한다. A-04의 안전한 failure 메타데이터만 전달하고 이전 완료 이력·결과·유효 pending을 유지한다. 실행 여부 불명확은 UNKNOWN과 고정 설명, 미시작 tail은 executed=false로 닫으며 새 전역 업무 코드를 만들지 않는다. 실패 사용자 입력/고정 notice는 남기고 가짜 assistant 성공은 만들지 않는다. 선행: T042·T043·T044.
- [ ] T046 [US4] `backend/agent/orchestrator.py`와 `backend/agent/conversations.py`에 모든 예외/취소의 lease 해제·슬롯 정리·receipt 확정을 완성한다. APPLIED 이후 valid 대화의 receipt는 FINISHED/stopped로 남긴 뒤 취소를 재전파하고, 무효화된 레코드를 다시 저장하지 않는다. 이미 Verify된 업무를 재실행/롤백했다고 표시하지 않는다. 선행: T045.
- [ ] T047 [US4] `backend/agent/orchestrator.py`에 프로토콜 실패·빈 최종 응답·busy·한도·선택 장벽의 고정 안내와 stopped/needs_input/awaiting_approval 우선순위를 점검·완성한다. overflow+hold는 카드 대기 유지, 결정 후는 추가 모델 없이 한도 종료다. 서비스의 업무 결과와 HTTP 상태를 혼동하지 않고 A-03의 공통 재시도/감사 로그를 추가하지 않는다. 선행: T046.
- [ ] T048 [US4] `tests/unit/test_agent_limits.py`, `tests/unit/test_agent_loop.py`, `tests/unit/test_agent_approval.py`와 US1~3 계약 검증을 실행하고 SC-002/006 결과를 `specs/002-agent-tool-loop/quickstart.md`에 기록한다. 명세의 실패/경합 사례에서 성공 오인·부분 실행·재시도 0건과 취소 후 receipt/busy 상태를 증명한다. 선행: T047.

**Checkpoint**: 모든 사용자 시나리오의 로컬 계약 검증 완료. 아직 전체 A-02/G/S/P 실연동 성공을 의미하지 않는다.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: 통합 가상 시나리오·전체 회귀·헌장/범위·실제 완료 증거를 정리한다.

- [ ] T049 [P] `tests/integration/test_agent_scenarios.py`에 실제 A-01 라이브러리+가짜 외부 포트를 합친 SC-001~007의 회귀 시나리오를 완성한다. 조회/후보 선택·좌석 승인/거절·같은 대화 후속 요청·다른 세션·초기화·8/9·설명 실패 후 중복을 한 경로로 검증하고 실제 학교 업무 E2E/DB Verify 성공으로 가장하지 않는다. 선행: T048.
- [ ] T050 [P] `specs/002-agent-tool-loop/quickstart.md`의 준비·테스트 명령·파일명·예상 결과를 구현과 대조한다. 실제로 없는 테스트를 SKIP/성공 처리하지 않게 하고 A-02/G/S/P 합류 인수와 가상 포트 인수를 구분한다. 계약/설계 변경이 필요하면 코드보다 문서를 먼저 수정한다. 선행: T048.
- [ ] T051 `tests/unit`, `tests/contract`, `tests/integration` 전체를 quickstart 명령으로 실행하고 pip check를 확인한다. 명령·실제 통과/실패 수·OS 전용 SKIP·기존 A-04 회귀 결과를 `specs/002-agent-tool-loop/quickstart.md`에 기록한다. A-04b 시작 표식 삭제/300초 재사용이나 추가 실호출은 하지 않는다. 선행: T049·T050.
- [ ] T052 `backend/agent/orchestrator.py`, `backend/agent/ports.py`, `.gitignore`를 검토해 단일 A-04 SDK 경계·write executor 없음·새 dependency/DB/endpoint 없음·비밀/public 이력 분리를 확인한다. git check-ignore로 .env/토큰/DB/로그 제외를 검사하고 결과를 `specs/002-agent-tool-loop/quickstart.md`에 남긴다. 실제 자격증명은 읽지 않으며 제외 규칙은 부족한 항목만 보완한다. 선행: T051.
- [ ] T053 `specs/002-agent-tool-loop/quickstart.md`에 FR-001~021·SC-001~007의 구현/검증/미완료 대응을 정리한다. 실제 A-02/G/S/P 통합과 모델 실호출 미수행은 구분하고 가짜 포트 성공을 전체 승인 업무 완료로 보고하지 않는다. 새 실호출을 A-01 완료 전제로 만들지 않는다. 선행: T052.
- [ ] T054 `specs/002-agent-tool-loop/tasks.md`의 실제 완료 항목만 체크하고 `specs/002-agent-tool-loop/spec.md`, `plan.md`, `data-model.md`, `contracts/`와 결과를 최종 대조한다. 헌장·승인 전 실행 0·한도·원형/격리·후속 합류 범위에 위반/필수 미구현이 있으면 A-01 완료로 선언하지 않고 사유를 `specs/002-agent-tool-loop/quickstart.md`에 기록한다. 선행: T053.

**Checkpoint**: 이 단계까지 완료하고 증거가 있을 때만 A-01을 완료 표시한다. 계획/작업 목록 생성만으로 체크하지 않는다.

---

## Dependencies & Execution Order

### Phase Dependencies

```mermaid
flowchart LR
    S[Setup T001-T002] --> F[Foundation T003-T011]
    F --> U1[US1 T012-T021]
    U1 --> U2[US2 T022-T032]
    U2 --> U3[US3 T033-T041]
    U3 --> U4[US4 T042-T048]
    U4 --> P[Polish T049-T054]
```

### User Story Dependencies

| 시나리오 | 구현 선행 | 독립 검증 범위 |
|---|---|---|
| US1 | Setup/Foundation | 가상 모델/도구로 조회·질문·원형 이력 |
| US2 | US1의 배치/예산/저장소 | 가상 G의 보류·결정·대체·중복, 실제 G/S 불필요 |
| US3 | US1 메모리 + US2 pending/receipt | 세션별 초기화·Event 경합·지연 prepare/결정, 실제 인증/DB 불필요 |
| US4 | US1~3 정상 처리 경계 | 한도·예외·취소·partial 실패의 음성 행렬 |

독립 검증은 실제 외부 기능이나 다른 시나리오의 전체 업무 E2E 없이 재현할 수 있다는 뜻이다.
공유 orchestrator/conversation/store 파일을 동시에 구현해도 된다는 뜻은 아니다. 구현은 위 순서를 따른다.

### Within Each User Story

- 테스트는 해당 구현보다 먼저 작성하고 실패를 확인한다.
- 공유 DTO·포트 → 상태/저장소 → 실행/재개 → 해당 검증 → 다음 단계 순서다.
- 읽기 MVP에서도 기본 8회 차단·소유권·쓰기 미실행 경계는 빼지 않는다.
- 실제 기능 미연결은 안전한 중단으로 드러내고 가짜 실행으로 메우지 않는다.

### Parallel Opportunities

| 묶음 | 선행 | 병렬 작업 | 충돌 방지 |
|---|---|---|---|
| Setup | 기존 A-04 환경 | T001 + T002 | quickstart/기본 fixture 파일 분리 |
| US1 tests | T011 | T012, T013, T014 | loop/history/ports 테스트 파일 분리 |
| US2 tests | T021 | T022, T023, T024 | approval/integration/ports 분리 |
| US3 tests | T032 | T033, T034, T035 | conversations/history/integration 분리 |
| US4 tests | T041 | T042, T043, T044 | limits/loop/approval 분리 |
| Polish | T048 | T049, T050 | integration 검증과 문서 파일 분리 |

### Parallel Example: User Story 1

T011 후 loop·history·ports 테스트 T012~T014를 서로 다른 파일에서 작성한다.
세 작업의 미구현 실패를 확인한 뒤 T015부터 source를 순서대로 구현한다.

### Parallel Example: User Story 2

T021 후 approval·통합·G 포트 테스트 T022~T024를 작성한다.
공유 orchestrator를 수정하는 T025~T031는 병렬화하지 않는다.

### Parallel Example: User Story 3

T032 후 메모리·이력·초기화 통합 테스트 T033~T035를 작성한다.
가짜 공급자 변경이 추가로 필요하면 병렬 구간 전에 마쳐 같은 agent_fakes.py를 동시에 고치지 않는다.

### Parallel Example: User Story 4

T041 후 한도·실패·승인 취소 테스트 T042~T044를 작성한다.
그 후 T045~T047를 순서대로 구현하고 취소/예외 회귀를 통합한다.

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Setup/Foundation T001~T011를 완료한다.
2. US1 T012~T021를 완료해 읽기 반복·질문·이력 보존을 독립 검증한다.
3. 이 시점은 읽기 라이브러리 MVP다. 승인/생명주기/전체 오류 검증이 남아 있으므로 A-01 완료로 표시하지 않는다.

### Incremental Delivery

1. US1 → 결과를 이어 쓰는 읽기 MVP.
2. US2 → G의 승인 경계를 소비하는 중단·재개.
3. US3 → 대화 수명·세션 격리·초기화 경합.
4. US4 → 한도·예외·취소 음성 행렬.
5. Polish → 전체 회귀와 FR/SC 근거를 갖춘 A-01 라이브러리 인수.

### Parallel Team Strategy

병렬화는 위 6개 파일 분리 묶음에 한한다. 이 문서의 [P]는 추가 에이전트나 채팅을 실행하라는 지시가 아니다.
가짜 포트 인수 후 실제 A-02/G/S/P 연결은 각 담당 기능의 합류 작업에서 검증한다.

## Requirements Traceability

| 요구사항 | 주요 작업 | 인수 근거 |
|---|---|---|
| FR-001·014 | T004·T015·T033·T039 | SC-003: 세션 결속·동일 NOT_FOUND |
| FR-002~003·006 | T012·T018·T019·T021 | SC-001: 조회 4종·서비스 결과 보존 |
| FR-004~005 | T017·T018·T042·T048 | SC-002·006: invalid/8·9 경계 |
| FR-007~010 | T022·T025·T027·T028·T030 | SC-004: 보류·결정·대체·중복 |
| FR-011·020 | T013·T020·T034·T052 | SC-005: 원형·public 비노출 |
| FR-012~013 | T016·T034·T041 | SC-003·005: 최신 컨텍스트·무절단 |
| FR-015~016 | T035·T036·T037·T038 | SC-003·004: 수명·G 정리/fencing |
| FR-017~019 | T043·T044·T040·T045·T046 | SC-006: 실패·취소·재시도 없음 |
| FR-021 | T009·T010·T051 | SC-007: 가짜 공급자·네트워크 차단 |

## Notes

- 총 54개: Setup 2, Foundation 9, US1 10, US2 11, US3 9, US4 7, Polish 6.
- [P] 15개를 6개 묶음으로 구분했다. 선행/파일 공유 조건을 지켜야 한다.
- spec.md·plan.md·data-model.md·contracts가 구현과 다르면 문서를 우선한다. 변경이 필요하면 문서부터 정합화한다.
- 기존 요구사항 품질 체크리스트는 구현 완료 표시로 고치지 않는다.
- 기준 Git 브랜치는 001-llm-adapter이며 기능 참조는 002-agent-tool-loop다. Git 작업·의존성 업그레이드·실호출은 작업 목록 생성의 일부가 아니다.
- 데이터 모델의 필드/enum/None 제약은 공통 DTO 작업에 원문 인용했다. 후속 기능은 이를 다시 임의 정의하지 않는다.
- A-04b의 시작 표식과 3회 소진 기록을 유지하고 medium·10/120/180초 기본을 변경하지 않는다.
- 최종 합류에서 실제 승인/DB 실행을 검증하기 전에는 전체 학사 행정 에이전트 완료로 선언하지 않는다.
