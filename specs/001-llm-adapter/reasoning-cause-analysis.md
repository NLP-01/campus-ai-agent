# reasoning 항목 부재 원인 분석

2026-11-19. SC-001 및 spec.md는 변경하지 않았다.

**후속 갱신:** 아래는 A-04b 실행 전 분석 이력이다. 이후 사용자 승인으로 A-04는 개정
SC-001에 따라 완료했고, [A-04b](a04b-diagnostic.md)도 실제 암호화 추론 항목 재생에 성공했다.
추론 토큰은 조회/계산/검산 단계에서 0/40/15로 달랐다. 플랜 경로 전체의 추론 비지원은
이번 성공과 맞지 않으며, 기존 0은 과제·단계별 사용 차이와 부합한다. 내부 정책까지 확정하지 않는다.

## 결론

원래 조회 요청에서 reasoning 항목이 없었던 것은 SDK나 collector에서 지운 결과가 아니다.
SDK 이전의 수신 SSE에도 reasoning 항목이 없고 reasoning_tokens가 명시적으로 0이었다.
완료 응답은 요청한 모델과 일치했고 reasoning.effort=high를 포함했다.
따라서 부재가 발생한 범위는 이 요청을 처리한 모델/API 서비스 측으로 좁혀진다.
서비스가 왜 0을 반환했는지에 대한 내부 원인은 아직 확정하지 못했다.

## 확인한 증거

기존 진단에서는 실제 전송 body의 include에 reasoning.encrypted_content,
store=false, reasoning.effort=high가 포함됐고 실제 2턴은 성공했다.
이번 분석에서 추가로 SDK 이전의 수신 바이트를 증분 관측해 동일성을 확인했다.
관측한 바이트는 그대로 SDK에 전달했다. 원문·내용·식별자는 저장하지 않았다.

| 이번 정상 조회 진단의 관측 항목 | 결과 |
|---|---|
| 실제 요청 수 / completed 수 / 툴 호출 수 | 1 / 1 / 1 |
| raw SSE와 SDK 이벤트 타입별 개수 일치 | true |
| raw reasoning 항목: added / done / completed | 0 / 0 / 0 |
| SDK reasoning 항목: added / done / completed | 0 / 0 / 0 |
| raw reasoning_tokens 필드 존재 / 값 | true / 0 |
| SDK reasoning_tokens 필드 존재 / 값 | true / 0 |
| 완료 응답 모델이 요청 모델과 일치 | true |
| 완료 응답 reasoning.effort 필드 존재 / 값 | true / high |

raw와 SDK에서 각각 관측한 이벤트 개수는 다음과 같다.

| 이벤트 타입 | raw | SDK |
|---|---:|---:|
| response.created | 1 | 1 |
| response.in_progress | 1 | 1 |
| response.output_item.added | 1 | 1 |
| response.function_call_arguments.delta | 1 | 1 |
| response.function_call_arguments.done | 1 | 1 |
| response.output_item.done | 1 | 1 |
| response.metadata | 1 | 1 |
| response.completed | 1 | 1 |

## 가설별 판단

| 가설 | 판단과 근거 |
|---|---|
| include/store/effort 설정 누락 | 이번 원인으로 배제. 실제 요청 옵션과 완료 응답 high를 확인했다. |
| 다른 모델로 자동 교체 | 이번 원인으로 배제. 완료 응답의 모델 식별자가 요청과 같았다. 모델 내부 라우팅까지 검증한 것은 아니다. |
| SDK 파싱 또는 collector에서 reasoning 유실 | 이번 원인으로 배제. SDK 이전 SSE에도 항목이 없고 이벤트 개수가 일치한다. |
| 암호화돼 항목 타입이 보이지 않음 | 뒷받침하는 증거 없음. reasoning 항목 자체가 없고 토큰 수도 0이다. |
| required 강제 호출 때문에 생략 | 단독 설명으로는 부적합. 이전 high+auto 및 후속 none에서도 항목·토큰이 0이었다. |
| 단순 조회/값 복사라 적응적으로 추론량을 줄임 | 우선 검증할 가설. 기존 스모크는 무인자 조회 1개와 받은 값의 JSON 반환이며 복잡한 계산·선택을 요구하지 않는다. 공식 문서의 적응적 추론 설명과 부합하지만 원인 확정은 아니다. |
| 플랜 경로의 반환·집계 동작 또는 서비스 구현 문제 | 미확인. 공개 제한 문서에는 reasoning을 항상 비활성화한다는 설명이 없다. 요청 수락과 high 반환만으로 서버 내부 처리를 검증할 수는 없다. |

`high`는 추론 노력 수준 설정이다. 공개 문서에서 각 응답의 reasoning_tokens가
반드시 양수여야 한다는 보장은 확인하지 못했다. 따라서 high와 0의 조합만으로
옵션 무시나 API 결함으로 단정하지 않는다.

## 대조 실험의 한계

이번 분석의 추가 실제 요청은 총 2회다. 첫 요청은 동일 모델·high 설정으로
도구 없는 계산 과제를 보내 난이도 영향을 확인하려 했지만 LLM_TIMEOUT으로 종료됐다.
유효한 완료 응답·usage를 확보하지 못했으므로 이를 reasoning=0으로 해석하지 않는다.
이 때문에 단순 과제와 계산 과제의 정상 완료 결과를 비교하는 검증은 미완료다.
두 번째 요청으로 원래 조회의 raw SSE/SDK 일치만 확인하고 추가 호출을 중단했다.
타임아웃 역시 내부 추론이 있었다는 증거로 사용하지 않는다.

가장 좁게 말할 수 있는 결론은 **"이 조회 요청에 대해 서비스가 high 설정을 반환하면서도
reasoning 항목을 보내지 않았고 reasoning 토큰 사용량을 0으로 보고했다"**이다.
단순 과제의 적응적 처리와 서비스 경로의 동작 차이를 최종 구분하려면
완료되는 대조 요청 또는 공급자 측 진단 정보가 더 필요하다.

## 근거 문서

- [공식 reasoning 가이드](https://developers.openai.com/api/docs/guides/reasoning):
  모델의 추론량은 과제 난이도에 따라 조절된다. store=false에서 반환되는 reasoning
  항목의 encrypted_content는 기본 포함되며 명시적 include도 호환 지원된다.
- [공식 Responses API 계약](https://developers.openai.com/api/reference/resources/responses/methods/create):
  reasoning.effort는 추론 노력 수준을 제한·조절하는 설정으로 설명된다.
- [공식 플랜 preview 제한](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations):
  필수 요청 옵션·비지원 필드가 나열돼 있으나 reasoning을 항상 끈다는 설명은 없다.
- [기존 T039 진단](t039-diagnosis.md): 실제 2턴 완료 및 reasoning 항목/토큰 0의 기록.
