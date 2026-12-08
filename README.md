# 자연어 기반 학사 행정 AI 에이전트

가상 학사 데이터 위에서 성적·장학·휴·복학·열람실·출결 업무를 자연어로 조회하고, 승인 카드를 거쳐 신청까지 처리하는 로컬 데모 에이전트다 (NLP 기말 팀 프로젝트).

## 기준 문서

| 문서 | 내용 |
|---|---|
| `docs/SPEC.md` | 아키텍처, 디렉터리 구조(9장) |
| `docs/DB_SPEC.md` | DB 스키마, 시드, 상태 전이, 데모 시나리오 |
| `docs/API_SPEC.md` | REST API, 서비스 계약(4.0) |
| `docs/backlog.md` | 백로그, 선행 관계, `(완료)` 표시 |
| `AGENTS.md` | 작업 규칙(브랜치, 커밋, PR) |
| `.specify/memory/constitution.md` | 프로젝트 헌장 |

## 설치

Python 3.14와 Node.js 24(LTS)가 필요하다. 따로 적지 않은 명령은 저장소 루트에서 실행한다.

### 1. 저장소 받기

```bash
git clone <저장소 주소>
cd campus-ai-agent
```

### 2. 가상환경과 의존성

Windows (PowerShell):

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

macOS / Linux:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
```

이후 Python은 항상 `.venv`의 것을 쓴다. PATH의 `python`은 다른 버전일 수 있다.

### 3. 환경 설정 파일

Windows:

```powershell
Copy-Item .env.example .env
```

macOS / Linux:

```bash
cp .env.example .env
```

### 4. ChatGPT 로그인

각자 자기 ChatGPT 계정으로 로그인한다.

Windows:

```powershell
.\.venv\Scripts\python.exe -m scripts.chatgpt_login login
.\.venv\Scripts\python.exe -m scripts.chatgpt_login status
```

macOS / Linux:

```bash
.venv/bin/python -m scripts.chatgpt_login login
.venv/bin/python -m scripts.chatgpt_login status
```

`status` 출력의 상태가 `READY`인지 확인한다.

### 5. 테스트

Windows:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

macOS / Linux:

```bash
.venv/bin/python -m pytest -q
```

GPT 실호출 테스트는 기본 실행에 포함되지 않는다(각자 ChatGPT 사용량 차감).

### 6. 프론트엔드

`frontend/`는 React + Vite + TypeScript다. Node.js 24 LTS를 설치하고 버전을 확인한다(`frontend/.nvmrc`).

```bash
node --version
```

의존성 설치는 처음 한 번, `package.json`이 바뀌었을 때 다시 실행한다.

```bash
cd frontend
npm ci
```

개발 서버를 실행하고 `http://localhost:5173`을 연다. `/api` 요청은 FastAPI(`localhost:8000`)로 프록시된다(API_SPEC 10장).
실제 API를 쓰는 화면은 저장소 루트에서 백엔드 서버도 함께 띄운다.

```bash
.venv/bin/python -m uvicorn backend.main:app --reload   # Windows: .\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

DB 파일(`campus.db`)이 아직 없으면 Mock 승인 패널(로그인 화면의 `admin` 링크)에서 `.env`의 `ADMIN_TOKEN`을 입력하고 **전체 초기화**를 누르면 시드 데이터로 만들어진다.

```bash
npm run dev
```

빌드와 검사:

```bash
npm run build
npm run lint
```

빌드 결과물(`frontend/dist/`)과 `node_modules/`는 커밋하지 않는다.

## 작업 방식

브랜치, 선행 항목 확인, 커밋, PR 규칙은 `AGENTS.md`를 따른다.

## 주의

- `.env`와 ChatGPT 토큰 파일(`.local/`)은 공유하거나 커밋하지 않는다.
- DB 파일(`*.db`)과 `logs/`도 커밋하지 않는다.
- 프론트 빌드 결과물(`frontend/dist/`)과 `node_modules/`도 커밋하지 않는다.
