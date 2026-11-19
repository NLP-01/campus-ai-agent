# Research: A-01 에이전트 툴 루프와 대화 기록

기준일: 2026-11-19. 기준 문서와 완료된 A-04 코드를 우선했다.
연구는 대화 생명주기 및 루프/승인 경계로 나누어 읽기 전용으로 조사하고 통합했다.
실제 모델·인증 파일·업무 DB에 접근하지 않았으며 새 의존성은 도입하지 않는다.
헌장 사전 점검에서 위반은 없었다. 아래 결정으로 기술 미결정을 해소했다.

## R1. 기존 기반과 소유권

**Decision**: Python 3.14, 표준 dataclasses/typing/asyncio/copy/uuid/json과 기존 pytest를 쓴다.
LLM 연결은 A-04의 complete만 사용하고 기본 effort=medium, 10/120/180초 제한을 유지한다.
새 FastAPI 경로·DB·스키마 라이브러리·모델 SDK 호출은 만들지 않는다.
A-02는 등록/검증/지침, A-03은 공통 재시도/로그, G/S는 초안/실행/Verify, P/F는 HTTP/화면을 소유한다.
**Rationale**: A-01의 선행은 A-04다. 나머지 구현을 기다리거나 흡수하지 않고 계약·가짜 포트로 독립 검증한다.
**Alternatives considered**: LangChain, 별도 대화 DB, 직접 OpenAI 호출, 전체 16개 업무 도구의 조기 구현은 제외한다.

## R2. 세션 결속과 메모리 수명

**Decision**: 대화는 (session_key, student_id)에 결속한다. session_key는 서버 내부 식별자이며 인증 비밀 자체가 아니다.
대화 ID는 새로 생성하며 caller 지정 ID로 get_or_create하지 않는다. 미존재와 타 세션 접근은 모두 NOT_FOUND다.
새 대화는 지정 대화만, 로그아웃은 해당 세션의 모든 대화, 리셋/재시작은 전체를 초기화한다.
**Rationale**: 같은 학생의 다른 세션도 별도 소유자다. 모델 입력용 원형과 학생 표시 이력을 분리해야 한다.
**Alternatives considered**: student_id만 비교, TTL 퇴거, 대화 영구 저장, 요약·절단은 현행 요구에 맞지 않는다.

## R3. 동시 처리와 초기화 우선

**Decision**: 단일 프로세스·단일 asyncio 루프에서 짧은 메타데이터 Lock으로 소유권/현재 세대 확인과
busy lease 발급을 원자적으로 처리한다. 외부 await 동안 잠금을 잡지 않는다. busy이면 대기열에 넣지 않고
처리 중 결과를 반환한다. 삭제/로그아웃/리셋은 먼저 엔트리·세대를 무효화하고 외부 정리를 호출한다.
각 외부 await 뒤, 실행 직전, 이력 변경/결과 게시 전에 lease를 다시 검사한다.
취소는 finally에서 lease를 해제하고 CancelledError를 재전파한다. 취소만으로 무효화를 대신하지 않는다.
**Rationale**: asyncio Lock은 스레드 동기화용이 아니므로 여러 이벤트 루프/워커 공유는 범위 밖이다.
지연 응답을 기다린 뒤 삭제하면 기록 부활과 후속 도구 실행을 막기 어렵다.
**Alternatives considered**: 요청 전체를 잠그기, 취소만 사용, 무효화 후 과거 레코드 재등록을 제외한다.
**Sources**: [Python Lock](https://docs.python.org/3.14/library/asyncio-sync.html),
[Python cancellation](https://docs.python.org/3.14/library/asyncio-task.html).

## R4. 완료 배치와 결과 슬롯

**Decision**: 완료 output 전체와 call projection을 분리한다. 배치 실행 전 call_id의 비어 있음·중복·기존 이력 충돌을
검사한다. 정상 배치에 원래 순서의 결과 슬롯을 만들고 전부 닫힌 뒤 결과를 같은 순서로 이력에 붙인다.
실행은 유효 reads 전체를 상대 순서대로 먼저 마친 뒤 첫 write를 준비한다. 원래 write가 앞에 있어도 같으며
실행 순서에 맞춰 raw output·결과 슬롯·ordinal을 재정렬하지 않는다.
모호한 식별자 배치는 실행하지 않고 안전한 프로토콜 오류로 종료하며 이전 체크포인트를 유지한다.
일반 이름/namespace/인자 오류는 대응 가능한 INVALID_TOOL_CALL 결과로 닫는다.
서비스의 NOT_FOUND/NOT_ELIGIBLE 등은 업무 결과 그대로 보존한다.
**Rationale**: A-04의 output_text/tool_calls만으로 이력을 재구축하면 암호화·확장/null을 잃는다.
**Alternatives considered**: 결과 도착 순서 append, 중복 call_id 덮어쓰기, 의미 없는 ID 생성/교체를 제외한다.

## R5. 8개 요청의 예산과 우선순위

**Decision**: 배치의 각 호출에 턴 누적 ordinal을 부여한다. 1~8은 예약하며 invalid/사전 거절/hold도 포함한다.
9+ 슬롯은 실행 없이 TOOL_LOOP_LIMIT으로 닫는다. 예약 ordinal은 읽기 우선 실행과 resume에서도 유지한다.
8개 결과 뒤 설명용 모델 요청은 허용하되 tool_choice=none이다. overflow가 실제 발생하면 추가 모델 호출 없이 종료한다.
overflow와 유효 prefix의 hold가 함께 있으면 카드는 유지하고 limit_pending을 표시한다.
결정 후 보류 슬롯을 채우고 한도 안내로 종료하되 이미 Verify된 업무를 실패로 바꾸지 않는다.
**Rationale**: 성공 실행 횟수나 모델 요청 횟수로 세면 invalid 반복·승인 재개 때 한도를 우회한다.
**Alternatives considered**: 승인 재개에서 예산 초기화, 9개 배치 전체 실행, 한도 때문에 유효 카드를 삭제하는 방식을 제외한다.

## R6. 승인 경계와 한 번 적용

**Decision**: A-01에는 write executor를 주지 않는다. ApprovalPort의 prepare/resolve/supersede/presentation만 사용한다.
resume는 action_id 참조만 받고 실제 결정·검증 결과는 신뢰된 G 포트에서 다시 얻는다.
소유자·대화·보류 call을 대조하고 결정 receipt를 한 번 기록한 뒤 설명을 생성한다.
중복 결정에는 캐시한 재개 결과를 반환하며, 설명 실패도 같은 결정으로 다시 호출하지 않는다.
첫 쓰기 뒤 추가 쓰기는 사전 검사 거절 여부와 무관하게 ONE_APPROVAL_AT_A_TIME이다.
hold 시 같은 배치 reads는 이미 완료됐으며 승인 후 재실행하지 않는다.
hold 응답의 중간 모델 텍스트는 비공개 이력에만 남긴다.
**Rationale**: 학생 문장·클라이언트 status·GPT 성공 문장은 승인이나 Verify의 증거가 아니다.
**Alternatives considered**: engine에서 confirm 실행, 브라우저 result 신뢰, 결정 재수신 시 도구/모델 재실행을 제외한다.

## R7. 대체·삭제·외부 실패

**Decision**: 새 메시지는 G의 supersede 확정 결과를 먼저 받아 기존 hold를 닫는다.
완료된 읽기·거부 결과는 보존하고 USER_SUPERSEDED로 덮어쓰지 않는다.
대체 실패 시 새 메시지를 시작하지 않고 대기를 보존한다. 삭제는 privacy 무효화를 먼저 수행한다.
prepare가 무효화 뒤 늦게 hold를 만들면 G에 해당 호출의 supersede 정리를 요청하고 카드를 게시하지 않는다.
G 정리 실패는 상위에 안전하게 알리며 대화를 되살리거나 A-01이 임의 DB 보정하지 않는다.
정리 대상에는 아직 action_id가 없는 STARTED prepare correlation도 포함한다.
G 정리 완료는 in-flight prepare의 종료 동기화 또는 이후 생성을 막는 fencing을 포함한다.
현재 초안 조회가 빈 것만으로 정리 성공으로 보지 않는다.
초기화는 ClearResult(scope=conversation/session) 또는 ResetResult(scope=runtime)를 반환한다.
메모리 무효화 후 memory_cleared=true·제거한 대화 수를 보고하고, 모든 정리가 확인되거나 대상이 없으면
cleanup_status=complete다. 일부/전부 실패·G 미연결·완료 미확인은 incomplete와 CleanupFailure 참조로 구분한다.
참조는 중복 제거하며 한 실패 후에도 나머지 정리를 시도한다. 원문·실행 인자·토큰과 새 업무 코드는 넣지 않는다.
이미 시작된 외부 동작의 취소/롤백은 G/S 책임이며, A-01은 후속 실행·게시만 차단한다.
**Rationale**: 메모리 삭제와 외부 트랜잭션을 하나의 원자 작업으로 가장할 수 없다.
**Alternatives considered**: 삭제 후 원본 이력 복구, 늦은 prepare 카드 게시, 정리 실패를 성공으로 숨기는 방식을 제외한다.

## R8. 후보 선택과 실패의 안전한 종료

**Decision**: AMBIGUOUS_ENTITY는 실행 단계상 남은 유효 reads와 아직 준비하지 않은 첫 write를 원래 위치와
무관하게 동일 코드와 executed=false/requires_user_selection=true로 닫는다.
이미 결정된 invalid/extra-write/overflow 결과와 완료된 reads는 유지한다.
모든 슬롯 대응 후 tool_choice=none으로 질문만 한 번 생성한다. 그래도 도구를 요청하면 실행하지 않고
고정 선택 안내로 종료한다. overflow 동반 시 모델 질문 생성 대신 한도/선택 필요 고정 안내가 우선이다.
예상 밖 도구 예외·취소는 원문을 노출하지 않고 미완료 슬롯을 안전한 미확인/미실행 결과로 닫아 종료한다.
실행 여부가 불명확하면 false로 추정하지 않으며 업무 성공으로 보고하지 않는다.
**Rationale**: 같은 배치에 상세조회가 있어도 학생 선택 전에 실행하면 안 된다.
**Alternatives considered**: 모델이 알아서 선택할 것을 신뢰하거나 실패한 업무를 즉시 재실행하지 않는다.

## R9. 상태·오류·표시의 분리

**Decision**: 엔진 진행 상태, G의 초안 상태, tool payload, HTTP status를 별도로 둔다.
EXPIRED tool 결과를 DRAFT_EXPIRED HTTP 오류로 바꾸지 않는다. CONFIRMED의 SUCCESS/Verify 결과도 원형 소비한다.
LLMError는 A-04의 안전한 메타데이터만 전달하고 A-01은 재시도하지 않는다.
APPLIED receipt 이후 모델 설명/후속 배치의 취소·예외도 valid 대화에서는 stopped 결과로 FINISHED 처리해 재적용을 막는다.
삭제된 대화는 캐시 정리를 위해서도 복구하지 않는다.
학생 이력에는 raw items가 들어가지 않는다. 카드 갱신은 G의 presentation을 사용한다.
**Rationale**: 같은 단어를 다른 계층의 성공/실패로 치환하면 이미 확정된 업무까지 실패로 표시될 수 있다.
**Alternatives considered**: 한 status 필드로 전체 상태를 표현하거나 raw 모델 이력을 GET 응답으로 내보내는 방식을 제외한다.

## R10. 검증과 현재 준비 상태

**Decision**: pytest·asyncio.run·가상 모델/도구/G·asyncio.Event로 결정적인 테스트를 만든다.
기존 네트워크 차단 fixture를 유지하고 A-04 MockTransport로 실제 wire 원형 보존도 오프라인 확인한다.
A-01 계획/구현 인수에 새 실호출을 요구하지 않는다. A-04b 예산을 재사용하거나 gate를 삭제하지 않는다.
**Rationale**: 8/9 한도·경합·대기 재개는 실제 모델보다 통제된 응답으로 더 정확하게 재현된다.
**Alternatives considered**: sleep 기반 경합, 실제 플랜 한도 소진, 매 회 실제 모델 E2E를 제외한다.

## 기준 자료와 결론

[명세](spec.md), [헌장](../../.specify/memory/constitution.md),
[아키텍처 3.1·6.2~6.5](../../docs/SPEC.md), [API 5·6·8장](../../docs/API_SPEC.md),
[DB 3.3·6장](../../docs/DB_SPEC.md), [A-04 계약](../001-llm-adapter/contracts/llm-adapter.md)을 대조했다.
새 error code·REST 경로·테이블·학사 규칙은 추가하지 않는다. 내부 진행 enum과 포트/DTO는 A-01의
상태/연결 설계이며 외부 API 확장이 아니다. 연구 후 미결정 및 헌장 면제 요청은 없다.

## 구현 인수 (2026-11-19)

I1/U1 보완을 포함해 구현을 완료했다. ConversationView의 카드 갱신 실패를 안전한 dependency failure로
반환하고 HELD/presentation 카드의 action_id·상태를 검사하는 계약을 먼저 보완했다.
전체 오프라인 241 passed, 1 skipped (11.46s), pip check 통과. 실호출·실제 자격증명 조회·새 의존성은 없다.
SC별 증거와 후속 실제 G/S/P 합류 범위는 [quickstart.md](quickstart.md)를 따른다.
