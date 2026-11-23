# AGENTS.md — 작업 규칙

이 저장소에서 작업하는 모든 AI 코딩 에이전트와 팀원이 따르는 규칙이다.
프로젝트: 자연어 기반 학사 행정 AI 에이전트 (NLP 기말 팀 프로젝트)

---

## 1. 절대 규칙

- **main 브랜치에 직접 커밋하거나 push하지 않는다.** 모든 작업은 기능 브랜치에서 하고, main 머지는 저장소 관리자가 PR로만 한다.
- **에이전트는 PR을 머지하지 않는다.** 브랜치 push와 PR 생성까지만 한다.
- **비밀 정보를 커밋하지 않는다:** `.env`, `.local/`(ChatGPT 토큰), `*.db`, `logs/`. 커밋 전에 `git status`로 확인한다.
- **`docs/`는 수정하지 않는다.** 설계와 다르게 구현해야 하면 작업을 멈추고 사용자에게 보고한다. 문서 변경은 별도 PR로 사람이 한다.
  - 예외: `docs/backlog.md`에서 **자기가 작업한 백로그 항목의 `(완료)` 표시만** 추가할 수 있다(4장). 다른 내용은 수정하지 않는다.

---

## 2. 작업 시작 전

현재 브랜치를 먼저 확인한다.

```bash
git branch --show-current
```

**main이면 코드를 수정하기 전에 기능 브랜치를 만든다.**

```bash
git fetch origin
git switch main
git pull origin main
git switch -c <브랜치 이름>
```

### 브랜치 이름

```
<종류>/<백로그 ID>-<영어 키워드>
```

| 종류 | 용도 | 예 |
|---|---|---|
| `feat` | 백로그 기능 구현 | `feat/S-04-leave-return` |
| `fix` | 버그 수정 | `fix/S-05-seat-double-assign` |
| `test` | 테스트만 추가 | `test/T-01-seat-concurrency` |
| `chore` | 설정·의존성·정리 | `chore/pytest-config` |

- 백로그 ID는 `docs/backlog.md`의 ID를 쓴다. 여러 항목을 묶으면 `feat/S-01-S-02-grades-attendance`처럼 쓴다.
- 키워드는 영어 소문자 2~3단어를 하이픈으로 잇는다.
- 같은 백로그 항목의 브랜치가 이미 있는지 먼저 확인한다: `git branch -a | grep <백로그 ID>`. 이미 있으면 사용자에게 알리고 멈춘다.

---

## 3. 선행 항목 확인 (작업 시작 전 필수)

코드를 보고 선행 기능이 있는지 판단하지 않는다. **최신 main 백로그의 `(완료)` 표시만** 기준으로 삼는다.

```bash
git fetch origin
git show origin/main:docs/backlog.md
```

- 작업할 항목의 "선행" 열에 있는 **모든** 항목에 `**(완료)**` 표시가 있어야 시작한다.
- 하나라도 없으면 코드를 수정하지 않고, 표시가 없는 선행 항목 목록을 사용자에게 알린 뒤 멈춘다.
- 선행 열의 `S-*`는 S-01~S-05 전부, `S-03~05`는 S-03·S-04·S-05 전부를 뜻한다.
- 작업 브랜치의 로컬 `docs/backlog.md`가 아니라 반드시 `origin/main`의 것을 본다. 아직 머지되지 않은 PR의 `(완료)`는 완료로 보지 않는다.

---

## 4. 작업 중

- **백로그 범위만 구현한다.** 다른 항목의 기능을 미리 만들지 않는다.
- **공유 파일은 최소한만 고친다:** `requirements*.txt`, `backend/main.py`, `tests/conftest.py`, `backend/services/contracts.py`. 필요한 줄만 추가하고 기존 줄은 지우거나 재배치하지 않는다. `backend/services/contracts.py`는 수정 전에 사용자에게 묻는다.
- **코드 위치는 `docs/SPEC.md` 9장을 따른다.** 9장에 없는 위치가 필요하면 먼저 묻는다.
- **설계 기준 문서:** `docs/SPEC.md`(아키텍처), `docs/DB_SPEC.md`, `docs/API_SPEC.md`, `docs/backlog.md`, `policies/`. 문서에 없는 테이블, 툴, 엔드포인트, 의존성은 추가하지 않고 사용자에게 먼저 묻는다.
- **Python은 항상 저장소의 `.venv`를 쓴다.** 이 문서의 `<PY>`는 8장의 경로다. PATH의 `python`은 다른 버전일 수 있으므로 쓰지 않는다.
- **테스트:** pytest 실행 시 `cache_dir`나 `--basetemp`를 따로 지정하지 않는다. GPT 실호출 테스트는 사용자가 요청할 때만 실행한다(각자 ChatGPT Plus 사용량 차감).

---

## 5. 작업 완료 후

### (완료) 표시 규칙

아래 두 조건을 **모두** 만족할 때만 `docs/backlog.md`의 해당 항목 설명 맨 앞에 `**(완료)**`를 붙인다.

1. 백로그 항목에 적힌 내용을 **전부** 구현했다.
2. `<PY> -m pytest -q`가 **전부** 통과한다.

```
| S-04 | **(완료)** 일반휴학·재휴학·복학 자격 검사 ... | P0 | 1 | B-01, B-03 |
```

- 일부만 구현했으면 표시하지 않고, PR 본문의 "설계와 다른 점 / 확인 필요"에 남은 부분을 적는다.
- 표시는 PR과 함께 올라가고, PR이 main에 머지되는 순간 다른 작업의 선행 조건으로 인정된다.
- 다른 항목의 표시는 추가하거나 지우지 않는다.

### 커밋과 push

```bash
<PY> -m pytest -q                    # 전부 통과해야 한다
git add -A
git status                          # 비밀 파일·캐시 폴더가 없는지 확인
git commit -m "<종류>(<백로그 ID>): <한 줄 요약>"
git fetch origin
git rebase origin/main              # 충돌 시 해결 후 git rebase --continue
<PY> -m pytest -q                    # rebase 후 다시 확인
git push -u origin <브랜치 이름>
```

커밋 메시지 예: `feat(S-04): 일반휴학·재휴학·복학 자격 검사와 신청`

### PR 만들기

`gh` CLI가 있으면:

```bash
gh pr create --base main --title "<종류>(<백로그 ID>): <요약>" --body "<아래 템플릿>"
```

없으면 push 결과에 나오는 GitHub 링크로 PR을 만들라고 사용자에게 안내한다.

**PR 본문 템플릿**

```
## 백로그
- <백로그 ID>: <항목 이름>

## 변경 내용
- 

## 테스트
- <PY> -m pytest -q 결과: 

## 백로그 (완료) 표시
- 했음 / 안 했음(이유: )

## 설계와 다른 점 / 확인 필요
- 없음
```

---

## 6. 에이전트가 git 명령을 실행할 수 없을 때

샌드박스나 권한 문제로 브랜치 생성·커밋·push를 할 수 없으면, 코드를 수정하지 말고 사용자에게 아래 명령을 그대로 안내한 뒤 멈춘다.

```bash
# 선행 항목 확인
git fetch origin
git show origin/main:docs/backlog.md

# 작업 시작
git fetch origin
git switch main
git pull origin main
git switch -c <브랜치 이름>

# 작업 완료
<PY> -m pytest -q
git add -A
git status
git commit -m "<종류>(<백로그 ID>): <요약>"
git fetch origin
git rebase origin/main
git push -u origin <브랜치 이름>
```

---

## 7. 원격 저장소가 없을 때 (임시 규칙)

`git remote -v` 결과가 비어 있으면 원격이 아직 연결되지 않은 것이다. 이때는 아래처럼 대신한다.

| 원래 규칙 | 대신 하는 것 |
|---|---|
| `git fetch origin`, `git pull origin main` | 생략 |
| `git show origin/main:docs/backlog.md` (선행 확인) | `git show main:docs/backlog.md` |
| `git rebase origin/main` | `git rebase main` |
| `git push`, PR 생성 | 생략. 대신 PR 본문 템플릿 내용을 **작업 완료 보고**로 사용자에게 출력한다 |
| 머지 | 에이전트는 하지 않는다. 사용자가 로컬에서 `git merge --no-ff`로 한다 |

- 커밋은 기능 브랜치에만 한다. main에 직접 커밋하지 않는 규칙은 그대로다.
- 원격이 연결되면 이 장은 적용하지 않는다.

---

## 8. 환경

- Python 3.14, 가상환경은 저장소 루트의 `.venv`
- `<PY>` = Windows: `.\.venv\Scripts\python.exe` / macOS·Linux: `.venv/bin/python`
- `.env`는 `.env.example`을 복사해서 각자 만든다
- ChatGPT 로그인은 각자 자기 계정으로: `<PY> -m scripts.chatgpt_login login`
- 토큰 파일(`.local/`)은 절대 공유하거나 커밋하지 않는다
- 처음 설치 순서는 `README.md`를 따른다.
