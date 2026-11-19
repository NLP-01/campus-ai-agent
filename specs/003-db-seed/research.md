# Research: B-01·B-02 DB와 시드

Technical Context에 NEEDS CLARIFICATION은 없다. 아래는 설계 결정과, 시드 설계 중 발견한 문서 충돌(R-9)이다.

## R-1. DDL을 어디에 두고 어떻게 실행하는가

- **Decision**: `docs/DB_SPEC.md` 4장의 `sql` 코드 블록을 그대로 `backend/db/schema.sql`에 복사하고, 표준 `sqlite3`
  연결의 `executescript()`로 실행한다. 테스트가 DB_SPEC의 해당 코드 블록과 `schema.sql`의 내용이 같은지(공백 정규화 후) 비교한다.
- **Rationale**: DB_SPEC이 "새 SQLite DB에서 순서대로 실행할 수 있는" DDL을 이미 확정했고 문서가 코드보다 우선한다(헌장).
  ORM 모델로 다시 쓰면 부분 인덱스(`WHERE`)·`json_valid` CHECK·복합 CHECK를 옮기는 과정에서 어긋날 수 있다.
- **Alternatives**: SQLAlchemy ORM `DeclarativeBase` + `create_all` — 제약 재표현 비용과 드리프트 위험 때문에 제외.
  ORM이 필요하면 S-* 단계에서 기존 테이블을 대상으로 추가한다. Alembic 마이그레이션 — 리셋이 항상 재생성하므로 불필요.

## R-2. 엔진 설정 (`foreign_keys`, `BEGIN IMMEDIATE`, busy timeout)

- **Decision**: DB_SPEC 4장의 코드 그대로 `create_engine("sqlite:///<path>", connect_args={"check_same_thread": False, "timeout": 5})`,
  `connect` 이벤트에서 `isolation_level = None` + `PRAGMA foreign_keys = ON`, `begin` 이벤트에서 `BEGIN IMMEDIATE`.
  단일 엔진만 제공한다(읽기 전용 엔진 분리는 DB_SPEC이 선택 사항으로 둔 것이므로 필요할 때 S/G 단계에서 추가).
- **Rationale**: pysqlite는 기본적으로 BEGIN을 지연·생략하므로 드라이버 자동 트랜잭션을 꺼야 `BEGIN IMMEDIATE`가 의도대로 동작한다.
  `timeout=5`는 `sqlite3_busy_timeout(5000)`이 되어 `PRAGMA busy_timeout`으로 5000이 확인된다.
- **Verification**: 새 연결마다 `PRAGMA foreign_keys`=1, `PRAGMA busy_timeout`=5000. 두 연결에서 각각 트랜잭션을 시작하면
  두 번째가 첫 번째 커밋 전까지 `database is locked`(짧은 timeout을 준 테스트 엔진) 또는 대기한다 — 쓰기가 시작 시점에 직렬화됨.
- **Alternatives**: Python 3.12+ `autocommit` 속성 사용 — SQLAlchemy의 문서화된 레시피가 `isolation_level=None` 방식이므로 그대로 따른다.

## R-3. SQLAlchemy 버전

- **Decision**: `requirements.in`에 `SQLAlchemy>=2.0.44,<2.1`을 추가하고 `requirements.txt`를 pip-tools로 재생성한다.
  설치 후 Python 3.14 휠 설치와 `import sqlalchemy`가 되는지 첫 태스크에서 확인하고, 안 되면 2.1 계열로 올린다.
- **Rationale**: 2.0 계열이 DB_SPEC의 이벤트 레시피와 Core API를 그대로 지원한다. 기존 `requirements.in`의 상·하한 표기 방식과 맞춘다.
- **Alternatives**: 2.1 계열 — 최신이지만 이 기능이 쓰는 API에서 이점이 없다.

## R-4. 시드 데이터 표현과 결정성 (Q2: 기록 시각 고정)

- **Decision**: `backend/db/seed_data.py`에 모든 행을 리터럴 상수(튜플/딕셔너리)로 두고, 출결만 고정 규칙(날짜 목록 × 상태 패턴)으로
  생성한다. 난수·현재 시각·`CURRENT_TIMESTAMP` 기본값을 쓰지 않고 `applied_at`, `decided_at`, `applied_to_status_at`,
  `assigned_at`, `recorded_at`, `created_at`을 모두 명시한다. 형식은 SQLite `CURRENT_TIMESTAMP`와 같은 `YYYY-MM-DD HH:MM:SS`(UTC).
  모든 테이블의 PK도 명시한다(`scholarship_id` 1~16 = 규칙 JSON 순서).
- **Rationale**: SC-004(리셋 직후 모든 행·컬럼 동일)를 단순 덤프 비교로 검증할 수 있다.
- **Alternatives**: JSON/CSV 시드 파일 — 결정성은 같지만 별도 로더·스키마가 늘어난다. Faker 등 — 의존성 추가·비결정성으로 제외.

## R-5. 시드 검증 순서와 원자성

- **Decision**:
  1. 데이터를 넣기 전에 `policies/rules/scholarship.json`의 `scholarships[].rule_id` 집합과 `seed_data`의 장학금 `rule_id` 집합을 비교.
     다르면 `SeedValidationError(missing=…, extra=…)`로 즉시 중단(DB 미변경).
  2. 한 트랜잭션 안에서 모든 테이블에 넣는다.
  3. 커밋 전에 같은 트랜잭션에서 `ON_LEAVE` 학생마다 `application_type='LEAVE' AND status='APPROVED' AND applied_to_status_at IS NOT NULL`
     건수가 `consecutive_leave_semesters`와 같은지 확인. 아니면 롤백 후 `SeedValidationError(students=[…])`.
  4. 커밋.
- **Rationale**: FR-017(넣기 전 멈춤), FR-018, 엣지 케이스 "부분 데이터로 성공 보고 금지"를 모두 만족한다.
  검증 함수는 S-04 테스트에서도 재사용할 수 있게 연결을 인자로 받는 공개 함수로 둔다.
- **Alternatives**: 시드 후 별도 스크립트로 검증 — 실패해도 DB가 남아 시연에 쓰일 위험.

## R-6. 리셋 방식 (Q3: DB만)

- **Decision**: 대상 경로 옆 임시 파일(`<db>.tmp`)을 지우고 그 파일에 `create_schema` + `seed`를 수행한 뒤, 성공하면 기존 DB와
  `-wal`/`-shm`/`-journal` 부속 파일을 지우고 `os.replace(tmp, db)`로 교체한다. 실패하면 임시 파일만 지우고 기존 DB는 그대로 둔다.
  `demo_date`·대화 메모리·로그는 건드리지 않는다.
- **Rationale**: FR-019의 "삭제 후 재생성"과 결과가 같으면서, 시드 검증 실패 시 시연용 DB가 사라지는 일을 막는다.
  Windows에서 다른 프로세스가 DB를 열고 있으면 교체가 `PermissionError`로 실패하므로, 원인을 알려주는 오류로 종료한다(서버를 먼저 끄도록 안내).
- **Alternatives**: 기존 파일 삭제 → 바로 생성 — 실패 시 DB가 없는 상태가 남음. 테이블 `DELETE` 후 재시드 — 스키마 변경을 반영하지 못하고 PK 시퀀스가 남을 수 있음.

## R-7. CLI 형태

- **Decision**: `python -m scripts.seed [--db PATH]`(파일이 없을 때만 생성·시드, 있으면 거부하고 reset 안내),
  `python -m scripts.reset [--db PATH]`. 기본 경로는 저장소 루트 `campus.db`. 종료 코드 0=성공, 1=검증 실패, 2=그 외 오류.
- **Rationale**: SPEC 9장 디렉터리 권장과 기존 `scripts/*.py`(`python -m scripts.…`) 관례. 새 환경 변수를 만들지 않는다(문서에 없음).
- **Alternatives**: 환경 변수 `CAMPUS_DB_PATH` — 문서에 없는 설정이므로 추가하지 않음. 필요하면 P-03/서버 설정 단계에서 문서 갱신 후 추가.

## R-8. 학생 구성과 이전 학기 범위

- **Decision**: 시나리오 학생 A~N(14명) + 9학기 이상 저학점 신청 학생 O = 15명. 가장 이른 입학 학기는 O의 2022-2
  (2026-2가 9학기째). DB_SPEC 7장에 추가한 이전 학기 2022-2~2025-2와 일치한다. 학생별 값은 [data-model.md](data-model.md) 시드 매트릭스.
- **Rationale**: 학사경고 9학기 예외(`SKU-WARN-002`)를 보이려면 9학기째 학기에 10학점 미만 신청이 필요하다. 그 학기를 2026-2(진행, 예정 성적)로
  두면 이전 학기에 수강 기록을 넣지 않는다는 결정과 충돌하지 않는다. 성적발표일(2027-01-04) 이후 확정되어 "학사경고 아님"이 보인다.

## R-9. 문서 값과 시드 값의 충돌

시드를 구체화하면서 DB_SPEC 7장 값 중 3곳이 다른 문서 제약과 동시에 성립하지 않음을 확인했다. 헌장에 따라 구현 전에 DB_SPEC을 먼저 정합화한다.

**해결 (2026-11-19):** 사용자 승인으로 아래 제안 값을 DB_SPEC 7장 예시 시나리오 1·2·2-3에 반영했다.

| # | 문서 값 | 충돌 | 제안 |
|---|---|---|---|
| 1 | 학생 A: 2026-2 18학점·예정 평점 **4.20** | 성적 환산값이 0.5 단위이므로 18학점의 평점계는 0.5의 배수 → 평점 4.20(평점계 75.6)은 어떤 학점 조합으로도 불가. 가장 가까운 값은 4.19(절사, 75.5)·4.22(76.0) | 3학점 6과목 A+×3·A0×3 → **4.25**. 성적우수(15학점·3.0) 판정 결과는 같음 |
| 2 | 학생 L: 12학점·예정 평점 **2.1** | 같은 이유로 12학점 평점계 25.2 불가 | 3학점 4과목 C+·C0·C0·C0 → 2.125 → 절사 **2.12**. 면학A(12학점·1.6) 판정 결과는 같음 |
| 3 | 학생 M 시나리오 2-3: 현재 시점에 "평점은 재수강 성적으로 계산" | 재수강은 이전 성적보다 뒤 학기여야 함. 수강 기록은 2026-1·2026-2에만 있으므로(이전 학기 무기록 결정) 재수강은 2026-2(진행 중)일 수밖에 없고, 재수강 성적은 2027-01-04 이후 확정 | 이전 성적 2026-1 F(`RETAKEN`, N/A 표시), 재수강 2026-2(`is_retake=1`, 예정 성적 B+). 시나리오 2-3 문구에 "`demo_date` 2027-01-05 이후" 조건 추가 |

학생 B의 1.4는 3학점 5과목(C0·D+·D+·D0·D0 = 7.0/5)으로 정확히 만들 수 있어 충돌하지 않는다.
