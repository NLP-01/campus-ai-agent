# Data Model: B-03 규칙 검토 확정

모두 파일 기반 읽기 전용 데이터다. DB 테이블은 새로 만들지 않는다.

## RuleFile (규칙 파일)

| 속성 | 설명 |
|---|---|
| name | `grade`, `leave`, `return`, `scholarship`, `seat` 중 하나 (정확히 5개) |
| path | `policies/rules/<name>.json` |
| content | 파일별 구조가 다른 JSON 객체 |

**검증**: 5개 모두 존재하고 UTF-8 JSON으로 읽혀야 한다. 하나라도 없거나 깨지면 실패.

## SourceRef (근거 참조)

규칙 파일 안 어디에서든 키 이름이 `source`인 값.

| 속성 | 설명 |
|---|---|
| file | 소속 RuleFile 이름 |
| json_path | 예: `rules[5].source`, `scholarships[3].criteria[0].source`, `source`(최상위) |
| rule_id | 가장 가까운 상위 객체의 `rule_id`, 없으면 `None` (`info_only`, `grade_points` 등) |
| values | 문자열 목록 |

**검증**:
- `values`는 비어 있지 않은 목록이어야 한다.
- 각 원소는 `PolicyChunk.policy_id` 중 하나이거나 정확히 `DEMO_ASSUMPTION`.

## RuleIdRef (rule_id 참조)

| 속성 | 설명 |
|---|---|
| file, json_path | 위치 |
| rule_id | 값 |

**검증**: 5개 파일 전체에서 같은 `rule_id`가 두 번 이상 나오면 안 된다(현재 47개).

## PolicyChunk (정책 조각)

`policies/chunks.jsonl`의 한 줄. 이 기능은 `policy_id`만 쓴다(현재 244개, 규정 223 + `SKU-FAQ-001`~`021`).

## ScholarshipRuleSet ↔ ScholarshipSeedRow

- `scholarship.json`의 `scholarships[*].rule_id` 집합(16개)
- `backend/db/seed_data.SCHOLARSHIPS`의 `rule_id`(마지막 열) 집합(16개)

**검증**: 두 집합이 같아야 한다. 차이는 `missing_rule_ids`(규칙 JSON에만), `extra_rule_ids`(시드에만)로 보고(기존 `SeedValidationError`).

## Problem (검사 결과 한 건)

| 속성 | 설명 |
|---|---|
| kind | `INVALID_SOURCE` / `EMPTY_OR_NON_LIST_SOURCE` / `DUPLICATE_RULE_ID` |
| file | RuleFile 이름 (중복은 위치 여러 개) |
| rule_id | 관련 `rule_id` 또는 `-` |
| json_path | 위치 |
| value | 문제 값 |

검사 결과 = Problem 목록. 빈 목록이면 통과.

## DemoAssumption (보고 항목, 문서 전용)

| 속성 | 설명 |
|---|---|
| item | 예: 2026-1 휴·복학 정규 신청기간 |
| current_value | 시드 현재 값 (변경 금지) |
| basis | DB_SPEC 7장 학기 시드 표의 `*` |
| used_by | 이 값을 쓰는 규칙 `rule_id` |
| status | 팀 합의 대상 / 참고 |

팀 합의 대상: 2026-1 신청기간(2026-01-19~2026-01-30), 2027-1 개강일(2027-03-02), 2027-1 1/4선(2027-03-29).
