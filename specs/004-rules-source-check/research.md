# Research: B-03 규칙 검토 확정 (규칙 근거 검증)

Technical Context에 미해결 항목은 없다. 아래는 설계 선택과 그 근거다.

## R1. 검사 로직의 위치

- **Decision**: 순수 함수로 된 검사 모듈 `backend/rules/validators.py`를 두고, 테스트 `tests/unit/test_rules_integrity.py`가 이를 호출한다.
- **Rationale**: SPEC 9장 권장 디렉터리에 `backend/rules/  # eligibility, validators`가 이미 있어 새 구조가 아니다(헌장 VIII). 검사를 함수로 두면 실제 파일 검사와 “일부러 망가뜨린 사본” 검사(SC-002)를 같은 코드로 할 수 있고, 이후 S-03·S-04의 Rule Engine이 시작 시 같은 검사를 재사용할 수 있다.
- **Alternatives considered**: 테스트 파일 안에만 로직을 둠 — 더 단순하지만 결함 주입 테스트에서 경로 인자를 받는 헬퍼가 결국 필요하고 재사용이 안 됨. `scripts/` CLI 추가 — 문서에 없는 진입점이라 제외.

## R2. `source` 수집 방식

- **Decision**: 각 규칙 파일 JSON 전체를 재귀로 순회해 키 이름이 정확히 `source`인 모든 값을 수집한다. 값은 목록이어야 하며, 각 원소를 따로 검사한다. 함께 JSON 경로(예: `common_rules[2].source`)와 가장 가까운 상위 `rule_id`를 기록한다.
- **Rationale**: `source`는 `rules`, `common_rules`, `scholarships[*]` 내부 조건, `info_only`, 최상위(`grade.json`) 등 여러 깊이에 있다(spec Edge Cases). 키 위치를 하드코딩하면 새 섹션이 추가될 때 검사가 조용히 빠진다. 현재 79건 모두 목록 형식이므로 “목록이 아니거나 빈 목록이면 실패”로 형식을 고정한다.
- **Alternatives considered**: 파일별 스키마 지정 — 규칙 구조가 파일마다 달라 유지비가 큼. 문자열도 허용 — 현재 쓰이지 않고 형식만 흐려짐.

## R3. 허용 값 판정

- **Decision**: 허용 집합 = `chunks.jsonl` 각 줄의 `policy_id` 집합 ∪ {`DEMO_ASSUMPTION`}. 공백·대소문자 정규화 없이 정확히 일치해야 한다.
- **Rationale**: SPEC 4.4, 헌장 VI. 정규화하면 GPT가 인용할 실제 ID와 다른 값이 통과한다.
- **Alternatives considered**: `policies/*.md`의 메타 주석에서 ID 수집 — 기준은 RAG 입력인 `chunks.jsonl`(SPEC 4.4).

## R4. rule_id 유일성

- **Decision**: 5개 파일 전체를 재귀 순회해 키 `rule_id`의 값을 모두 모으고, 2회 이상 나오면 값과 모든 위치(파일, JSON 경로)를 보고한다.
- **Rationale**: 공통 규칙과 장학금 규칙이 같은 파일에 있고, 장학금 내부 조건에도 `rule_id`가 있을 수 있어 재귀가 안전하다. 현재 47개 중복 0.

## R5. 장학금 rule_id = 시드 일치

- **Decision**: 기존 `backend.db.seed.validate_rule_ids()`를 재사용한다(DB 없이 `seed_data.SCHOLARSHIPS`와 비교). B-03 테스트는 추가로 양쪽 개수가 각각 16임을 확인한다.
- **Rationale**: DB_SPEC 7장 “시드 스크립트는 … 시작 시 검사”가 이미 B-02에서 구현됨. 같은 판정을 두 번 구현하지 않는다(헌장 VIII “설계에 정한 서비스 재사용”). 불일치 시 `missing_rule_ids`·`extra_rule_ids`로 양쪽 차이가 보고된다(US2 시나리오 4).
- **Alternatives considered**: 새 비교 함수 — 중복 구현.

## R6. 데모 가정 값 보고와 “값 불변” 보장

- **Decision**: 보고서는 `specs/004-rules-source-check/demo-assumptions.md`. 값 불변(FR-008)은 기존 `tests/integration/test_seed_contents.py::test_terms_match_db_spec_table`(학기 시드 = DB_SPEC 7장 표)과, B-03 작업에서 규칙 JSON·`seed_data.py`를 수정하지 않는다는 diff 확인으로 보장한다.
- **Rationale**: 학기 값은 이미 문서 표와 테스트로 고정되어 있다. B-03이 그 값을 바꾸지 않으므로 새 테스트가 필요 없다.
- **Alternatives considered**: 3개 값을 하드코딩한 새 테스트 — 문서 표와 이중 기준이 생김.

## R7. 실패 메시지 형식

- **Decision**: 검사 함수는 문제 목록(빈 목록 = 통과)을 반환하고, 테스트는 `assert problems == []`로 실패 시 목록 전체를 보여준다. 각 문제는 `파일명`, `rule_id`(없으면 `-`), JSON 경로, 값을 담는다.
- **Rationale**: FR-003, SC-002 “메시지만 보고 위치를 찾을 수 있다”. 첫 오류에서 멈추지 않고 전부 보고한다.

## R8. 깨진 입력

- **Decision**: 규칙 파일이나 `chunks.jsonl`을 읽지 못하거나 JSON이 깨졌으면 예외를 그대로 올려 테스트가 실패하게 한다. 규칙 파일 개수가 정확히 5개(`grade, leave, return, scholarship, seat`)가 아니면 실패한다.
- **Rationale**: spec Edge Cases “통과로 처리하지 않는다”. 파일 누락 시 검사 대상이 줄어 조용히 통과하는 것을 막는다.
