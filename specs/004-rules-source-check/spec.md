# Feature Specification: B-03 규칙 검토 확정 (규칙 근거 검증)

**Feature Branch**: `004-rules-source-check`

**Created**: 2026-11-19

**Status**: Draft

**Input**: User description: "B-03 규칙 JSON 5종(`policies/rules/`) 검토·확정 — 모든 `source`가 `chunks.jsonl`의 `policy_id`이거나 `DEMO_ASSUMPTION`인지 테스트로 자동 검증, `rule_id` 중복 없음, `scholarship.json`의 `rule_id` 16개 = DB 시드 16개, 남은 데모 가정 값(2026-1 신청기간, 2027-1 개강일·1/4선)은 값을 바꾸지 않고 목록으로 보고(팀 합의 대상)."

**기준 문서**: `docs/backlog.md` B-03, `docs/SPEC.md` 1.4·4.4·5.2~5.4·7.3, `docs/DB_SPEC.md` 3.2·5.2~5.4·7장·8장, `policies/README.md`. 이 spec은 위 문서 내용만으로 작성했다. `docs/`와 헌장은 수정하지 않으며, 문서 간 불일치는 [문서 불일치 보고](#문서-불일치-보고-수정하지-않음)에 모은다.

## 배경

판정(Rule Engine)은 `policies/rules/*.json`의 구조화된 조건을, 설명(RAG)은 `policies/chunks.jsonl`의 실제 규정 문장을 쓴다(SPEC 1.4, 4.4). 두 자료가 어긋나면 GPT가 판정 결과의 근거로 존재하지 않는 조항을 인용하게 된다. 그래서 규칙마다 근거 조항(`source`)을 적고, 규정에 없는 값은 `DEMO_ASSUMPTION`으로 표시하며, 이를 테스트로 검사한다(SPEC 4.4, DB_SPEC 8장 “규칙 JSON의 모든 `source`”). B-03은 이 검증을 자동화하고 규칙 파일을 S-03(장학)·S-04(휴·복학)가 의존할 수 있는 확정 상태로 만든다(backlog: S-03·S-04의 선행 B-03).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - 규칙 근거 자동 검증 (Priority: P1)

개발자가 규칙 JSON이나 정책 코퍼스를 고친 뒤 테스트를 돌리면, 규칙 5종의 모든 `source` 값이 코퍼스에 실제 있는 조항이거나 `DEMO_ASSUMPTION`인지 자동으로 확인된다. 어긋나면 어느 파일·어느 규칙의 어떤 값이 문제인지 알려준다.

**Why this priority**: SPEC 4.4가 요구하는 정합성 검사이고, 판정 결과의 근거 인용(헌장 III·IV)이 이 검사에 기대므로 가장 먼저 필요하다.

**Independent Test**: 현재 저장소에서 테스트를 실행해 통과를 확인하고, 임시 사본에서 `source` 하나를 존재하지 않는 `policy_id`로 바꿔 실패와 위치 표시를 확인한다.

**Acceptance Scenarios**:

1. **Given** 현재 규칙 JSON 5종과 `chunks.jsonl`, **When** 근거 검증 테스트를 실행하면, **Then** 모든 `source` 값이 `chunks.jsonl`의 `policy_id` 또는 `DEMO_ASSUMPTION`이어서 통과한다.
2. **Given** 어떤 규칙의 `source`에 코퍼스에 없는 값(예: `SKU-LIB-999`)이 들어간 규칙 파일, **When** 테스트를 실행하면, **Then** 실패하고 파일명·규칙 위치·잘못된 값을 보고한다.
3. **Given** 규칙의 최상위가 아닌 중첩 위치(공통 규칙, 장학금별 조건, `info_only` 항목 등)의 `source`, **When** 테스트를 실행하면, **Then** 그 값도 같은 기준으로 검사된다.

---

### User Story 2 - rule_id 유일성과 장학금 시드 일치 (Priority: P1)

개발자가 테스트를 돌리면 규칙 5종 전체에서 `rule_id`가 한 파일 안에서도, 파일 사이에서도 겹치지 않는지, 그리고 `scholarship.json`의 장학금 `rule_id` 16개가 DB 시드의 `scholarships.rule_id` 16개와 같은 집합인지 확인된다.

**Why this priority**: Rule Engine은 `rule_id`별 검사 함수로 판정하고(헌장 III), 장학금 행은 `rule_id`로 규칙을 1:1 참조한다(DB_SPEC 3.2, 5.2). 중복이나 불일치는 잘못된 규칙 적용으로 바로 이어진다.

**Independent Test**: 현재 저장소에서 통과를 확인하고, 임시 사본에서 `rule_id`를 복제하거나 장학금 하나를 빼서 각각 실패를 확인한다.

**Acceptance Scenarios**:

1. **Given** 현재 규칙 5종, **When** 테스트를 실행하면, **Then** 모든 `rule_id`가 전체에서 유일해 통과한다.
2. **Given** 서로 다른 두 파일(또는 한 파일 안)에 같은 `rule_id`가 있는 규칙 세트, **When** 테스트를 실행하면, **Then** 실패하고 중복된 `rule_id`와 위치를 보고한다.
3. **Given** 현재 `scholarship.json`과 DB 시드, **When** 테스트를 실행하면, **Then** 장학금 `rule_id` 집합(16개)과 시드 `scholarships.rule_id` 집합(16개)이 같아 통과한다.
4. **Given** 규칙 JSON에만 있거나 시드에만 있는 장학금 `rule_id`, **When** 테스트를 실행하면, **Then** 실패하고 양쪽 차이를 보고한다.

---

### User Story 3 - 남은 데모 가정 값 보고 (Priority: P2)

팀이 합의해야 할 데모 가정 값(학사일정에 없어 임의로 정한 날짜)을 한 곳에서 목록으로 본다. 값은 바꾸지 않고, 각 값이 어디에 있고 왜 가정인지만 정리한다.

**Why this priority**: backlog B-03의 “남은 데모 가정 값 팀 합의”를 위한 입력이다. 검증 자동화(P1)와 독립적으로 제공할 수 있다.

**Independent Test**: 보고 문서를 열어 세 항목이 모두 있고 값이 DB_SPEC 7장 학기 시드 표·현재 시드와 같은지 대조한다.

**Acceptance Scenarios**:

1. **Given** DB_SPEC 7장 학기 시드 표(`*` 표시), **When** 보고서를 확인하면, **Then** 2026-1 휴·복학 정규 신청기간(2026-01-19 ~ 2026-01-30), 2027-1 개강일(2027-03-02), 2027-1 1/4선(2027-03-29)이 현재 값·근거 문서 위치·영향을 받는 판정(신청기간·복학 마감 등)과 함께 나열된다.
2. **Given** B-03 작업 전후, **When** 학기 시드 값과 규칙 JSON을 비교하면, **Then** 위 데모 가정 값은 변경되지 않았다.

---

### Edge Cases

- `source`가 문자열 하나가 아니라 목록이고 그 안에 `policy_id`와 `DEMO_ASSUMPTION`이 섞여 있으면(예: `grade.json`의 `GPA-PNP`), 각 원소를 따로 검사한다.
- `source`가 빈 목록이거나 비어 있는 문자열이면 근거 누락으로 실패한다.
- `rule_id` 없이 `source`만 있는 항목(`info_only`, `grade_points` 등)도 `source` 검사 대상이다.
- `policy_id`는 대소문자·공백까지 정확히 일치해야 한다(`sku-lib-017`, `SKU-LIB-017 `은 불일치).
- 규칙 JSON이나 `chunks.jsonl`이 읽을 수 없거나 형식이 깨졌으면 검사를 통과로 처리하지 않고 실패한다.
- 장학금 `rule_id`(16종)와 공통 규칙 `rule_id`(`SCH-STATUS` 등)는 같은 파일에 있으므로 유일성 검사 범위에 함께 포함된다. DB 시드 일치 검사는 장학금 16종만 대상이다.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: 자동 테스트는 `policies/rules/`의 규칙 파일 5종(`leave`, `return`, `scholarship`, `grade`, `seat`)을 모두 읽고, 중첩 위치를 포함한 모든 `source` 값을 수집해야 한다.
- **FR-002**: 각 `source` 값(목록이면 각 원소)은 `chunks.jsonl`의 `policy_id` 중 하나이거나 정확히 `DEMO_ASSUMPTION`이어야 하며, 아니면 테스트가 실패해야 한다.
- **FR-003**: 실패 시 테스트는 파일명, 규칙 위치(`rule_id`가 있으면 `rule_id`), 잘못된 값을 메시지에 포함해야 한다.
- **FR-004**: 자동 테스트는 규칙 5종 전체에서 `rule_id`가 파일 안·파일 사이 모두 중복되지 않음을 검사해야 한다.
- **FR-005**: 자동 테스트는 `scholarship.json`의 장학금 `rule_id` 집합이 16개이고 DB 시드의 `scholarships.rule_id` 집합(16개)과 같음을 검사해야 한다. 이 검사는 업무 DB 파일 없이 실행할 수 있어야 한다(헌장 VI).
- **FR-006**: 모든 테스트는 GPT·네트워크 없이 로컬에서 실행되어야 한다(헌장 VI).
- **FR-007**: 남은 데모 가정 값 보고서를 기능 폴더에 둔다. 최소 항목은 2026-1 휴·복학 정규 신청기간, 2027-1 개강일, 2027-1 1/4선이며, 항목마다 현재 값, 근거 위치(DB_SPEC 7장 학기 시드 표의 `*`), 이 값을 쓰는 규칙(`LEAVE-APPLICATION-WINDOW`, `RETURN-APPLICATION-WINDOW` 등), “팀 합의 대상” 표시를 적는다.
- **FR-008**: B-03 작업은 데모 가정 값(학기 시드의 `*` 값, 규칙의 `DEMO_ASSUMPTION` 값)을 변경하지 않는다.
- **FR-009**: `docs/`와 헌장은 수정하지 않는다. 검토 중 발견한 문서 간·문서-규칙 간 불일치는 보고서로 남긴다.
- **FR-010**: B-03은 규칙 JSON 5종과 `chunks.jsonl`의 내용을 수정하지 않는다. 현재 `policies/` 버전(244개 조각)을 확정본으로 보고 검증 테스트로 고정한다.

### Key Entities

- **규칙 파일(Rule Set)**: `policies/rules/*.json` 5종. 각 규칙은 `rule_id`, 검사 조건, 사유 코드, 메시지, `source`(근거 목록)를 가진다. `info_only` 등 판정에 쓰지 않는 안내 항목도 `source`를 가진다.
- **근거 값(source)**: `chunks.jsonl`의 `policy_id`(예: `SKU-LEAVE-006`, `SKU-FAQ-016`) 또는 데모 가정 표시 `DEMO_ASSUMPTION`.
- **정책 청크(Policy Chunk)**: `chunks.jsonl`의 한 줄 = 한 조항. 식별자 `policy_id`(현재 244개, 규정 223 + 운영 안내 21).
- **장학금 시드 행**: `scholarships` 테이블 16행. `rule_id`로 `scholarship.json`의 장학금 규칙과 1:1 대응(DB_SPEC 7장 장학금 시드 표).
- **데모 가정 값**: 학사일정·규정에 없어 데모용으로 정한 값. 학기 시드 표의 `*` 값과 규칙의 `DEMO_ASSUMPTION`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 규칙 5종의 `source` 값 100%가 코퍼스 조항 또는 `DEMO_ASSUMPTION`임이 자동 테스트로 확인되고, 현재 저장소에서 테스트가 통과한다.
- **SC-002**: 존재하지 않는 근거 값, 중복 `rule_id`, 장학금 `rule_id` 불일치를 각각 하나씩 주입한 3가지 경우 모두 테스트가 실패하고, 메시지만 보고 문제 위치를 찾을 수 있다.
- **SC-003**: 규칙 5종 전체의 `rule_id` 중복이 0건이다.
- **SC-004**: `scholarship.json` 장학금 `rule_id` 16개와 DB 시드 `scholarships.rule_id` 16개가 차이 0건으로 일치한다.
- **SC-005**: 데모 가정 값 보고서에 지정된 3개 항목(2026-1 신청기간, 2027-1 개강일, 2027-1 1/4선)이 모두 현재 값과 함께 실려 있고, 작업 전후 해당 값 변경이 0건이다.
- **SC-006**: 검증 테스트 전체가 네트워크·GPT 없이 한 번의 테스트 실행으로 끝난다.

## Assumptions

- 현재 상태(2026-11-19, `policies/` 새 버전 `ca3d66a` 기준 재검사): `chunks.jsonl` 244개(`SKU-FAQ-021` 포함). 규칙 5종의 `source` 79건은 모두 목록 형식이고 빈 값·코퍼스에 없는 값 0건. `rule_id` 47개 중복 0건. 장학금 `rule_id` 16개 = 시드 16개. 기존 테스트 283건 통과. 따라서 B-03의 산출물은 이 상태를 고정하는 회귀 테스트와 데모 가정 값 보고서다.
- 근거 검증은 존재 여부만 본다. 인용한 조항이 그 규칙의 내용을 실제로 뒷받침하는지(의미 검토)는 자동 테스트 범위 밖이다.
- 데모 가정 값 보고서의 필수 항목은 사용자가 지정한 3개다. DB_SPEC 7장의 다른 `*` 값(이전 학기 2022-2~2025-2 전체, 2027-1 성적발표일, 장학금 신청기간 면학A·B·희망플러스)과 규칙의 `DEMO_ASSUMPTION` 6건(`GPA-PNP`, `SCH-NO-DUPLICATE`, `SEAT-ONE-PER-STUDENT`, `SEAT-AVAILABLE`, `info_only`의 이용시간·연장, 반납)은 참고로 함께 적되 팀 합의 대상으로 지정하지 않는다.
- 장학금 시드 비교는 기존 시드 데이터(B-01·B-02 산출물)를 기준으로 하며, 시드 실행 시 집합 검사(DB_SPEC 7장)는 이미 있으므로 B-03은 이를 테스트로 확인한다.
## 문서 불일치 보고 (수정하지 않음)

`policies/` 새 버전 기준으로 다시 검사한 결과, 남은 불일치는 **없다**. 첫 초안에서 보고한 아래 항목은 새 버전에서 모두 해소되었다(이전 초안의 원인은 `policies/`가 구버전이었던 것).

| # | 이전 불일치 | 새 버전 상태 |
|---|---|---|
| 1 | `policies/README.md` “장학금 15종” | 16종, 판정 4종·파생값 기술 |
| 2 | SPEC 7.3 “운영 안내 21” vs 코퍼스 20 | 코퍼스 21(합계 244)로 일치 |
| 3 | 문서가 인용한 `SKU-FAQ-021` 코퍼스에 없음 | `SKU-FAQ-021`(자유열람실 운영 안내) 추가, `SEAT-OPEN-DAY`·`SEAT-OPEN-HOURS` 근거로 사용 |
| 4 | DB_SPEC 8장 `SCH-REGULAR-TERM` 규칙 없음 | 공통 규칙 `SCH-REGULAR-TERM`(8학기, `SKU-SCHOLAR-016`) 추가 |
| 5 | `scholarship.json`에 `PENDING_GRADES`·`status_resolution`·`first_term_policy`·`target_semester_no` 없음, `SCH-STATUS` 복학 예정자 불명확 | 모두 반영(`derived_values`, `status_resolution`, 장학금별 `first_term_policy`, `SCH-STATUS`는 `target_term_status` 검사) |
| 6 | 재휴학에도 개시 90일 적용 | `LEAVE-APPLICATION-WINDOW`는 `GENERAL`만, 재휴학은 `LEAVE-RE-LEAVE-WINDOW`(정규 신청기간, `SKU-LEAVE-009`) |
| 7 | 열람실 휴관일 규칙 없음 | `SEAT-OPEN-DAY`(`library_operation_days`, `SKU-LIB-018`·`SKU-FAQ-021`) 추가 |

**작업 이력 참고:** 사용자는 새 `policies/`가 `main`에 반영되었다고 했으나, 검사 시점에 해당 커밋 `ca3d66a feat: update policies`는 `004-rules-source-check` 브랜치에만 있고 로컬 `main`(`7d1ef98`)에는 없다. 그래서 rebase로 바뀐 것은 없다(`Current branch is up to date`). 이 브랜치를 병합하면 `main`에 반영된다.
