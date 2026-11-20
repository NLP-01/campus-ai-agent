# Contract: `backend/rules/validators.py`

순수 함수 모음. 파일을 읽기만 하고 쓰지 않는다. DB·네트워크를 쓰지 않는다. 경로 인자는 기본값이 저장소의 실제 경로이며, 테스트는 `tmp_path`의 사본 경로를 넘긴다.

## 상수

| 이름 | 값 |
|---|---|
| `RULE_FILE_NAMES` | `("grade", "leave", "return", "scholarship", "seat")` |
| `DEMO_ASSUMPTION` | `"DEMO_ASSUMPTION"` |
| `RULES_DIR` | `<repo>/policies/rules` |
| `CHUNKS_PATH` | `<repo>/policies/chunks.jsonl` |

## 함수

### `load_rule_files(rules_dir=RULES_DIR) -> dict[str, object]`
- 반환: `{name: parsed_json}` (5개).
- 오류: `RULE_FILE_NAMES` 중 파일이 없거나 JSON이 깨지면 예외(`FileNotFoundError`/`ValueError`)를 그대로 올린다.

### `load_policy_ids(chunks_path=CHUNKS_PATH) -> set[str]`
- 반환: 빈 줄을 제외한 각 줄의 `policy_id` 집합.
- 오류: 줄이 JSON이 아니거나 `policy_id`가 없으면 예외.

### `find_source_problems(rule_files, policy_ids) -> list[Problem]`
- 모든 깊이의 `source` 키를 검사한다.
- `source`가 목록이 아니거나 비었으면 `EMPTY_OR_NON_LIST_SOURCE`.
- 원소가 `policy_ids`에도 없고 `DEMO_ASSUMPTION`도 아니면 `INVALID_SOURCE` (원소마다 한 건).
- 정상이면 `[]`.

### `find_duplicate_rule_ids(rule_files) -> list[Problem]`
- 모든 깊이의 `rule_id` 값을 모은다. 2회 이상인 값마다 `DUPLICATE_RULE_ID` 한 건, 모든 위치를 담는다.
- 정상이면 `[]`.

## `Problem`

불변 데이터 객체(`kind`, `file`, `rule_id`, `json_path`, `value`). `str(problem)`은 한 줄로 `kind file rule_id json_path value`를 보여준다(SC-002: 메시지만으로 위치 확인).

## 재사용 (변경 없음)

`backend.db.seed.validate_rule_ids(rules_path)` — 장학금 `rule_id` 집합과 `seed_data.SCHOLARSHIPS` 비교. 불일치 시 `SeedValidationError(missing_rule_ids, extra_rule_ids)`.

## 테스트 계약 (`tests/unit/test_rules_integrity.py`)

| 테스트 | 기대 |
|---|---|
| 실제 파일 5종 로드 | 5개, 예외 없음 |
| 실제 `source` 검사 | `[]` |
| 실제 `rule_id` 중복 검사 | `[]` |
| 실제 장학금 rule_id vs 시드 | 예외 없음, 양쪽 16개 |
| 사본에 `SKU-LIB-999` 주입 | `INVALID_SOURCE` 1건, 파일·rule_id·경로·값 포함 |
| 사본의 `source`를 `[]`/문자열로 변경 | `EMPTY_OR_NON_LIST_SOURCE` |
| 중첩 위치(`info_only`, 최상위 `source`) 주입 | 검출됨 |
| 대소문자·공백 변형(`sku-lib-017`, `"SKU-LIB-017 "`) | `INVALID_SOURCE` |
| 다른 파일에 기존 `rule_id` 복제 / 같은 파일 내 복제 | `DUPLICATE_RULE_ID`, 두 위치 |
| 장학금 하나 제거·이름 변경한 사본 | `SeedValidationError`, 차이 집합 보고 |
| 규칙 파일 하나 누락 / 깨진 JSON / 깨진 chunks 줄 | 예외 |
