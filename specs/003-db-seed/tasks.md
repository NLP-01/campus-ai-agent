---
description: "B-01·B-02 DB와 시드의 사용자 시나리오별 구현 작업"
---

# Tasks: B-01·B-02 DB와 시드

**Input**: `specs/003-db-seed/` 설계 산출물
**Prerequisites**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[db-module 계약](contracts/db-module.md), [CLI 계약](contracts/cli.md), [quickstart.md](quickstart.md),
[헌장](../../.specify/memory/constitution.md), [`docs/DB_SPEC.md`](../../docs/DB_SPEC.md) 4·7장
**Created**: 2026-11-19

**Tests**: spec의 각 Independent Test·SC-001~006, quickstart, 헌장 VI(GPT 없이 pytest)가 검증을 요구하므로 테스트 작업을 포함한다.
각 시나리오는 테스트 작성 → 실패 확인 → 구현 → 통과 순서로 진행한다. 네트워크·GPT·실제 학교 데이터를 쓰지 않는다.

**Organization**: Setup → Foundational → US1(스키마·엔진) → US2(시드 데이터) → US3(시드 검증) → US4(리셋) → Polish.
spec의 네 시나리오는 모두 P1이며 이 순서가 의존 순서다.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 서로 다른 파일이고 미완료 작업에 의존하지 않아 병렬 가능.
- **[Story]**: US1~US4 = spec의 User Story 1~4.
- Python은 항상 `C:\dev\campus-ai-agent\.venv\Scripts\python.exe`를 쓴다.

## Path Conventions

- source: `backend/db/{__init__.py, schema.sql, schema.py, session.py, seed_data.py, seed.py}`, `scripts/{seed.py, reset.py}`
- tests: `tests/conftest.py`, `tests/unit/`, `tests/integration/`
- 모든 경로는 저장소 루트 기준. `policies/rules/scholarship.json` 원본은 수정하지 않는다(실패 테스트는 `tmp_path` 사본 사용).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: 의존성과 패키지 뼈대

- [X] T001 `requirements.in`에 `SQLAlchemy>=2.0.44,<2.1`을 추가하고 venv에 설치한 뒤, 새로 설치된 패키지(SQLAlchemy와 끌려온 의존성)의 정확한 버전을 기존 형식(`name==version`, 알파벳 순)으로 `requirements.txt`에 추가한다. `python -c "import sqlalchemy; print(sqlalchemy.__version__)"`가 Python 3.14.3에서 성공하는지 확인한다. 2.0 계열 휠이 3.14에서 설치되지 않으면 `<2.2`로 올리고 `specs/003-db-seed/research.md` R-3을 갱신한다
- [X] T002 [P] 빈 패키지 파일 `backend/db/__init__.py`를 만든다(공개 이름 재수출 없음)
- [X] T003 [P] `git check-ignore -v campus.db campus.db.tmp campus.db-wal campus.db-shm campus.db-journal`로 기존 `.gitignore`(`*.db`, `*.db-*`, `*.tmp`)가 DB·임시·부속 파일을 모두 제외하는지 확인한다. 하나라도 빠지면 `.gitignore`에 패턴을 추가한다

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: 모든 시나리오 테스트가 쓰는 공용 fixture

- [X] T004 `tests/conftest.py`에 fixture를 추가한다: `db_path`(= `tmp_path / "campus.db"`, 파일은 만들지 않음)와 헬퍼 `dump_db(path) -> dict[str, list[tuple]]`(표준 `sqlite3`로 `sqlite_master`의 모든 사용자 테이블을 이름순으로, 각 테이블은 `SELECT * ... ORDER BY 1` 결과). 기존 `isolated_environment` autouse fixture와 네트워크 차단은 그대로 둔다

**Checkpoint**: fixture 준비 완료 — US1부터 시작

---

## Phase 3: User Story 1 - 빈 저장소에서 13개 테이블 만들기 (Priority: P1) 🎯 MVP

**Goal**: DB_SPEC 4장 DDL 그대로 13개 테이블·인덱스 생성, 연결마다 외래키·`BEGIN IMMEDIATE`·busy timeout 5초 (FR-001~006)

**Independent Test**: 빈 `tmp_path` 파일에 `create_schema` 후 테이블 목록과 제약 위반 시도 확인. 시드 불필요

### Tests for User Story 1

- [X] T005 [P] [US1] `tests/unit/test_db_schema.py` 작성: (a) `create_schema(db_path)` 후 `sqlite_master`의 사용자 테이블 집합이 정확히 `academic_terms, students, courses, enrollments, attendance_records, scholarships, scholarship_applications, academic_applications, study_rooms, study_seats, seat_assignments, action_drafts, library_operation_days` 13개; (b) `docs/DB_SPEC.md`의 "## 4. 실행 가능한 SQLite DDL" 절 첫 ```` ```sql ```` 블록과 `backend/db/schema.sql` 내용이 줄 끝 공백·빈 줄 정규화 후 같음; (c) 인덱스 `idx_courses_term, idx_enrollments_student, idx_attendance_enrollment_date, idx_scholarships_target, idx_scholarship_app_student, idx_academic_app_student, idx_seats_room, idx_seat_assignments_student, idx_drafts_student_status, ux_academic_active_application, ux_active_seat, ux_active_student_seat, ux_one_prepared_draft` 존재; (d) 최소 참조 행(학기·학생 2명·강의·열람실·좌석)을 넣은 뒤 각각 `sqlite3.IntegrityError`: 없는 `student_id`로 수강 INSERT(US1-2), 같은 `(student_id, course_id)` 수강 2회, 같은 `(enrollment_id, session_date, session_no)` 출결 2회(US1-3), `application_type='LEAVE', leave_kind='GENERAL', requested_semesters=2`(US1-4), 같은 좌석 `released_at IS NULL` 2건·같은 학생 활성 좌석 2건(US1-5), 같은 학생 `status='PREPARED'` 초안 2건·같은 학생/대상학기 `PENDING` 학사 신청 2건(US1-6); (e) 테이블이 이미 있는 파일에 `create_schema` 재호출 시 오류이고 기존 행 유지
- [X] T006 [P] [US1] `tests/unit/test_db_session.py` 작성: (a) `make_engine(db_path)`의 서로 다른 두 연결에서 `PRAGMA foreign_keys` = 1; (b) 기본 `PRAGMA busy_timeout` = 5000, `busy_timeout_s=0.2`이면 200; (c) 엔진 X에서 `with engine.begin()` 안에 머무는 동안 `busy_timeout_s=0.2` 엔진 Y의 `engine.begin()` 진입이 `sqlalchemy.exc.OperationalError`("database is locked")로 실패하고, X 커밋 후 Y가 성공(쓰기 문장 없이도 시작 시점에 잠김 = `BEGIN IMMEDIATE`, US1-7); (d) `make_engine`만 호출하면 테이블이 생기지 않음

### Implementation for User Story 1

- [X] T007 [US1] `backend/db/schema.sql`: `docs/DB_SPEC.md` 4장 ```` ```sql ```` 블록(`PRAGMA foreign_keys = ON;`부터 `ux_one_prepared_draft` 인덱스까지)을 한 글자도 바꾸지 않고 복사한다. 이후 DDL 변경은 DB_SPEC을 먼저 고치고 다시 복사한다
- [X] T008 [US1] `backend/db/schema.py`: `SCHEMA_PATH`, `TABLE_NAMES`(DB_SPEC 2장 순서의 13개 튜플), `create_schema(db_path: Path) -> None` 구현 — 표준 `sqlite3`로 열어 사용자 테이블이 하나라도 있으면 `FileExistsError` 계열 오류, 없으면 `schema.sql`을 `executescript`로 실행 후 닫는다([db-module 계약](contracts/db-module.md))
- [X] T009 [P] [US1] `backend/db/session.py`: `DEFAULT_DB_PATH`(저장소 루트 `campus.db`, `Path(__file__)` 기준 계산), `make_engine(db_path=DEFAULT_DB_PATH, *, busy_timeout_s=5)` 구현 — DB_SPEC 4장 코드대로 `create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": busy_timeout_s})`, `connect` 이벤트에서 `dbapi_conn.isolation_level = None`과 `PRAGMA foreign_keys = ON`, `begin` 이벤트에서 `conn.exec_driver_sql("BEGIN IMMEDIATE")`
- [X] T010 [US1] `pytest tests/unit/test_db_schema.py tests/unit/test_db_session.py -q` 통과 확인

**Checkpoint**: US1 단독 완료 — 후속 S-* 개발자는 빈 스키마로 작업 가능 (SC-001)

---

## Phase 4: User Story 2 - 시나리오용 가상 데이터 채우기 (Priority: P1)

**Goal**: data-model 2장 값을 고정 데이터로 넣어 DB_SPEC 7장 시나리오 학생 A~N과 O가 바로 재현됨 (FR-007~016)

**Independent Test**: `build_database(db_path)` 후 조회만으로 수량·학기·장학금·학생 상태·좌석·운영일 확인

### Tests for User Story 2

- [X] T011 [P] [US2] `tests/integration/test_seed_contents.py` 작성(`build_database(db_path)` 1회 후 조회): (a) 행 수 정확히 학기 10, 학생 15, 강의 18, 수강 46, 장학금 16, 장학 신청 0, 학사 신청 7, 열람실 2, 좌석 24, 좌석 발급 1, 운영일 예외 9, 승인 초안 0, 출결 100~200 (SC-006); (b) 학기 10행이 `docs/DB_SPEC.md` 7장 "학기 시드 값" 표를 파싱해 `*`를 뗀 값(`start_date, end_date, leave_return_apply_start, leave_return_apply_end, quarter_line_date, grade_release_date`)과 일치, `term_id < '2026-1'`인 학기의 강의 0행 (US2-2, FR-009a); (c) 장학금 16행이 DB_SPEC 7장 "장학금 시드" 표의 id·`rule_id`·이름·방법·신청기간과 일치(`PORTAL (대행 안 함)`은 `PORTAL`), 전부 `target_term_id='2027-1'`·`basis_term_id='2026-2'`, `rule_id` 집합 = `policies/rules/scholarship.json`의 `scholarships[].rule_id` 집합 (US2-3, SC-002); (d) data-model 2.2 학생 매트릭스의 입학·최근 입학 학기, `admission_type`, `academic_status`, `registered_semesters`, `leave_semesters_used`, `consecutive_leave_semesters`, `income_bracket` 15명 전부 (US2-1); (e) `pending_grade_code`로 계산한 2026-2 예정 평점(A+=4.5…F=0.0, 학점 가중, 소수 셋째 자리 이하 절사)이 A 4.25(18학점)·B 1.40(15학점)·L 2.12(12학점)·O 1.16(9학점); (f) M: 2026-1 데이터베이스 `grade_code='F', gpa_excluded_reason='RETAKEN'`, 2026-2 데이터베이스 `is_retake=1, pending_grade_code='B+'`; 2026-1 수강은 전부 `FINALIZED`, 2026-2 수강은 전부 `ONGOING` + `pending_grade_code IS NOT NULL` (US2-5); (g) F의 인공지능개론-01 출결에 `ABSENT` 2·`LATE` 1·`EXCUSED` 1, `session_no=2` 행 존재, 5~8주차 중 7주차 날짜 행 없음; 2026-2에 `인공지능개론` 분반 01·02와 `인공지능프로그래밍` 존재 (US2-5); (h) `8층 제1열람실` 좌석 `193`이 `is_window=1, has_outlet=1, enabled=1`, `188`·`A12`가 `enabled=0`, E의 활성 발급이 `A03` (US2-6); (i) 운영일 예외가 `2026-12-14`~`2026-12-18` `OPEN_24H` 5행과 `2026-12-25`, `2027-01-01`, `2027-02-08`, `2027-02-09` `CLOSED` (US2-7); (j) data-model 2.6 학사 신청 7행(학생·대상 학기·유형·구분·상태·`applied_to_status_at`); (k) 기록 시각 컬럼(`applied_at`, `decided_at`, `applied_to_status_at`, `assigned_at`, `recorded_at`)이 NULL이 아니면 전부 `YYYY-MM-DD HH:MM:SS` 형식

### Implementation for User Story 2

- [X] T012 [US2] `backend/db/seed_data.py` 1/4 — 학기·학생: `TERMS`(DB_SPEC 7장 학기 표 10행, `*` 제거), `STUDENTS`(data-model 2.2 표 15행: `student_id` 1~15 = A~O, 가상 `student_no`·이름·학과, `admission_term_id`=`entry_term_id`=표의 입학 학기, J만 `admission_type='TRANSFER'`, `income_bracket`은 표 값 그대로 — H·J는 `None`). DDL 제약 인용: `consecutive_leave_semesters BETWEEN 0 AND 4`, `academic_status = 'ON_LEAVE' OR consecutive_leave_semesters = 0`
- [X] T013 [US2] `backend/db/seed_data.py` 2/4 — 강의·수강: `COURSES` 18행(2026-1 6개·2026-2 12개, 전부 `credits=3`; 2026-2에 `인공지능개론` 분반 `01`·`02`, `인공지능프로그래밍`; `데이터베이스`는 두 학기 모두), `ENROLLMENTS` 46행(data-model 2.2·2.3 배분: 2026-1 C 5·M 2·N 2 = `FINALIZED` + `grade_code`, C 평점 3.0 이상; 2026-2 37건 = `ONGOING`, `grade_code=None`, `pending_grade_code` 지정 — A `A+,A+,A+,A0,A0,A0`, B `C0,D+,D+,D0,D0`, L `C+,C0,C0,C0`, O `D+,D0,D0`, M 재수강 `B+`, 나머지 B0~A0). DDL 제약 인용: `(grade_status = 'ONGOING' AND grade_code IS NULL) OR (grade_status = 'FINALIZED' AND grade_code IS NOT NULL)`, `gpa_excluded_reason IS NULL OR grade_status = 'FINALIZED'`
- [X] T014 [US2] `backend/db/seed_data.py` 3/4 — 출결: 함수 `attendance_rows()`가 고정 규칙으로 행 목록을 만든다 — 2026-2 수강마다 강의별 고정 요일로 2026-09-07 주부터 1~4주차 1회씩 `PRESENT`(일부 고정 위치 `LATE`), F의 인공지능개론-01은 5·6·8주차 추가(7주차 없음) 중 `ABSENT` 2·`LATE` 1·`EXCUSED` 1, 한 날짜에 `session_no` 1·2. `recorded_at` = 수업일 + ` 12:00:00`. 난수·현재 시각 사용 금지, `attendance_id`는 1부터 순번
- [X] T015 [US2] `backend/db/seed_data.py` 4/4 — 나머지: `SCHOLARSHIPS` 16행(DB_SPEC 7장 장학금 표; PORTAL 4·5·9만 `application_start/end`), `ACADEMIC_APPLICATIONS` 7행(data-model 2.6, 전부 `requested_semesters=1`, `applied_at`·`decided_at` 고정), `STUDY_ROOMS` 2행·`STUDY_SEATS` 24행(data-model 2.7), `SEAT_ASSIGNMENTS` 1행(E → `A03`, `assigned_at='2026-11-16 00:30:00'`), `LIBRARY_OPERATION_DAYS` 9행(data-model 2.8). 설 연휴 날짜를 공휴일 공지로 확인한다 — 확인 결과 설날 2027-02-07(일), 평일 휴일은 2027-02-08(월)·2027-02-09(화, 대체공휴일)로 data-model 2.8과 T011 (i)를 고쳤다
- [X] T016 [US2] `backend/db/seed.py`: `seed(db_path, *, rules_path=RULES_PATH)`(이 단계에서는 삽입만: 표준 `sqlite3`로 열어 `PRAGMA foreign_keys=ON`, `BEGIN`, 테이블 의존 순서 학기→학생→강의→수강→출결→장학금→학사 신청→열람실→좌석→발급→운영일로 `executemany`, `COMMIT`; 예외 시 `ROLLBACK`)와 `build_database(db_path, *, rules_path=RULES_PATH)`(파일이 있으면 `FileExistsError`, 없으면 `create_schema` + `seed`). 모든 INSERT는 PK와 기록 시각을 명시한다
- [X] T017 [US2] `scripts/seed.py`: `python -m scripts.seed [--db PATH]` — `build_database` 호출, 성공 시 테이블별 행 수 출력·종료 코드 0, 파일이 이미 있으면 변경 없이 `python -m scripts.reset` 안내·종료 코드 2 ([CLI 계약](contracts/cli.md))
- [X] T018 [US2] `pytest tests/integration/test_seed_contents.py -q` 통과 확인

**Checkpoint**: US2 완료 — S-01~05가 시나리오 데이터로 테스트 가능 (SC-006)

---

## Phase 5: User Story 3 - 시드 정합성 검증으로 잘못된 시드 막기 (Priority: P1)

**Goal**: `rule_id` 불일치는 넣기 전에, 휴학생 반영 신청 누락은 커밋 전에 멈춤 (FR-017, FR-018)

**Independent Test**: 규칙 JSON 사본의 `rule_id` 하나 변경, 또는 K의 신청 1건 제거 상태로 시드 → 실패·행 0

### Tests for User Story 3

- [X] T019 [P] [US3] `tests/unit/test_seed_validation.py` 작성: (a) `scholarship.json`을 `tmp_path`로 복사해 `"SCH-LEESB"`를 `"SCH-LEESB-X"`로 바꾼 사본으로 `build_database(db_path, rules_path=사본)` → `SeedValidationError`, `missing_rule_ids == {"SCH-LEESB-X"}`(규칙에 있고 시드에 없음)·`extra_rule_ids == {"SCH-LEESB"}`, 모든 테이블 행 0 (US3-1); (b) 존재하지 않는 `rules_path` → `SeedValidationError`; (c) `monkeypatch`로 `seed_data.ACADEMIC_APPLICATIONS`에서 K(`student_id=11`)의 2026-2 신청을 뺀 목록 사용 → `SeedValidationError`, `students_without_leave_record == [11]`, 모든 테이블 행 0 (US3-2); (d) 정상 시드 후 `verify_leave_records(conn)`이 오류 없이 끝나고 C 1건·K 4건 (US3-3, SC-003); (e) `python -m scripts.seed --db <tmp>`를 `subprocess`로 (a) 조건에서 실행하면 종료 코드 1이고 출력에 `SCH-LEESB` 포함 — 사본 경로 주입이 어려우면 `scripts.seed.main(argv, rules_path=…)` 호출로 대신한다

### Implementation for User Story 3

- [X] T020 [US3] `backend/db/seed.py`에 `RULES_PATH`, `SeedValidationError`(속성 `missing_rule_ids: set[str]`, `extra_rule_ids: set[str]`, `students_without_leave_record: list[int]`, `__str__`이 차이 나열), `validate_rule_ids(rules_path=RULES_PATH)`(JSON 읽기 실패도 `SeedValidationError`), `verify_leave_records(conn)`(`academic_status='ON_LEAVE'` 학생마다 `application_type='LEAVE' AND status='APPROVED' AND applied_to_status_at IS NOT NULL` 건수 ≠ `consecutive_leave_semesters`이면 오류)를 추가하고, `seed()`를 `validate_rule_ids` → `BEGIN` → 삽입 → `verify_leave_records` → `COMMIT`(실패 시 `ROLLBACK` 후 재발생) 순서로 바꾼다. `build_database`는 시드 실패 시 만든 파일을 지운다
- [X] T021 [US3] `scripts/seed.py`: `SeedValidationError`는 메시지 출력 후 종료 코드 1, 그 외 예외는 원인 한 줄·종료 코드 2
- [X] T022 [US3] `pytest tests/unit/test_seed_validation.py tests/integration/test_seed_contents.py -q` 통과 확인 (SC-005)

**Checkpoint**: US3 완료 — 잘못된 시드가 성공으로 끝나지 않음

---

## Phase 6: User Story 4 - 리셋으로 항상 같은 시작 상태 만들기 (Priority: P1)

**Goal**: 임시 파일 생성·검증 후 교체, 반복 리셋 결과 바이트 수준 동일, `demo_date`·메모리·로그 미변경 (FR-019~021)

**Independent Test**: 리셋 → 덤프 → 데이터 변경 → 리셋 → 덤프, 두 덤프 비교

### Tests for User Story 4

- [X] T023 [P] [US4] `tests/integration/test_reset.py` 작성: (a) 파일이 없는 경로에 `reset_database(db_path)` 성공; (b) 리셋 → `dump_db` → 장학 신청 1건 INSERT·학생 C `academic_status`를 `'ENROLLED'`·`consecutive_leave_semesters=0`으로 UPDATE·`PREPARED` 초안 INSERT·E 좌석 `released_at` 채움 → 리셋 → `dump_db`가 첫 덤프와 완전히 같음(기록 시각 포함, US4-1·US4-2, SC-004); (c) 정상 DB가 있는 상태에서 `rule_id`를 바꾼 규칙 사본으로 `reset_database` → `SeedValidationError`, 기존 DB 덤프 불변, `<db>.tmp` 없음; (d) 리셋 전 `<db>-wal`·`<db>-shm`·`<db>-journal` 더미 파일을 만들어 두면 리셋 후 없어짐; (e) `sys.platform == "win32"`일 때만: 다른 `sqlite3` 연결로 DB를 연 채 리셋하면 오류이고 기존 DB 덤프 불변·임시 파일 없음; (f) `python -m scripts.reset --db <tmp>` 종료 코드 0과 테이블별 행 수 출력
- [X] T024 [P] [US4] `tests/integration/test_reset.py`에 범위 경계 테스트 추가: 리셋 전후로 `db_path`와 같은 디렉터리의 DB 관련 외 파일(예: 더미 `logs/agent-20261116.jsonl`, `.env`)이 그대로 남음 — 리셋이 DB 파일 외에는 건드리지 않음(FR-021)

### Implementation for User Story 4

- [X] T025 [US4] `backend/db/seed.py`에 `reset_database(db_path=DEFAULT_DB_PATH, *, rules_path=RULES_PATH)` 구현: `tmp = db_path.with_name(db_path.name + ".tmp")`가 있으면 삭제 → `build_database(tmp, rules_path=…)` → 성공 시 `db_path`와 `-wal`/`-shm`/`-journal` 부속 파일 삭제 후 `os.replace(tmp, db_path)`; 어느 단계든 예외면 `tmp`만 삭제하고 재발생. `demo_date`·대화 메모리·로그 관련 코드는 넣지 않는다 (research R-6)
- [X] T026 [US4] `scripts/reset.py`: `python -m scripts.reset [--db PATH]` — `reset_database` 호출, 성공 시 테이블별 행 수·종료 코드 0, `SeedValidationError` → 1, `PermissionError`(파일 잠김) → "서버를 먼저 종료하라" 안내·2, 그 외 → 2 ([CLI 계약](contracts/cli.md))
- [X] T027 [US4] `pytest tests/integration/test_reset.py -q` 통과 확인

**Checkpoint**: 모든 시나리오 완료

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T028 전체 `pytest -q` 실행 — 기존 A-04 테스트 포함 전부 통과, 새 테스트가 네트워크·GPT를 쓰지 않음
- [X] T029 [quickstart.md](quickstart.md) 2절 수동 확인: 저장소 루트에서 `python -m scripts.reset` 종료 코드 0, 이어서 `python -m scripts.seed`가 reset 안내, `git status --porcelain`에 `campus.db`가 나타나지 않음. 확인 후 루트의 `campus.db`는 남겨도 된다(Git 제외)
- [X] T030 [P] `specs/003-db-seed/spec.md` Status를 `Complete`로 바꾸고 `docs/backlog.md` B-01·B-02 행에 완료 날짜와 검증 근거(SC-001~006 통과 테스트 파일)를 한 줄로 기록한다

---

## Dependencies & Execution Order

### Phase Dependencies

- Setup(T001~T003) → Foundational(T004) → US1 → US2 → US3 → US4 → Polish
- US2는 US1의 `create_schema`가 필요하다. US3은 US2의 `seed`·`seed_data`를 고친다. US4는 US3의 검증이 있어야 "실패 시 기존 DB 유지"(T023 (c))를 확인할 수 있다.

### Within Each User Story

- 테스트 작업([P])을 먼저 작성해 실패를 확인한 뒤 구현한다.
- `backend/db/seed_data.py`(T012~T015)와 `backend/db/seed.py`(T016, T020, T025)는 같은 파일이므로 순서대로 한다.

### Parallel Opportunities

- T002·T003 병렬.
- US1: T005·T006(테스트) 병렬, 이어서 T007→T008과 T009 병렬.
- US2 테스트 T011은 T012~T015와 병렬 작성 가능(다른 파일).
- US3 테스트 T019, US4 테스트 T023·T024는 각 단계 구현과 병렬 작성 가능.
- T030은 T029와 병렬.

## Parallel Example: User Story 1

```text
Task: "T005 [US1] tests/unit/test_db_schema.py"
Task: "T006 [US1] tests/unit/test_db_session.py"
# 테스트 실패 확인 후
Task: "T007→T008 [US1] backend/db/schema.sql, schema.py"
Task: "T009 [US1] backend/db/session.py"
```

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1~2 완료 → 2. US1(T005~T010) → 3. 멈추고 검증: 빈 스키마와 엔진으로 S-01~05 개발 착수 가능.

### Incremental Delivery

1. US1 → S-* 개발 착수 가능(빈 DB)
2. US2 → 시나리오 데이터로 서비스 테스트 가능
3. US3 → 시드 오류가 조용히 통과하지 않음
4. US4 → 시연 전 리셋 반복 가능(4주차 완료 기준의 DB 부분)
