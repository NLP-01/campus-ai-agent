# Contract: A-01 외부 의존성과 신뢰 경계

표준 typing.Protocol을 사용한다. 상위 설계의 내부 연결을 구체화하며 새로운 업무 도구나 endpoint가 아니다.
DTO는 [data-model.md](../data-model.md), 진행은 [agent-engine.md](agent-engine.md)를 따른다.
아래 포트 메서드는 모두 async다. 메모리 기반의 동기 등록/검증기도 공급자가 얇은 async 경계로 감싼다.
엔진이 임의의 반환값을 검사해 sync/async 호출을 추정하지 않는다.

## 1. ModelPort / ContextProvider

- ModelPort.complete(request: A-04 LLMRequest) → A-04 LLMResult. 실제 공급자는 기존 LLMClient다.
- ContextProvider.current(owner) → RuntimeContext. 각 모델 호출 직전에 조회한다.
- A-01은 base_instructions와 demo_date/current_term_id/next_term_id를 구별된 서버 런타임 블록으로 합친다.
  업무 날짜를 now()로 만들거나 tool payload·학생 문장으로 서버 값을 덮어쓰지 않는다.
- A-02의 도메인 지침/범위 정책을 복제하지 않는다. A-04의 medium·정규 timeout·에러 계약을 따른다.
- A-03이 나중에 ModelPort 바깥에 오류 정책을 연결할 수 있으나 A-01 자체는 자동 재시도하지 않는다.

## 2. ToolAccess (A-02/S 제공)

| 작업 | 결과 | 소유권 |
|---|---|---|
| snapshot(owner) | CatalogSnapshot | A-02 등록과 공개 function 스키마 |
| validate(descriptor, parsed_arguments, owner) | ValidatedCall 또는 ValidationFailure | A-02 스키마/권한 검증 |
| execute_read(validated_call, owner) | ToolResult(payload, code) | S의 실제 읽기 함수 |

CatalogSnapshot은 변경 불가능한 버전 스냅샷이며 공개 schemas와 name/namespace별 descriptor를 함께 가진다.
입력·메타데이터를 따로 생성해 공개 이름과 실행 핸들러가 어긋나지 않게 한다.
descriptor는 namespace=campus, name, requires_approval(bool), 검증기 참조를 가진다.
descriptor는 불변 메타데이터이며 복사해도 검증기/서비스 참조의 동일성을 유지한다.
JSON schemas·arguments·payload는 깊은 복사하되 검증기가 결속된 서비스 객체를 복제하지 않는다.
선택적 activity_label이 있으면 학생용 도구 activity에 사용하고, 없으면 해당 표시를 생략한다.
쓰기는 execute_read로 호출할 수 없고, A-01에 범용 execute/write 핸들러를 전달하지 않는다.
카탈로그는 턴 시작에 snapshot하고 승인 후 같은 턴에서도 유지한다. 새 턴은 새 snapshot을 받는다.
모델이 요청하지 않은 서비스나 이름을 추정해 호출하지 않는다. 학생 신원은 owner로만 전달한다.
validate는 상태를 변경하지 않는다. 모든 모델 인자는 JSON 파싱 후 검증받고 임의 실행/eval/SQL로 해석하지 않는다.

ValidationFailure는 안전한 설명만 갖고 엔진은 원 호출에 INVALID_TOOL_CALL을 만든다.
실제 execute_read가 반환한 NOT_FOUND/NOT_ELIGIBLE/AMBIGUOUS_ENTITY/NO_DATA와 source는 그대로 소비한다.
ToolResult.code는 공급자가 확정한 결과 분류이고 payload는 원 서비스 JSON이다.
엔진이 root/error 등의 서비스별 형식을 추정하거나 message에서 코드를 추출하지 않는다.
가짜 공급자는 기존 설계의 도구 이름만 사용하며 프로덕션 전체 16개 등록은 이 기능에서 구현하지 않는다.

## 3. ApprovalPort (G/S 제공)

| 작업 | 입력 | 결과 |
|---|---|---|
| prepare | owner, conversation_id, turn_id, 원 call, ValidatedCall | Rejected(ToolResult) 또는 Held(action_id, card, 연결 정보) |
| resolve | owner, conversation_id, action_id | PREPARED 또는 TrustedDecision |
| supersede | owner, conversation_id, call_id, action_id(알면 제공) | 확정된 대체/이미 terminal 결과 |
| presentation | owner, conversation_id, action_id | G 템플릿의 최신 카드 상태 |

- prepare는 사전 검사/초안 보류만 한다. 신청·발급 실행은 하지 않는다.
- G는 학생당 PREPARED 1개와 (conversation_id, call_id) 상관관계의 중복 준비 방지를 보장한다.
  필요한 식별자는 기존 action_drafts 컬럼에서 연결한다. 새 테이블/컬럼을 요구하지 않는다.
- confirm/decline 실행 진입점은 A-01에 없다. P/G가 버튼 요청·소유권·멱등성·트랜잭션·Verify를 처리한 뒤
  A-01.resume에 action_id만 넘긴다. resolve가 G 저장 상태에서 신뢰된 결과를 조회한다.
- 브라우저가 보낸 status/result나 GPT 문장으로 TrustedDecision을 만들지 않는다.
- supersede는 chat text 승인과 무관한 초안 수명 정리다. 이미 CONFIRMED인 업무를 취소/재실행하지 않는다.
  새 메시지와 G 결정이 경합해 이미 terminal이면 G의 실제 결과를 보류 호출에 연결한다.
  같은 배치의 읽기는 이미 완료돼 있으므로 결과를 보존하고 재실행하지 않는다.
- 만료 도구 결과는 DB_SPEC의 EXPIRED이고, P의 410/DRAFT_EXPIRED와 별도다.
- 실패/재조회 불일치라면 G의 실패 payload를 소비한다. A-01이 성공이나 검증 결과를 생성하지 않는다.
- G 연결이 없으면 쓰기 경로는 안전한 미실행 notice로 중단한다. 가짜 승인/자동 실행으로 대체하지 않는다.

## 4. 정리·무효화와 포트 실패

새 메시지의 supersede 실패는 pending을 유지하고 새 처리를 시작하지 않는다.
삭제/로그아웃/리셋은 메모리 무효화를 먼저 하고 알려진 pending을 정리한다.
prepare가 늦게 Held를 반환하면 그 호출 참조로 G.supersede를 요청하고 카드/이력을 게시하지 않는다.
prepare가 예외를 냈으나 보류 여부가 불명확하면 G가 기존 correlation으로 정리할 수 있어야 한다.
clear/logout/reset은 pending뿐 아니라 호출 직전에 등록한 STARTED prepare correlation도 전달한다.
supersede의 정리 완료는 동일 correlation의 in-flight prepare 종료를 동기화하거나,
나중 prepare의 PREPARED 생성을 거부하는 fencing을 포함한다. 현재 조회 결과가 비었다는
사실만으로 성공을 반환하지 않는다. G는 이를 기존 단일 프로세스 조정/초안 상태로 보장하며
이번 기능에서 새 DB 테이블·컬럼을 요구하지 않는다.
정리 실패는 ClearResult/ResetResult의 cleanup_status=incomplete와 cleanup_failures로
상위에 반환해 G/P 재조정 대상임을 알린다. 각 실패는 원 correlation과 안전한 기존 code 또는 None만 가진다.
한 실패 후에도 나머지 참조의 정리를 시도하며 G 미연결/완료 미확인도 실패에 포함한다.
대상이 없으면 G 호출 없이 complete다. A-01이 DB를 직접 보정하거나
삭제된 대화를 복원하지 않는다. 재시작의 PREPARED 만료는 G/P 시작 절차의 필수 책임이다.
외부 부작용의 원자성·실행 취소는 G/S 계약이며 메모리 lease가 이를 대신하지 않는다.

## 5. 공통 반환 안전성

제공자가 반환한 data/card/action은 엔진이 깊은 복사해 보관하고 원본 수치/source를 바꾸지 않는다.
예외에는 인자·학생 데이터·원문 응답을 담아 공개하지 않는다. 예상 밖 예외는 안전한 경계 실패로 변환한다.
A-01은 자동 재시도하지 않고 P/A-03은 알려진 안전한 실패 메타데이터만 소비한다.
내부 ControlResult.execution_state 등은 신규 REST/업무 오류 코드가 아니다.

## 6. 준비 상태와 통합 인수

A-01 구현 인수는 가짜 ModelPort/ToolAccess/ApprovalPort로 수행한다.
실제 A-02/G/S/P 미연결은 해당 전체 업무가 완성됐다는 뜻이 아니며 다음 합류 단계에서 다시 확인한다.
G/S 실연동 때에는 docs/DB_SPEC.md의 좌석 승인/거절·학사 신청 시나리오로
버튼 승인→Commit→Verify와 이 엔진 resume를 함께 검증해야 한다.
