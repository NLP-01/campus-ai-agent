# T039 진단과 SC-001 개정 제안

최초 기록 2026-11-17. **2026-11-19 개정안 승인·반영 완료, T039 완료**.
아래 초기 진단과 제안은 승인 전 이력이다. A-04는 개정 SC-001로 완료하고
추론 항목 실왕복은 별도 [A-04b](a04b-diagnostic.md)로 분리했다.

## 실제 전송 요청

실행 명령: `python -m scripts.smoke_llm_adapter --live --diagnose`.
외부 추론 요청은 2회, 자동 재시도는 0회다. 아래는 실제 전송 직전 HTTP request hook으로
확인한 메타데이터다. 두 요청의 키 집합은 같았다.

| 항목 | 확인 결과 |
|---|---|
| body 키 9개 | include, input, instructions, model, reasoning, store, stream, tool_choice, tools |
| include | reasoning.encrypted_content 포함 |
| store | false |
| reasoning 키 | effort |
| reasoning.effort | high |

## SSE 이벤트 개수

| 이벤트 타입 | 1턴 | 2턴 |
|---|---:|---:|
| response.created | 1 | 1 |
| response.in_progress | 1 | 1 |
| response.output_item.added | 1 | 1 |
| response.function_call_arguments.delta | 1 | 0 |
| response.function_call_arguments.done | 1 | 0 |
| response.content_part.added | 0 | 1 |
| response.output_text.delta | 0 | 26 |
| response.output_text.done | 0 | 1 |
| response.content_part.done | 0 | 1 |
| response.output_item.done | 1 | 1 |
| response.metadata | 1 | 1 |
| response.completed | 1 | 1 |

| 항목 비교 | 1턴 | 2턴 |
|---|---|---|
| added 항목 타입·개수 | function_call: 1 | message: 1 |
| done 항목 타입·개수 | function_call: 1 | message: 1 |
| completed.output 타입 순서 | [function_call] | [message] |
| 반환 output 타입 순서 | [function_call] | [message] |
| reasoning 개수: added / done / completed | 0 / 0 / 0 | 0 / 0 / 0 |
| reasoning 키 집합: added / done / completed | [] / [] / [] | [] / [] / [] |
| encrypted_content 존재 개수: added / done / completed | 0 / 0 / 0 | 0 / 0 / 0 |

## 2턴 검증

| 검증 | 결과 |
|---|---|
| completed 응답 수 | 2 |
| 받은 전체 output + 대응 function_call_output의 원형·순서 재전송 | replay_equal=true |
| fixture 정답 확인 | fixture_answer_verified=true |
| 추가 툴 호출 | 0 |
| 오류 | 0 |
| 현재 SC-001 충족 | false |

어디에서도 reasoning 항목이 관찰되지 않았고 2턴은 성공했다. done에만 reasoning이 있는
조건은 관찰되지 않았으므로 collector의 수집 기준은 이번 진단으로 변경하지 않았다.
reasoning 부재가 서비스 전체에서 항상 발생한다고 일반화하지 않는다.
암호화 항목의 실제 replay는 검증되지 않았다. 해당 보존 경로의 가상 응답 회귀 검증은 유지한다.

원본 body·응답 텍스트·fixture 내용·토큰·ID·암호화 내용은 기록하지 않았다.
개수·키 이름·타입 이름·사용자가 지정한 요청 옵션과 검증 불리언만 기록했다.
전체 오프라인 회귀: **112 passed, 1 skipped (9.92s)**.
SKIP은 Windows에서 해당하지 않는 Unix mode 전용 검사다.

## 승인된 개정안 — 2026-11-19 반영 완료

SC-001을 아래 문장으로 교체하는 것을 제안한다.

> 유효한 플랜 계정의 대표 조회 시나리오 1개에서, 첫 툴 호출 응답으로 받은 모든 output
> 항목의 원형·순서를 유지하고 대응 function_call_output을 붙여 후속 요청을 보낸다.
> 연속된 모델 요청 2회가 정상 완료되고 후속 응답이 fixture 정답을 반영해야 한다.
> 검증 대상 이력의 항목·순서·호출 대응 관계에 누락이나 변형이 0건이어야 한다.
> 암호화된 추론 항목이 반환되면 이를 포함해 보존하며, 반환되지 않은 항목은 생성하지 않는다.
> 암호화 항목 부재 자체를 실패로 판정하지 않는다.

암호화 항목이 있는 경우의 보존 의무(FR-009)는 유지한다. 실제 검증 여부와
가짜 응답 계약 검증 여부도 계속 구분한다. SC-002의 크레딧 미사용 범위는 바꾸지 않는다.

이 기준과 충돌하는 `spec.md` 문구도 같은 승인 범위에서 정리할 것을 제안한다.

- US1 설명·첫 인수 시나리오: 암호화 항목의 반환을 필수 전제로 두는 대신
  "반환된 모든 출력 항목(암호화 추론 항목이 있으면 포함)"을 보존하도록 표현한다.
- Edge Cases: 실제 암호화 항목이 반드시 있어야 한다는 인수 조건을 제거하고,
  반환된 항목의 원형 보존·2턴 완료를 판정 기준으로 참조한다.
- FR-016 후반: 실제 2턴 인수와 별도로, 암호화 항목의 존재/부재·확장 필드·순서 보존을
  오프라인 계약 테스트로 필수 검증하고, 미검증 사실을 구분해 기록하도록 한다.
- Assumptions의 인수 전제: 암호화 항목을 반환하는 모델·실제 암호화 항목의 존재를
  필수 조건에서 제거하고, 실제 2턴 성공 증거는 여전히 필수로 둔다.

2026-11-19 승인 후 문서를 먼저 정합화하고 정상 스모크의 암호화 부재 조기 중단을 제거했다.
기존 실제 2턴·원형 보존·정답 증거로 개정 SC-001을 충족한다. 실제 암호화 항목 왕복의
미검증 사실은 유지하며 별도 A-04b 결과와 구분한다.

## reasoning_tokens 추가 확인 (2026-11-19)

사용자 요청으로 별도 실제 플랜 2턴 진단을 1회 실행했다. 완료 응답은 2개다.
`usage.output_tokens_details.reasoning_tokens`의 존재 여부와 수치만 확인했다.

| 턴 | reasoning_tokens_present | reasoning_tokens |
|---|---|---:|
| 1 | true | 0 |
| 2 | true | 0 |

두 값은 필드 부재를 0으로 바꾼 결과가 아니라 API 응답에 명시된 0이다.
이 실행의 API 보고 기준 reasoning 토큰 수는 두 턴 모두 0이다.
서버 내부 처리 전체를 단정하거나, 암호화된 reasoning 항목이 존재했다고 해석하지 않는다.
응답 내용·fixture 내용·토큰·ID는 출력하지 않았다. spec.md는 변경하지 않았다.

가짜 응답으로 부재/명시적 0/양수/null/부적합 값과 원문 비노출을 검증했다.
전체 오프라인 회귀: **121 passed, 1 skipped (10.15s)**.

같은 날 추가 [원인 분석](reasoning-cause-analysis.md)에서는 원래 조회의 SDK 이전 SSE에서도
reasoning 항목 0개·명시적 reasoning_tokens=0을 확인했다. SDK 관측과 일치하며
완료 응답 모델 일치·effort=high도 확인했다. 계산 과제 대조는 LLM_TIMEOUT으로 미완료다.
