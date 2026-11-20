# Implementation Plan: B-03 규칙 검토 확정 (규칙 근거 검증)

**Branch**: `004-rules-source-check` | **Date**: 2026-11-19 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-rules-source-check/spec.md`

## Summary

규칙 JSON 5종(`policies/rules/`)의 정합성을 GPT·DB 없이 자동 검증한다: (1) 모든 `source` 값이 `chunks.jsonl`의 `policy_id` 또는 `DEMO_ASSUMPTION`, (2) `rule_id` 전체 유일, (3) 장학금 `rule_id` 16개 = 시드 16개. 검사는 `backend/rules/validators.py`의 순수 함수로 두고 단위 테스트가 실제 파일과 결함을 주입한 사본 양쪽을 검사한다. 장학금 시드 비교는 B-02의 `validate_rule_ids()`를 재사용한다. 팀 합의가 필요한 데모 가정 값 3개는 값을 바꾸지 않고 `demo-assumptions.md`로 보고한다. 규칙 JSON·`chunks.jsonl`·`docs/`·헌장은 수정하지 않는다.

## Technical Context

**Language/Version**: Python 3.14 (`C:\dev\campus-ai-agent\.venv\Scripts\python.exe`)

**Primary Dependencies**: 표준 라이브러리(`json`, `pathlib`)만. 새 의존성 없음

**Storage**: 파일 — `policies/rules/*.json` 5종, `policies/chunks.jsonl`(244줄). DB 불필요

**Testing**: pytest (기존 `tests/unit/`)

**Target Platform**: 로컬 개발 환경(Windows/macOS/Linux)

**Project Type**: 웹 서비스 백엔드의 내부 검증 모듈 + 테스트

**Performance Goals**: 검증 테스트 전체 1초 내외(파일 6개, 수백 줄)

**Constraints**: 네트워크·GPT·DB 파일 없이 실행(헌장 VI), 규칙 JSON·chunks·docs·헌장 수정 금지, 데모 가정 값 변경 금지

**Scale/Scope**: 규칙 파일 5, `source` 79건, `rule_id` 47개, 장학금 16종, 정책 조각 244개

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 원칙 | 확인 | 판정 |
|---|---|---|
| I. 실행 우선 | S-03·S-04(실행 경로)의 선행 작업이며 검색 튜닝과 무관 | PASS |
| II. 승인 없이는 쓰지 않는다 | 쓰기 툴·업무 DB 변경 없음 | N/A |
| III. 판단은 코드가 | 규칙 `source` 연결을 코드로 검증. `eval` 미사용, 규칙 내용 불변 | PASS |
| IV. 근거는 내부 코퍼스에서만 | 허용 근거 = `chunks.jsonl` `policy_id` ∪ `DEMO_ASSUMPTION` | PASS |
| V. 시간은 demo_date | 날짜 판정 없음. 데모 가정 날짜는 보고만 | N/A |
| VI. GPT 없이 검증 | pytest만, “source가 chunks에 존재” 테스트를 직접 구현 | PASS |
| VII. 비밀과 가짜 데이터 | 비밀·DB 파일 생성 없음 | PASS |
| VIII. 단순하게 | 새 의존성·테이블·툴·엔드포인트 없음. `backend/rules/`는 SPEC 9장에 있는 디렉터리, 기존 `validate_rule_ids()` 재사용 | PASS |
| 기준 문서 우선 | `docs/`·헌장 미수정. 남은 문서 불일치 0건(spec 보고) | PASS |

**Post-design re-check (Phase 1 후)**: data-model·contract·quickstart 모두 위 판정을 바꾸지 않는다. 위반 없음 → Complexity Tracking 비움.

## Project Structure

### Documentation (this feature)

```text
specs/004-rules-source-check/
├── spec.md
├── plan.md               # 이 파일
├── research.md           # Phase 0
├── data-model.md         # Phase 1
├── quickstart.md         # Phase 1
├── contracts/
│   └── rules-validators.md   # Phase 1: backend/rules/validators.py 함수 계약
├── demo-assumptions.md   # 구현 단계 산출물 (FR-007, 팀 합의 대상 보고)
├── checklists/requirements.md
└── tasks.md              # Phase 2 ($speckit-tasks)
```

### Source Code (repository root)

```text
backend/
├── rules/
│   ├── __init__.py       # 신규 (빈 패키지)
│   └── validators.py     # 신규: source·rule_id 검사 순수 함수
└── db/
    └── seed.py           # 기존: validate_rule_ids() 재사용, 수정 없음

tests/
└── unit/
    └── test_rules_integrity.py   # 신규: 실제 파일 통과 + 결함 주입 사본 실패

policies/                 # 읽기 전용 (수정 금지)
├── chunks.jsonl
└── rules/{grade,leave,return,scholarship,seat}.json
```

**Structure Decision**: 기존 단일 백엔드 구조(`backend/`, `tests/unit/`)를 따른다. 검사 함수는 SPEC 9장의 `backend/rules/`(eligibility, validators)에 두어 이후 Rule Engine(S-03·S-04)이 로드 시 재사용할 수 있게 한다.

## Complexity Tracking

위반 없음.
