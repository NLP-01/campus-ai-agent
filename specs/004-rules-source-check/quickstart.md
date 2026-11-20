# Quickstart: B-03 규칙 근거 검증

## 전제

- 저장소 루트에서 실행
- Python: `C:\dev\campus-ai-agent\.venv\Scripts\python.exe` (bare `python` 사용 금지)
- 네트워크·GPT·DB 파일 불필요

## 1. 검증 테스트 실행

```bash
/c/dev/campus-ai-agent/.venv/Scripts/python.exe -m pytest tests/unit/test_rules_integrity.py -q
```

**기대**: 모두 통과. 검사 대상과 기대값은 [contracts/rules-validators.md](contracts/rules-validators.md)의 테스트 계약 표.

## 2. 데모 가정 값이 바뀌지 않았는지 확인

```bash
/c/dev/campus-ai-agent/.venv/Scripts/python.exe -m pytest tests/integration/test_seed_contents.py -q
```

```bash
git diff main -- policies/ backend/db/seed_data.py
```

**기대**: 테스트 통과(학기 시드 = DB_SPEC 7장 표). B-03 커밋이 `policies/`와 `seed_data.py`를 바꾸지 않는다. (`policies/` 새 버전 커밋 `ca3d66a`는 B-03 이전 작업이므로 diff에 보이는 것은 그 커밋뿐이어야 한다.)

## 3. 보고서 확인

`specs/004-rules-source-check/demo-assumptions.md`에 다음 3개가 현재 값·근거·사용 규칙과 함께 “팀 합의 대상”으로 있는지 본다.

| 항목 | 값 |
|---|---|
| 2026-1 휴·복학 정규 신청기간 | 2026-01-19 ~ 2026-01-30 |
| 2027-1 개강일 | 2027-03-02 |
| 2027-1 1/4선 | 2027-03-29 |

## 4. 전체 회귀

```bash
/c/dev/campus-ai-agent/.venv/Scripts/python.exe -m pytest -q
```

**기대**: 기존 283 통과·1 건너뜀에 B-03 테스트가 더해져 모두 통과.

## 5. (선택) 결함이 실제로 잡히는지 수동 확인

규칙 파일을 직접 고치지 말 것. 결함 주입은 테스트가 `tmp_path` 사본으로 수행한다(SC-002).
