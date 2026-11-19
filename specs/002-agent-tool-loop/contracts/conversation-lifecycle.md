# Contract: 대화 수명·동시 처리·초기화

[명세](../spec.md) FR-013~018 및 [data-model.md](../data-model.md)의 저장소 계약이다.
실제 cookie 인증/HTTP 라우팅은 기존 P 설계에 남긴다.

## 1. 소유권과 조회

- ConversationStore는 서버 수명 동안 하나이며 단일 이벤트 루프에서만 사용한다.
- 새 ID는 c_+UUID로 생성한다. 명시된 ID가 없으면 자동 생성하지 않고 NOT_FOUND다.
- (session_key, student_id)를 모두 확인한다. 같은 학생의 다른 세션도 타 소유자다.
- 미존재/타 소유자는 동일한 안전한 NOT_FOUND이며 raw 이력 조회·모델/도구/G 작업 0회다.
- view는 public 이력의 복사본만 반환한다. 진행 중 부분 모델 출력은 보이지 않는다.
  카드가 있으면 G.presentation의 최신 상태를 반영하고 lease 유효성을 다시 확인한다.
  카드 갱신 실패를 오래된 PREPARED 카드의 정상 조회로 가장하지 않는다.
  이때 ConversationView.failure에 dependency 실패를 표시하고 카드 없는 완료 이력·고정 notice만 반환한다.
  pending과 저장 카드 상태를 변경하지 않으며 원 예외를 전파하지 않는다.

## 2. admission과 lease

메타데이터 Lock 안에서 owner/엔트리 유효성을 확인하고 operation_id와 busy를 한 번 설정한다.
busy일 때는 새 작업을 줄 세우지 않고 busy TurnResult/고정 처리 중 notice를 반환한다.
view와 invalidate는 장시간 작업 종료를 기다리지 않는다. 외부 await 동안 store 잠금은 잡지 않는다.

lease 검사는 외부 await 복귀, 다음 도구 실행 직전, raw/public 변경·결과 게시 직전에 수행한다.
무효면 NOT_FOUND로 중단하고 어떤 결과도 재게시하지 않는다. finally는 현재 같은 lease만 해제한다.
오래된 작업의 finally가 새 작업의 busy를 해제할 수 없다.

## 3. 초기화 범위

| 상황 | 메모리 대상 | G/P 연결 |
|---|---|---|
| 새 대화/명시적 대화 삭제 | 해당 소유 대화 한 개 | 그 대화의 보류 초안 대체 |
| 로그아웃 | 그 세션의 모든 대화 및 세션 epoch | 그 세션 소유 대화들의 보류 정리 |
| 서버 재시작 | 새 store는 빈 상태 | G/P가 기존 PREPARED 만료 |
| 관리자 데모 리셋 | 전체 대화/store epoch | 관리자/G/S가 업무 시드·초안·로그 리셋 |

초기화는 pending과 STARTED prepare의 correlation을 정리 계획으로 복사하고 레코드를 무효화/제거한다.
이미 완료된 신청·발급을 대화 삭제 때문에 지우지 않는다.
리셋 자체의 업무 데이터 복원은 관리자 기능이며 A-01이 DB/로그 파일을 직접 지우지 않는다.
clear_conversation/clear_session은 ClearResult, reset_runtime은 ResetResult를 반환한다.
공통 필드는 memory_cleared=true, invalidated_count, cleanup_status, cleanup_failures다.
G 정리가 일부/전부 실패해도 메모리는 제거된 채 유지하며 incomplete와 실패 correlation을 반환한다.
모든 정리의 종료 동기화/fencing을 확인했거나 대상이 없으면 complete다. 한 정리 실패 후에도 다른 참조를
시도하며 중복 correlation은 한 번만 정리한다. 빈 session/runtime은 count=0·complete·빈 failures다.
미존재/타 소유자 clear_conversation은 NOT_FOUND이며 G 호출은 없다. 필드 제약과 공개 제한은
[데이터 모델 8.1](../data-model.md#81-clearresult--resetresult--cleanupfailure)을 따른다.

## 4. 삭제와 지연 결과

- 모델 대기 중 삭제: 완료 응답이 도착해도 저장·표시·다음 도구 실행을 모두 차단한다.
- read 대기 중 삭제: 이미 시작한 read를 실행하지 않았다고 주장하지 않으며 결과를 버리고 후속 실행을 막는다.
- prepare 대기 중 삭제: 늦은 Held를 게시하지 않고 기존 correlation으로 G 정리를 요청한다.
  G의 정리 완료 뒤 같은 in-flight prepare가 새 PREPARED를 만들 수 없어야 한다.
- 결정/업무 실행이 이미 완료된 경우: G/S의 실제 결과는 유지하며 대화 복원을 위해 재실행하지 않는다.
- task 취소는 정리 후 재전파한다. 취소 여부와 무관하게 세대 검사로 늦은 결과를 차단한다.

## 5. 새 메시지와 승인 대체

보류 중 새 메시지는 일반 message이며 "응"도 승인으로 처리하지 않는다.
G.supersede의 terminal 결과를 받아 원 hold 슬롯에 연결한다. 같은 배치 읽기는 이미 완료돼 있으며
읽기·invalid/extra-write/overflow 결과를 USER_SUPERSEDED로 덮어쓰거나 다시 실행하지 않는다.
이미 확정/거절된 상태와 경합했으면 그 실제 결과를 원 hold에 보존한다.
이전 batch가 닫힌 뒤 새 메시지를 append하고 새 예산으로 처리한다.
G 대체 실패에서는 기존 대기·이력을 유지하고 새 요청을 진행하지 않는다.

## 6. receipt와 공개 이력

receipt는 대화/세대/action/call에 결속해 terminal 결정을 한 번 적용한다.
완료/중단 결과를 캐시하며 설명 실패가 재실행 트리거가 되지 않는다.
APPLIED 이후 모델 설명/후속 배치의 취소도 살아 있는 대화에서는 FINISHED/stopped로 확정한 뒤 재전파한다.
이미 무효화된 대화의 receipt는 생성하거나 복구하지 않는다.
중복 응답은 당시 처리 회신을 재사용하되 현재 카드 상태·awaiting 여부를 동기화한다.
다른 최신 턴/대기의 상태를 과거 receipt로 덮어쓰지 않는다. 삭제 때 receipt도 함께 제거한다.

raw_items에는 user·정상 완료 output 전체·원순서 결과를 보존한다. display_messages에는
사용자 입력과 허용된 서버 메시지만 저장한다. 원형 배열을 public view로 내보내지 않는다.
모델 요청 실패는 사용자 입력/고정 오류 안내만 표시하고 가짜 assistant 성공 항목을 만들지 않는다.

## 7. 결정적 검증

asyncio.Event로 모델/read/prepare를 각각 멈춘 뒤 clear/logout/reset을 호출하고 해제한다.
이력 부활·새 대화 오염·후속 도구 실행·잘못된 busy 해제가 모두 0회인지 확인한다.
메시지/재개 두 작업을 같은 입구에 진입시켜 한 작업만 실행하는지 검증한다.
새 store 인스턴스에서 옛 ID 접근은 NOT_FOUND이고 업무 결과 삭제 호출은 0회여야 한다.
반환된 view나 가짜 모델 인자를 변경해도 원 store 이력이 바뀌면 실패다.
초기화 결과의 대상 없음·전부 성공·일부 실패·전부 실패·G 미연결·중복 correlation을 검증한다.
각 경우의 memory_cleared/count/status/failures가 실제 무효화와 일치해야 하며 반환 참조를 변경해도 저장 상태가 바뀌지 않는다.
