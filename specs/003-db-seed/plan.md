# Implementation Plan: B-01·B-02 DB와 시드

**Branch**: `003-db-seed` | **Date**: 2026-11-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-db-seed/spec.md`

## Summary

`docs/DB_SPEC.md` 4장 DDL을 그대로 옮긴 스키마 파일로 13개 테이블을 만들고, SQLAlchemy 엔진을
연결마다 `foreign_keys=ON`, 드라이버 자동 BEGIN 비활성화 + `BEGIN IMMEDIATE`, busy timeout 5초로 설정한다.
시드는 고정 값(기록 시각 포함)만 쓰는 결정적 데이터 모듈과, 넣기 전 `rule_id` 집합 검사·넣은 뒤 휴학생 반영 신청
검사를 한 트랜잭션 안에서 수행하는 로더로 구성한다. 리셋은 임시 파일에 생성·시드한 뒤 기존 파일을 교체해,
실패 시 기존 DB를 망가뜨리지 않고 성공 시 항상 같은 바이트 단위 데이터 상태를 만든다. `demo_date`·대화 메모리·로그는
건드리지 않는다(P-03, A-01, A-03).

## Technical Context

**Language/Version**: Python 3.14.3 (`C:\dev\campus-ai-agent\.venv`), 기존 기능과 같은 가상환경.

**Primary Dependencies**: SQLAlchemy 2.0 계열(신규, `requirements.in`에 추가 — 헌장 VIII·DB_SPEC에 이미 명시된 기술).
표준 `sqlite3`(SQLite 3.50.4, JSON1 `json_valid` 사용 가능 확인), `json`, `pathlib`, `argparse`.

**Storage**: SQLite 단일 파일. 기본 경로는 저장소 루트 `campus.db`(DB_SPEC 4장 예시, `.gitignore`의 `*.db`로 제외).
테스트는 `tmp_path`의 파일을 쓴다.

**Testing**: pytest 9 (기존 `tests/` 구조: `unit/`, `contract/`, 신규 `integration/`). GPT·네트워크 불필요(헌장 VI).
기존 `tests/conftest.py`의 네트워크 차단 fixture를 그대로 적용받는다.

**Target Platform**: Windows 로컬 데모, 단일 프로세스. 리셋은 서버가 DB 파일을 열고 있지 않을 때 실행한다.

**Project Type**: 백엔드 Python 라이브러리(`backend/db/`) + CLI 스크립트 2개(`scripts/seed.py`, `scripts/reset.py`).
REST 엔드포인트(`/api/admin/reset`)는 P-03 범위로 만들지 않는다.

**Performance Goals**: 리셋 1회가 로컬에서 수 초 안에 끝난다(행 수 수백 건 규모). 별도 성능 목표 없음.

**Constraints**: DDL은 DB_SPEC 4장과 한 글자도 다르지 않아야 함(드리프트 테스트). 시드 데이터에 현재 시각·난수 사용 금지.
시드 실패 시 부분 데이터가 남지 않음. 이전 학기(2022-2~2025-2)에는 강의·수강·성적·출결 행 없음.

**Scale/Scope**: 학기 10개(2022-2~2027-1), 학생 15명, 강의 15~20, 수강 40~60, 출결 100~200, 장학금 16, 학사 신청 5~10,
열람실 2·좌석 20~30, 운영일 예외 5~10, 승인 초안 0.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 원칙 | 이 기능에서의 적용 | 연구 전 | 설계 후 |
|---|---|---|---|
| I 실행 우선 | 모든 실행 경로(S-03~05, G)의 선행 구조와 시나리오 데이터 | PASS | PASS |
| II 승인 없이는 쓰지 않는다 | `action_drafts`·부분 유일 인덱스(학생당 `PREPARED` 1개, 활성 좌석) 구조 제공. 시드는 초안을 만들지 않음. 쓰기 경로는 G 범위 | PASS | PASS |
| III 판단은 코드가 | 장학 자격 조건을 DB에 두지 않고 `rule_id`만 시드, 규칙 JSON과 집합 일치 검사 | PASS | PASS |
| IV 내부 코퍼스 | 해당 없음(검색·RAG 없음) | N/A | N/A |
| V demo_date | 시드 기록 시각 고정, 업무 판단 값은 학기 일정으로만 제공. 리셋은 DB만 복원하고 `demo_date` 복원은 P-03으로 분리(사용자 결정, backlog 반영) | PASS | PASS |
| VI GPT 없이 검증 | 스키마·제약·시드 검증·리셋 재현성 전부 pytest | PASS | PASS |
| VII 비밀과 가짜 데이터 | 학생·성적·신청 전부 가상 값, DB 파일 Git 제외(`*.db`, `*.tmp`) | PASS | PASS |
| VIII 단순하게 | 새 테이블 없음(13개), 의존성은 문서에 명시된 SQLAlchemy만 추가, ORM 모델은 만들지 않고 DDL 파일 + Core 엔진 | PASS | PASS |

**문서 정합화 (설계 후 발견, 해결됨)**: 시드 설계 중 DB_SPEC 7장 시나리오 값 3곳이 문서 제약과 동시에 만족될 수 없음을 확인했다
([research.md R-9](research.md#r-9-문서-값과-시드-값의-충돌)). 2026-11-19 사용자 승인으로 DB_SPEC 7장(시나리오 1·2·2-3)을
먼저 고쳤고, 이 계획과 data-model은 고친 문서 값과 일치한다. 남은 게이트 위반 없음.

## Project Structure

### Documentation (this feature)

```text
specs/003-db-seed/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── db-module.md        # backend.db 공개 함수·예외 계약
│   └── cli.md              # scripts.seed / scripts.reset 명령 계약
├── checklists/requirements.md
└── tasks.md                # speckit-tasks 단계에서 생성 (이번 명령에서 만들지 않음)
```

### Source Code (repository root)

```text
backend/db/
├── __init__.py
├── schema.sql          # DB_SPEC 4장 DDL 원문 그대로 (13 테이블 + 인덱스)
├── schema.py           # create_schema(): schema.sql 실행
├── session.py          # make_engine(): foreign_keys·BEGIN IMMEDIATE·busy timeout 5초
├── seed_data.py        # 고정 시드 데이터(학기·학생·강의·수강·출결 생성 규칙·장학금·신청·좌석·운영일)
└── seed.py             # validate_rule_ids(), seed(), verify_leave_records(), SeedValidationError

scripts/
├── seed.py             # python -m scripts.seed [--db PATH]
└── reset.py            # python -m scripts.reset [--db PATH]

tests/
├── unit/
│   ├── test_db_schema.py         # 13 테이블, DDL 드리프트, 제약 위반 시도
│   ├── test_db_session.py        # foreign_keys, BEGIN IMMEDIATE, busy_timeout
│   └── test_seed_validation.py   # rule_id 불일치·휴학생 반영 신청 누락 실패
└── integration/
    ├── test_seed_contents.py     # 수량·학기 값·장학금 16종·시나리오 학생 상태
    └── test_reset.py             # 리셋 반복 동일성, 실패 시 기존 파일 보존

requirements.in / requirements.txt   # SQLAlchemy 추가, requirements.txt 재생성
```

**Structure Decision**: `docs/SPEC.md` 9장 권장 디렉터리(`backend/db/`: models·session·seed, `scripts/seed.py`·`reset.py`)를
따른다. "models"는 ORM 대신 DDL 원문 파일(`schema.sql`)로 둔다(R-1). 테스트는 기존 `tests/unit`·`tests/contract` 구조에
`tests/integration`을 더한다.

## Complexity Tracking

위반 없음.
