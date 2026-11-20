---

description: "Task list for B-03 규칙 검토 확정 (규칙 근거 검증)"
---

# Tasks: B-03 규칙 검토 확정 (규칙 근거 검증)

**Input**: Design documents from `specs/004-rules-source-check/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/rules-validators.md, quickstart.md

**Tests**: 요청됨. spec의 성공 기준 자체가 “테스트로 자동 검증”(FR-001~FR-006, SC-001~SC-002)이다. 테스트를 먼저 작성하고 실패를 확인한 뒤 구현한다.

**Organization**: 사용자 스토리별로 묶었다. US1·US2는 같은 두 파일(`backend/rules/validators.py`, `tests/unit/test_rules_integrity.py`)을 고치므로 서로 병렬로 하지 않는다. US3은 문서만 다뤄 US1·US2와 병렬 가능하다.

## 공통 규칙 (모든 작업)

- Python은 `C:\dev\campus-ai-agent\.venv\Scripts\python.exe`만 쓴다(bare `python` 금지). Bash에서는 `/c/dev/campus-ai-agent/.venv/Scripts/python.exe`.
- **수정 금지**: `policies/` 전체(규칙 JSON 5종, `chunks.jsonl`, `README.md`), `backend/db/seed.py`, `backend/db/seed_data.py`, `docs/`, `.specify/memory/constitution.md`. 결함 주입 테스트는 반드시 `tmp_path`에 복사한 사본을 고친다.
- 새 의존성 금지. 표준 라이브러리(`json`, `pathlib`, `dataclasses`)와 pytest만.
- 함수 시그니처·반환 형식은 [contracts/rules-validators.md](contracts/rules-validators.md)를 따른다.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 다른 파일, 미완료 작업에 의존 없음 → 병렬 가능
- **[Story]**: US1/US2/US3 (spec.md의 사용자 스토리)

---

## Phase 1: Setup

**Purpose**: 패키지 생성

- [X] T001 빈 패키지 파일 `backend/rules/__init__.py`를 만든다(내용은 한 줄 docstring `"""Rule JSON loading and validation (B-03)."""`만). 기존 `backend/__init__.py`가 있으므로 `from backend.rules import validators`로 import 가능해야 한다.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: 모든 스토리가 쓰는 상수·`Problem`·로더. US1·US2 시작 전에 끝나야 한다.

- [X] T002 `tests/unit/test_rules_integrity.py`를 만들고 로더 테스트를 먼저 작성한다(구현 전이라 실패해야 함).
  - 공용 fixture `rules_copy(tmp_path)`: `policies/rules/`의 5개 파일을 `tmp_path / "rules"`로 복사해 그 경로를 반환. 헬퍼 `edit_json(path, fn)`: JSON을 읽어 `fn(data)`로 고친 뒤 `ensure_ascii=False`로 다시 쓴다.
  - `test_load_rule_files_real`: `load_rule_files()` 결과 키가 정확히 `{"grade","leave","return","scholarship","seat"}`.
  - `test_load_policy_ids_real`: `load_policy_ids()` 길이 244, `"SKU-FAQ-021"`과 `"SKU-LIB-018"` 포함.
  - `test_missing_rule_file_raises`: 사본에서 `seat.json` 삭제 → `load_rule_files(rules_copy)`가 `FileNotFoundError`.
  - `test_broken_rule_json_raises`: 사본 `leave.json` 내용을 `"{"`로 덮어씀 → `ValueError`(`json.JSONDecodeError` 포함).
  - `test_broken_chunks_line_raises`: `tmp_path/"chunks.jsonl"`에 정상 줄 1개 + `not json` 줄 → `load_policy_ids(path)`가 `ValueError`; `policy_id` 키가 없는 JSON 줄 → `KeyError`.
- [X] T003 `backend/rules/validators.py`를 만들고 계약의 기반 부분을 구현해 T002를 통과시킨다.
  - 상수: `ROOT = Path(__file__).resolve().parents[2]`, `RULES_DIR = ROOT/"policies"/"rules"`, `CHUNKS_PATH = ROOT/"policies"/"chunks.jsonl"`, `RULE_FILE_NAMES = ("grade","leave","return","scholarship","seat")`, `DEMO_ASSUMPTION = "DEMO_ASSUMPTION"`.
  - `Problem`: `@dataclass(frozen=True)`, 필드 `kind`, `file`, `rule_id`, `json_path`, `value`. `kind`는 `INVALID_SOURCE` / `EMPTY_OR_NON_LIST_SOURCE` / `DUPLICATE_RULE_ID` 중 하나. `__str__`은 한 줄 `f"{kind} {file} {rule_id or '-'} {json_path} {value!r}"`.
  - `load_rule_files(rules_dir=RULES_DIR) -> dict[str, object]`: `RULE_FILE_NAMES` 순서로 `<name>.json`을 UTF-8로 읽어 파싱. 파일 누락·JSON 오류는 예외를 잡지 않고 그대로 올린다(“통과로 처리하지 않는다”).
  - `load_policy_ids(chunks_path=CHUNKS_PATH) -> set[str]`: 빈 줄(공백만) 건너뛰고 각 줄 `json.loads(line)["policy_id"]`를 모은다. 예외는 그대로 올린다.
  - 내부 헬퍼 `_walk(node, path="", rule_id=None)`: dict/list를 재귀 순회하며 `(json_path, key, value, nearest_rule_id)`를 yield. dict에 `rule_id`가 있으면 그 하위의 `nearest_rule_id`로 쓴다. 경로 표기는 `rules[5].source`, `scholarships[3].criteria[0].source`, 최상위는 `source`.

**Checkpoint**: `pytest tests/unit/test_rules_integrity.py -q` 로더 테스트 통과.

---

## Phase 3: User Story 1 - 규칙 근거 자동 검증 (Priority: P1) 🎯 MVP

**Goal**: 5개 파일의 모든 깊이 `source` 값이 `chunks.jsonl`의 `policy_id` 또는 `DEMO_ASSUMPTION`인지 검사하고, 아니면 파일·rule_id·경로·값을 보고한다(FR-001~FR-003, FR-006).

**Independent Test**: 실제 파일에서 `find_source_problems(...) == []`, 결함을 넣은 사본에서 해당 `Problem`이 정확히 나온다.

### Tests for User Story 1

- [X] T004 [US1] `tests/unit/test_rules_integrity.py`에 source 검사 테스트를 추가한다(구현 전 실패 확인).
  - `test_real_sources_are_valid`: 실제 파일·실제 policy_id로 `find_source_problems` 결과 `[]`. 실패 시 메시지로 문제 목록이 보이도록 `assert problems == [], "\n".join(map(str, problems))`.
  - `test_real_source_count`: 실제 파일의 `source` 키 총수가 79임을 확인(검사 누락 방지용 회귀값; spec Assumptions의 2026-11-19 실측).
  - `test_invalid_source_reported_with_location`: 사본 `seat.json`에서 `rule_id == "SEAT-OPEN-HOURS"`인 규칙의 `source`에 `"SKU-LIB-999"` 추가 → 문제 정확히 1건, `kind="INVALID_SOURCE"`, `file="seat"`, `rule_id="SEAT-OPEN-HOURS"`, `json_path`가 `rules[` 로 시작해 `.source`로 끝남, `value="SKU-LIB-999"`.
  - `test_empty_or_non_list_source`: 사본에서 한 규칙 `source`를 `[]`로, 다른 규칙 `source`를 문자열 `"SKU-LIB-016"`으로 바꿈 → `EMPTY_OR_NON_LIST_SOURCE` 2건. (data-model: “`values`는 비어 있지 않은 목록이어야 한다.”)
  - `test_nested_sources_are_checked`: 사본 `seat.json`의 `info_only[0].source`와 `grade.json` 최상위 `source`에 각각 `"BAD-ID"` 추가 → 2건 검출, 앞의 것은 `rule_id is None`·`json_path == "info_only[0].source"`, 뒤의 것은 `json_path == "source"`.
  - `test_policy_id_match_is_exact`: 사본에 `"sku-lib-017"`과 `"SKU-LIB-017 "`(끝 공백) 추가 → 둘 다 `INVALID_SOURCE`. (research R3: 정규화 없이 정확히 일치)
  - `test_demo_assumption_is_allowed`: 사본 한 규칙 `source`를 `["DEMO_ASSUMPTION"]`으로 바꿈 → `[]`. `"demo_assumption"`이면 `INVALID_SOURCE`.

### Implementation for User Story 1

- [X] T005 [US1] `backend/rules/validators.py`에 `find_source_problems(rule_files, policy_ids) -> list[Problem]`를 구현해 T004를 통과시킨다. `_walk`로 키가 정확히 `source`인 모든 값을 찾는다(키 이름 `sources` 등은 대상 아님). 값이 `list`가 아니거나 비면 `EMPTY_OR_NON_LIST_SOURCE` 1건(`value`=원래 값). 목록이면 원소마다 `x != DEMO_ASSUMPTION and x not in policy_ids`일 때 `INVALID_SOURCE` 1건. 첫 오류에서 멈추지 않고 전부 모은다. 순서는 `RULE_FILE_NAMES` 순서 → 파일 내 등장 순서.
- [X] T006 [US1] 테스트 전체를 실행해 확인한다: `/c/dev/campus-ai-agent/.venv/Scripts/python.exe -m pytest tests/unit/test_rules_integrity.py -q`. 이어 `git status --short policies/`가 비어 있음(실제 규칙 파일 미변경)을 확인한다.

**Checkpoint**: US1 단독으로 SC-001 충족, SC-002 중 “존재하지 않는 근거 값” 경우 충족.

---

## Phase 4: User Story 2 - rule_id 유일성과 장학금 시드 일치 (Priority: P1)

**Goal**: 5개 파일 전체에서 `rule_id` 중복 0건, 장학금 `rule_id` 16개 = 시드 16개(FR-004, FR-005).

**Independent Test**: 실제 파일에서 중복 `[]`·시드 일치 예외 없음, 사본에서 중복·불일치가 각각 보고된다.

> US1과 같은 두 파일을 고치므로 US1(T004~T006) 이후 순서대로 진행한다.

### Tests for User Story 2

- [X] T007 [US2] `tests/unit/test_rules_integrity.py`에 rule_id·시드 테스트를 추가한다(구현 전 실패 확인).
  - `test_real_rule_ids_unique`: `find_duplicate_rule_ids(load_rule_files()) == []`, 그리고 실제 `rule_id` 총수 47(회귀값).
  - `test_duplicate_rule_id_across_files`: 사본 `return.json`의 첫 규칙 `rule_id`를 `"LEAVE-STATUS"`로 바꿈 → `DUPLICATE_RULE_ID` 1건, `value="LEAVE-STATUS"`, 위치에 `leave`와 `return`이 모두 나타남.
  - `test_duplicate_rule_id_within_file`: 사본 `seat.json`의 `SEAT-AVAILABLE` 규칙 `rule_id`를 `"SEAT-ONE-PER-STUDENT"`로 바꿈 → 1건, 두 위치 모두 `seat`.
  - `test_scholarship_rule_ids_match_seed`: 기존 `backend.db.seed.validate_rule_ids()`가 예외 없이 끝나고, `scholarship.json`의 `scholarships[*].rule_id` 집합 크기 16, `{row[-1] for row in seed_data.SCHOLARSHIPS}` 크기 16, 두 집합 동일. DB 파일을 만들지 않는다.
  - `test_scholarship_removed_or_renamed_is_reported`: 사본 `scholarship.json`에서 `SCH-LEESB` 장학금 객체를 삭제 → `validate_rule_ids(path)`가 `SeedValidationError`, `extra_rule_ids == {"SCH-LEESB"}`, `missing_rule_ids == set()`. 별도로 `SCH-CORP`를 `SCH-CORP-X`로 바꾼 사본 → `missing_rule_ids == {"SCH-CORP-X"}`, `extra_rule_ids == {"SCH-CORP"}`.

### Implementation for User Story 2

- [X] T008 [US2] `backend/rules/validators.py`에 `find_duplicate_rule_ids(rule_files) -> list[Problem]`를 구현해 T007을 통과시킨다. `_walk`로 키 `rule_id`의 모든 값을 `(file, json_path)`와 함께 모으고, 2회 이상 나온 값마다 `DUPLICATE_RULE_ID` 1건을 만든다. `file`·`json_path`에는 모든 위치를 `"; "`로 이어 담고(예: `file="leave; return"`), `rule_id`와 `value`에는 중복 값을 넣는다. 시드 비교는 새로 구현하지 않고 `backend.db.seed.validate_rule_ids`를 재사용한다(`seed.py` 수정 금지).
- [X] T009 [US2] `tests/unit/test_rules_integrity.py` 전체 실행으로 US1·US2 테스트가 함께 통과하는지 확인한다.

**Checkpoint**: SC-002의 세 경우(근거 값·중복·장학금 불일치) 모두 실패로 검출, SC-003·SC-004 충족.

---

## Phase 5: User Story 3 - 남은 데모 가정 값 보고 (Priority: P2)

**Goal**: 팀 합의 대상 데모 가정 값 3개를 값 변경 없이 보고(FR-007, FR-008).

**Independent Test**: 보고서의 값이 DB_SPEC 7장 학기 시드 표·`backend/db/seed_data.py`와 같고, 기존 `test_terms_match_db_spec_table`이 통과한다.

- [X] T010 [P] [US3] `specs/004-rules-source-check/demo-assumptions.md`를 작성한다. 값은 `backend/db/seed_data.py`의 학기 행(`2026-1`, `2027-1`)과 `docs/DB_SPEC.md` 7장 학기 시드 표에서 읽어 옮기고, 두 곳이 같은지 확인한다.
  - **팀 합의 대상 표** (열: 항목 | 현재 값 | 근거(DB_SPEC 7장 표의 `*`) | 쓰는 규칙 | 영향):
    - 2026-1 휴·복학 정규 신청기간 `2026-01-19 ~ 2026-01-30` — `LEAVE-APPLICATION-WINDOW`, `LEAVE-RE-LEAVE-WINDOW`, `RETURN-APPLICATION-WINDOW`의 시작일(`leave_return_apply_start`)·재휴학 마감(`leave_return_apply_end`). 현재 데모 날짜(2026-11-16) 기준 판정에는 직접 쓰이지 않는 지난 학기 값임을 적는다.
    - 2027-1 개강일 `2027-03-02` — `LEAVE-APPLICATION-WINDOW`의 개시 90일 계산(`term.start_date + 90`), `apply_term_transitions`의 학적 반영 시점(DB_SPEC 3.2), 시나리오 10·13.
    - 2027-1 1/4선 `2027-03-29` — `RETURN-APPLICATION-WINDOW` 마감(`quarter_line_date`).
  - **참고(합의 대상 아님) 표**: DB_SPEC 7장의 다른 `*` 값(이전 학기 2022-2~2025-2 전체 일정, 2027-1 성적발표일 `2027-07-02`, 장학금 신청기간 면학A·희망플러스 `2027-01-26 ~ 2027-02-02`, 면학B `2027-03-16 ~ 2027-03-27`)과 규칙의 `DEMO_ASSUMPTION` 6건(`grade.json` `GPA-PNP`, `scholarship.json` `SCH-NO-DUPLICATE`, `seat.json` `SEAT-ONE-PER-STUDENT`·`SEAT-AVAILABLE`·`info_only` 이용시간·연장·반납).
  - 문서 첫머리에 “값은 B-03에서 변경하지 않았다. 변경은 팀 합의 후 DB_SPEC 7장 → 시드 → 테스트 순으로 한다(헌장: 문서 선행)”를 적는다.
- [X] T011 [US3] 값 불변을 확인한다: `/c/dev/campus-ai-agent/.venv/Scripts/python.exe -m pytest tests/integration/test_seed_contents.py -q` 통과, `git diff ca3d66a -- policies/ backend/db/seed_data.py backend/db/seed.py docs/ .specify/memory/constitution.md`가 비어 있음.

**Checkpoint**: SC-005 충족.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T012 [quickstart.md](quickstart.md) 1~4단계를 실행해 기대 결과와 같은지 확인한다. 전체 `pytest -q`가 기존 283 통과·1 건너뜀 + B-03 신규 테스트 모두 통과여야 한다(SC-006: 네트워크·GPT 없이 한 번 실행).
  - **결과 (2026-11-20)**: `test_rules_integrity.py` 17 통과, `test_seed_contents.py` 14 통과, 전체 300 통과·1 건너뜀. `git diff ca3d66a -- policies/ backend/db/seed_data.py backend/db/seed.py docs/ .specify/memory/constitution.md` 비어 있음.
- [X] T013 구현 결과를 기록한다. `docs/backlog.md`의 B-03 `(완료)` 표시는 `docs/` 수정 금지 지시에 따라 하지 않고, 완료 보고 시 사용자에게 표시 여부를 묻는다.
  - **결과**: 신규 테스트 17개(로더 5, US1 7, US2 5). 실측 `source` 79, `rule_id` 47(중복 0), 장학금 16 = 시드 16, `policy_id` 244. speckit-implement 규칙상 체크리스트 파일은 읽기 전용이므로 `checklists/requirements.md` 대신 여기에 기록했다.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (T001)** → **Foundational (T002→T003)** → **US1 (T004→T005→T006)** → **US2 (T007→T008→T009)** → **Polish (T012→T013)**
- **US3 (T010→T011)**: 코드에 의존하지 않으므로 언제든 시작 가능(T001 이전도 가능). T012 전에 끝나야 한다.

### User Story Dependencies

- **US1 (P1)**: Foundational 이후. 다른 스토리 의존 없음.
- **US2 (P1)**: Foundational 이후. 기능상 US1과 독립이지만 같은 파일(`validators.py`, `test_rules_integrity.py`)을 고치므로 US1 다음에 순서대로.
- **US3 (P2)**: 독립(문서만).

### Within Each User Story

- 테스트 작성 → 실패 확인 → 구현 → 통과 확인.

### Parallel Opportunities

- T010(US3, 문서)은 T001~T009 어느 작업과도 병렬 가능.
- 그 밖의 작업은 모두 같은 두 파일을 순서대로 고치므로 병렬 없음.

---

## Parallel Example

```bash
# 개발자 A: 코드 경로
Task: "T002~T009 backend/rules/validators.py + tests/unit/test_rules_integrity.py"

# 개발자 B: 문서 경로 (동시에)
Task: "T010 specs/004-rules-source-check/demo-assumptions.md 작성"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. T001 → T002 → T003 (기반)
2. T004 → T005 → T006 (US1)
3. **STOP and VALIDATE**: 실제 파일 통과 + 잘못된 근거 값 검출 → SC-001 충족

### Incremental Delivery

1. MVP(US1) → US2 추가(중복·시드 일치) → US3 보고서 → Polish
2. 각 단계 후 `pytest tests/unit/test_rules_integrity.py -q`로 이전 스토리 회귀 확인

---

## Notes

- 결함 주입은 항상 `tmp_path` 사본으로. 실제 `policies/` 파일을 고치는 테스트는 금지.
- 회귀 수치(79 source, 47 rule_id, 244 policy_id, 장학금 16)는 2026-11-19 `policies/` 버전(`ca3d66a`) 실측이다. `policies/`가 의도적으로 갱신되면 이 수치와 spec Assumptions를 함께 갱신한다.
- 커밋은 사용자가 요청할 때만 한다.
