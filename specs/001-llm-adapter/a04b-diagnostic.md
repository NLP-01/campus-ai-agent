# A-04b: 추론 항목 실제 왕복 후속 진단

2026-11-19 사용자 요청. A-04 완료와 분리한다. 신규 업무 툴·DB·endpoint·의존성은 없다.

## 계약

- CLI: `python -m scripts.diagnose_reasoning_roundtrip --live`.
- 실호출 시작 표식 `.local/a04b-live.started`를 배타적으로 생성해 같은 진단의
  재실행을 막는다. 상세 메타데이터 타임라인은 `.local/a04b-diagnostic.json`에 저장한다.
- 개인 chatgpt_plan만 사용한다. 실제 모델 요청은 합계 최대 3회다.
  SDK/전송 재시도 0회이며 오류 시 코드만 기록하고 중단한다.
- 이 진단의 설정 복사본에만 연결/읽기/전체 timeout=300초를 적용한다.
  일반 어댑터의 10/120/180초 설정과 .env는 변경하지 않는다.
- 기존 검증용 get_my_grades는 과목 6개를 반환한다. 이전 재수강 성적 1개와
  학점포기 1개를 제외하고 4개 과목으로 가중 평점을 계산해 소수 셋째 자리에서 절사한다.
  규칙·학생·과목은 DEMO_ASSUMPTION인 연결 진단용 고정 fixture다. 실제 업무 판정을 대체하지 않는다.
  정답은 코드의 고정 기대값이며 Decimal 기반 로컬 검산과 일치해야 한다.
- 정상 첫 요청은 high·auto·요약 미요청이다. 전체 output 뒤에 원 호출의
  call_id/name/namespace와 맞는 function_call_output을 붙여 두 번째 요청을 보낸다.
- 첫 응답에 reasoning이 있으면 그 항목을 포함한 원형·순서 재전송과 두 번째 완료·정답을 확인한다.
  첫 응답에 없고 두 번째에 있으면 남은 세 번째 요청으로 두 번째 reasoning 전체의 재생을 확인한다.
- 첫 두 응답 모두 reasoning이 0개이면 세 번째에만 reasoning.summary=auto를 추가한다.
  이때도 기존 전체 이력을 보존한다. 세 번째에서 처음 나타나더라도 네 번째 호출은 하지 않으며
  관측 성공과 왕복 미검증을 구분한다. 여전히 0개이면 중단한다.
- 최초 output_item.added의 item.type과 UTC 도착 시각·요청 시작 이후 경과 ms,
  주요 이벤트 타임라인, reasoning 항목/토큰 개수, 원형 재전송·정답 확인 불리언만 기록한다.
  원본 요청/출력·요약 텍스트·암호화 내용·토큰·ID는 출력/저장하지 않는다.

## summary=auto 사전 확인

[Responses API 계약](https://developers.openai.com/api/reference/resources/responses/methods/create)은
reasoning.summary=auto를 지원한다. [플랜 preview 제한](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)의
비지원 필드 목록에는 reasoning/summary가 없다. 따라서 이번 조건부 진단에서 허용된 것으로
판단한다. 플랜별 지원 보장은 별개이므로 실제 거부 시 오류 코드만 기록하고 중단한다.
요약은 내부 원문과 다른 출력이지만 이번 진단에서는 요약 내용도 기록하지 않는다.

## 완료 판단

핵심 성공은 **실제로 받은 reasoning 항목 원형 재전송 + 후속 completed + 고정 정답**이다.
암호화 내용 존재 개수도 별도로 기록한다. reasoning 부재·타임아웃·예산 소진을 성공으로 바꾸지 않는다.
A-04b의 미성공은 승인된 개정 기준으로 완료한 A-04를 다시 미완료로 만들지 않는다.

## 결과

**핵심 검증 완료 — 2026-11-19, 실제 요청 3/3회, completed 3회.**

사전 오프라인 검증: 전체 **130 passed, 1 skipped**. 첫/둘째/셋째 응답에서의 추론 관측,
원형 재생·요약 1회·최대 3회·timeout 즉시 중단·300초 격리·요약/암호화 내용 비노출을 검증했다.

| 실제 요청 | 단계 | 최초 output_item.added 타입 | 도착 시각(KST) | 경과 ms | reasoning_tokens |
|---|---|---|---|---:|---:|
| 1 | 툴 조회 요청 | function_call | 2026-11-19 09:41:15.468 | 4217 | 0 |
| 2 | 6과목 fixture 제외·평점 계산 | reasoning | 2026-11-19 09:41:19.978 | 3953 | 40 |
| 3 | 두 번째 reasoning 원형 재생·검산 | reasoning | 2026-11-19 09:41:24.069 | 3576 | 15 |

- reasoning 항목 관측: 요청 1은 added/done/completed 모두 0개,
  요청 2·3은 각각 added/done/completed에 1개씩이다.
- 요청 2에서 받은 reasoning 항목 1개(암호화 내용 포함)를 모든 output과 함께
  원형·순서 그대로 요청 3에 재전송했다. 실제 전송 input과 구성 이력의 동일성은 true다.
- reasoning_items_replayed=1, encrypted_items_replayed=1,
  roundtrip_verified=true, replay_equal=true, fixture_answer_verified=true다.
- summary_attempted=false이며 실제 전송의 summary=auto 개수도 0이다.
  요청 2에서 reasoning이 관측되어 요약 분기를 사용하지 않았다.
- 연결/읽기/전체 제한은 이 진단에서만 각각 300초였다. 일반 설정은 유지했다.
- 세 번째 완료 후 종료했다. 추가 실호출·자동 재시도·유료 경로 사용은 0회다.
- 메타데이터만 포함한 전체 이벤트 타임라인은 제외 경로
  `.local/a04b-diagnostic.json`에 보관했다. 원문·암호화 내용·요약 내용은 기록하지 않았다.

이번 관측으로 동일 플랜 연결에서 계산 단계에는 reasoning 항목을 반환하고 실제 왕복할 수
있음을 확인했다. 기존 단순 조회의 0을 플랜 전체의 추론 비지원이나 수집기 오류로 해석할
근거는 없다. 과제·단계에 따른 추론 사용 차이가 관측됐지만 서버의 내부 선택 정책은 단정하지 않는다.
