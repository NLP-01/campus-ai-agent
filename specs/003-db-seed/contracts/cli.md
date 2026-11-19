# Contract: 시드·리셋 명령

저장소 루트에서 `C:\dev\campus-ai-agent\.venv\Scripts\python.exe`로 실행한다.

## `python -m scripts.seed [--db PATH]`

- `PATH` 기본값: 저장소 루트 `campus.db`.
- 파일이 없으면 13개 테이블 생성 + 시드 + 검증 후 요약(테이블별 행 수)을 출력한다.
- 파일이 이미 있으면 아무것도 바꾸지 않고 `scripts.reset`을 쓰라고 안내한다.

## `python -m scripts.reset [--db PATH]`

- 임시 파일에 새로 만들고 검증을 통과하면 기존 DB를 교체한다. 요약(테이블별 행 수)을 출력한다.
- `demo_date`, 대화 메모리, 로그는 바꾸지 않는다(P-03, A-01, A-03 범위).
- 다른 프로세스가 DB를 열고 있어 교체할 수 없으면 기존 DB를 유지하고 서버를 먼저 종료하라고 안내한다.

## 종료 코드

| 코드 | 의미 | 출력 |
|---|---|---|
| 0 | 성공 | 테이블별 행 수 |
| 1 | 시드 검증 실패 (`SeedValidationError`) | 빠지거나 남는 `rule_id`, 반영 신청이 없는 학생 ID |
| 2 | 그 외 오류 (파일 존재, 파일 잠김, 규칙 JSON 읽기 실패 아닌 I/O 등) | 원인 한 줄 |

규칙 JSON을 읽을 수 없는 경우는 검증 실패(1)로 본다(spec 엣지 케이스).
