# Contract: `backend.db` 모듈

후속 기능(S-01~05, G-01~03, P-03)이 이 계약에만 의존한다. 함수 본문은 구현 단계에서 정한다.

## `backend.db.session`

| 이름 | 시그니처 | 보장 |
|---|---|---|
| `DEFAULT_DB_PATH` | `Path` | 저장소 루트의 `campus.db` |
| `make_engine` | `(db_path: Path = DEFAULT_DB_PATH, *, busy_timeout_s: float = 5) -> sqlalchemy.Engine` | 모든 새 연결: `foreign_keys=1`, 드라이버 자동 BEGIN 비활성화, `PRAGMA busy_timeout` = `busy_timeout_s*1000`. 엔진 트랜잭션(`engine.begin()`)은 `BEGIN IMMEDIATE`로 시작. 파일을 만들거나 스키마를 생성하지 않음 |

`busy_timeout_s`는 테스트에서 잠금 경합을 빠르게 확인하기 위한 인자이며 운영 기본값은 5초다(FR-005).

## `backend.db.schema`

| 이름 | 시그니처 | 보장 |
|---|---|---|
| `SCHEMA_PATH` | `Path` | `backend/db/schema.sql` (DB_SPEC 4장 DDL 원문) |
| `TABLE_NAMES` | `tuple[str, ...]` | DB_SPEC 2장의 13개 테이블 이름 |
| `create_schema` | `(db_path: Path) -> None` | 파일이 없거나 빈 DB에 13개 테이블과 모든 인덱스 생성. 이미 테이블이 있으면 `FileExistsError` 계열 오류로 거부(덮어쓰지 않음) |

## `backend.db.seed`

| 이름 | 시그니처 | 보장 |
|---|---|---|
| `RULES_PATH` | `Path` | `policies/rules/scholarship.json` |
| `SeedValidationError` | `Exception` 하위 | 속성 `missing_rule_ids: set[str]`, `extra_rule_ids: set[str]`, `students_without_leave_record: list[int]`. `str()`은 차이를 사람이 읽을 수 있게 나열 |
| `validate_rule_ids` | `(rules_path: Path = RULES_PATH) -> None` | 규칙 JSON과 시드 장학금의 `rule_id` 집합이 다르거나 파일을 읽을 수 없으면 `SeedValidationError`. DB를 건드리지 않음 |
| `verify_leave_records` | `(conn) -> None` | `ON_LEAVE` 학생마다 반영된 휴학 신청 수 = `consecutive_leave_semesters`가 아니면 `SeedValidationError(students_without_leave_record=…)`. 읽기만 함. `sqlite3.Connection` 또는 SQLAlchemy `Connection` |
| `seed` | `(db_path: Path, *, rules_path: Path = RULES_PATH) -> None` | 스키마가 만들어진 빈 DB에: `validate_rule_ids` → 한 트랜잭션으로 전체 삽입 → `verify_leave_records` → 커밋. 어느 단계든 실패하면 DB에 시드 행이 남지 않음 |
| `build_database` | `(db_path: Path, *, rules_path: Path = RULES_PATH) -> None` | `create_schema` + `seed`. 파일이 이미 있으면 거부 |
| `reset_database` | `(db_path: Path = DEFAULT_DB_PATH, *, rules_path: Path = RULES_PATH) -> None` | `<db_path>.tmp`에 `build_database` 후 기존 DB·부속 파일(`-wal`, `-shm`, `-journal`) 삭제, `os.replace`로 교체. 실패 시 임시 파일만 삭제하고 기존 DB 유지. `demo_date`·대화 메모리·로그는 건드리지 않음 |

## 결정성

같은 `seed_data`와 규칙 JSON으로 만든 두 DB는 모든 테이블의 모든 행·컬럼이 같다(기록 시각 포함). 시드 경로에서 현재 시각·난수를 쓰지 않는다.
