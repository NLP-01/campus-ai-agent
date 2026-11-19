# Quickstart: B-01·B-02 DB와 시드 검증

## 준비

```bash
C:/dev/campus-ai-agent/.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
```

SQLAlchemy가 `requirements.in`에 추가되고 `requirements.txt`가 재생성된 뒤 실행한다([research R-3](research.md#r-3-sqlalchemy-버전)).

## 1. 자동 검증 (GPT·네트워크 불필요)

```bash
C:/dev/campus-ai-agent/.venv/Scripts/python.exe -m pytest tests/unit/test_db_schema.py tests/unit/test_db_session.py tests/unit/test_seed_validation.py tests/integration -q
```

| 확인 | 기대 결과 | spec |
|---|---|---|
| 테이블 목록 | 정확히 13개, DB_SPEC 4장 DDL과 `schema.sql` 동일 | US1-1, SC-001 |
| 제약 위반 시도 (FK, 중복 수강·출결, 휴학 2학기, 활성 좌석 2건, `PREPARED` 2건, 활성 학사 신청 2건) | 모두 거부 | US1-2~6 |
| 연결 설정 | `foreign_keys=1`, `busy_timeout=5000`, 두 번째 쓰기 트랜잭션은 첫 커밋 전까지 시작 못 함 | US1-7 |
| 장학금 `rule_id` 집합 | 규칙 JSON 16개와 차이 0 | SC-002 |
| 휴학생 반영 신청 | C 1건, K 4건, 누락 0 | SC-003 |
| 어긋난 시드 2종 (`rule_id` 하나 변경, K 신청 1건 제거) | 둘 다 `SeedValidationError`, DB에 시드 행 없음 | SC-005 |
| 수량 | 학기 10, 학생 15, 강의 18, 수강 46, 출결 100~200, 장학금 16, 학사 신청 7, 열람실 2·좌석 24, 운영일 예외 9, 초안 0 | SC-006 |
| 리셋 2회 (사이에 데이터 변경) | 모든 테이블 덤프 동일 | SC-004 |

## 2. 수동 확인

```bash
C:/dev/campus-ai-agent/.venv/Scripts/python.exe -m scripts.reset
```

기대: 종료 코드 0, 테이블별 행 수 출력, 저장소 루트에 `campus.db` 생성(`git status`에 나타나지 않음).

```bash
C:/dev/campus-ai-agent/.venv/Scripts/python.exe -m scripts.seed
```

기대: `campus.db`가 이미 있으므로 변경 없이 reset 안내.

시드 실패 확인은 임시 사본으로만 한다: 규칙 JSON 사본의 `rule_id` 하나를 바꾼 뒤 `seed(..., rules_path=<사본>)`을 호출하는 테스트로 확인하며,
`policies/rules/scholarship.json` 원본은 수정하지 않는다.

## 3. 범위 밖 (이 기능에서 확인하지 않음)

`demo_date` 복원(P-03), 대화 메모리·로그 초기화(A-01·A-03), 평점·장학·휴학 판정(S-01~05), 승인 게이트(G).
