# 자연어 기반 학사 행정 AI 에이전트

> 학생이 한국어로 요청하면 GPT가 필요한 도구를 고르고, 백엔드가 규정 검색·자격 판정·승인 게이트를 거쳐 실제 학사 업무를 처리하는 AI 에이전트입니다.

<p>
  <img src="https://img.shields.io/badge/Python-3.14-3670A0?style=flat&logo=python&logoColor=ffdd54" alt="Python 3.14" />
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-19-20232A?style=flat&logo=react&logoColor=61DAFB" alt="React 19" />
  <img src="https://img.shields.io/badge/GPT-Responses%20API-412991?style=flat&logo=openai&logoColor=white" alt="GPT Responses API" />
  <img src="https://img.shields.io/badge/NLP-BM25%20%2B%20Embedding-FF9D00?style=flat&logo=huggingface&logoColor=white" alt="BM25 + Embedding" />
</p>

## 📋 프로젝트 소개

NLP 기말 팀 프로젝트입니다. 가상 대학교 포털에 **AI 학사 도우미**를 붙여, 학생이 메뉴를 찾아다니지 않고 대화만으로 학사 업무를 끝낼 수 있게 합니다.

- **GPT**는 요청을 이해하고 어떤 도구를 부를지 결정합니다. 도구를 직접 실행하거나 DB에 접근하지는 않습니다.
- **직접 구현한 NLP 검색 모듈**(BM25 + 문장 임베딩 + RRF)이 실제 학교 규정과 강의·장학금 같은 DB 개체를 찾아 GPT에 근거로 제공합니다.
- **Rule Engine**이 자격·기간·중복·정원을 결정적으로 판정합니다.
- DB를 바꾸는 작업은 **승인 게이트**를 거칩니다. 채팅창의 **[네] / [아니요] 버튼**으로만 승인되고, "응 해줘" 같은 채팅 문장으로는 실행되지 않습니다.

학생·강의·성적·신청·좌석 데이터는 모두 **가상(Mock) 데이터**입니다. 규정 코퍼스는 서경대학교 실제 규정 223개 조항과 학사 운영 안내 21개, 총 244개 조각입니다. 실제 학교 시스템과는 연동하지 않습니다.

## 🧑‍💻 Team

<table>
  <tr>
    <td align="center" width="160px">
      <a href="https://github.com/hwanhee123">
        <img src="https://github.com/hwanhee123.png" width="80" alt="hwanhee123" /><br />
        <strong>hwanhee123</strong><br />
        <img src="https://img.shields.io/badge/Backend-2E8B57?style=flat&amp;logoColor=white" alt="Backend" />
      </a>
    </td>
    <td align="center" width="160px">
      <a href="https://github.com/Firebear518">
        <img src="https://github.com/Firebear518.png" width="80" alt="Firebear518" /><br />
        <strong>Firebear518</strong><br />
        <img src="https://img.shields.io/badge/Agent%20Engine-6A5ACD?style=flat&amp;logoColor=white" alt="Agent Engine" />
      </a>
    </td>
    <td align="center" width="160px">
      <a href="https://github.com/ggj0228">
        <img src="https://github.com/ggj0228.png" width="80" alt="ggj0228" /><br />
        <strong>ggj0228</strong><br />
        <img src="https://img.shields.io/badge/NLP%20Engine-FF9D00?style=flat&amp;logoColor=white" alt="NLP Engine" />
      </a>
    </td>
    <td align="center" width="160px">
      <a href="https://github.com/endnjs09">
        <img src="https://github.com/endnjs09.png" width="80" alt="endnjs09" /><br />
        <strong>endnjs09</strong><br />
        <img src="https://img.shields.io/badge/Architecture%20%C2%B7%20FE-3178C6?style=flat&amp;logoColor=white" alt="Architecture · FE" />
      </a>
    </td>
  </tr>
</table>

| 이름 | 담당 영역 | 주요 작업 |
|---|---|---|
| 김환희 | 백엔드 업무 로직 및 규칙 엔진 구현 | 장학 · 휴복학 · 열람실 판정과 실행 |
| 박현준 | 에이전트 엔진 및 승인 게이트 구현 | 툴 연결, 승인 게이트, 채팅 API |
| 이우영 | NLP 엔진 (하이브리드 검색) 구현 | 학칙 RAG(하이브리드 검색), 개체 연결 |
| 채두원 | 프로젝트 기획 및 아키텍처 설계 · FE | 프로젝트 설계, LLM 어댑터, 툴 루프 |

## 🎯 제공 기능

| 업무 | 요청 예시 | 에이전트가 하는 일 |
|---|---|---|
| 성적 조회 | "지난 학기 평점하고 과목별 성적 보여줘" | 학기별 성적·평점·이수 학점 조회 |
| 장학금 자격 확인·신청 | "내가 받을 수 있는 장학금 확인해 줘" | 장학금 16종 자격 판정 → 포털 신청형은 승인 후 접수 |
| 휴학·복학 신청 | "다음 학기 휴학하고 싶어" | 학적·규정 검사(일반휴학·재휴학·복학) → 승인 후 접수 |
| 열람실 좌석 발급·반납 | "8층 도서관 창가 자리 신청해 줘" | 빈 좌석 탐색(창가·콘센트 조건) → 승인 후 발급·반납 |
| 강의·출결 조회 | "AI개론 이번 학기 결석 몇 번 했어?" | "AI개론" → 실제 강의 "인공지능개론"으로 의미 매칭 → 출결 조회 |
| 규정 안내 | "신입생 첫 학기에 휴학 가능해?" | 관련 조항 검색 후 규정 ID·조항을 인용해 설명 |

이 밖에 다음을 지원합니다.

- **범위 밖 요청:** 수강신청, 졸업요건 판정 같은 요청은 "지원 범위 밖"이라고 답하고 담당 부서를 안내합니다.
- **대신 신청할 수 없는 업무:** 서류 제출이 필요한 업무는 필요한 서류와 제출처를 안내합니다.

## 🧭 시스템 아키텍처

```mermaid
flowchart TD
    U[학생] --> F[포털 UI<br/>React · AI 도우미 채팅창 · 승인 카드]
    F <-->|REST /api| B[FastAPI<br/>세션 · API]
    B <--> O[Agent Orchestrator<br/>GPT ↔ Tool 호출 루프 · 최대 8회]
    O <--> G[GPT<br/>Responses API · Function Calling]
    O <--> T[Tool Registry<br/>툴 16개 · 입력 검증]

    T --> K[학칙 RAG<br/>BM25 + 임베딩 + RRF]
    T --> E[Entity Resolver<br/>강의명·장학금명 의미 매칭]
    T --> S[Business Services<br/>성적 · 장학 · 학적 · 좌석 · 출결]
    T -->|쓰기 툴| A[Approval Gate<br/>실행 보류 · 승인 카드 생성]

    K --> P[(규정 코퍼스<br/>policies/chunks.jsonl)]
    S <--> D[(SQLite Mock DB)]
    R[Rule Engine<br/>자격 · 기간 · 중복 · 정원] <--> D
    S --> R
    A --> R

    F -->|"[네] 클릭"| B
    B --> X[Action Executor<br/>재검사 → 실행 → DB 재조회 · 로그]
    X --> S
```

| 구성 요소 | 하는 일 | 하지 않는 일 |
|---|---|---|
| GPT | 요청 해석, 도구 선택·인자 생성, 자연어 응답 | 직접 SQL 실행, 자격 최종 판정, DB 수정 |
| Agent Orchestrator | GPT와 도구 실행을 반복, 호출 횟수 제한, 쓰기 요청 시 루프 일시 정지 | 자체적인 자연어 추론 |
| NLP 검색 | 규정 근거 검색, 모호한 강의명을 실제 `course_id` 후보로 연결 | 애매한 후보를 근거 없이 확정 |
| Rule Engine | DB 상태와 규칙 JSON으로 결정적 판정 | 자유 대화 |
| Approval Gate | 쓰기 요청을 보류하고 서버가 만든 승인 카드 표시 | 채팅 문장을 승인으로 인정 |

### 승인 게이트 흐름

1. **요청:** GPT가 `assign_seat` 같은 쓰기 도구를 요청합니다.
2. **보류:** 백엔드는 바로 실행하지 않습니다. 인자와 사전 자격을 검사하고 초안을 저장한 뒤 승인 카드를 띄웁니다.
3. **승인:** 학생이 **[네]**를 누르면 백엔드가 같은 트랜잭션 안에서 자격을 다시 검사합니다.
4. **실행·확인:** 실행 후 DB를 다시 조회해 결과를 확인하고, 그 결과를 GPT에 돌려줍니다.
5. **그 밖의 경우:**
   - 시간이 지나면 카드는 **만료**됩니다.
   - 학생이 새 메시지를 보내면 카드는 **새 요청으로 취소**됩니다.
   - 한 번에 하나의 쓰기 작업만 승인받습니다.

## 🧠 직접 구현한 NLP 요소

| 모듈 | 방법 | 위치 |
|---|---|---|
| 한국어 토큰화 | Kiwi 형태소 분석 | `backend/nlp/tokenizer.py` |
| 어휘 검색 | BM25 (`rank-bm25`) | `backend/nlp/bm25.py` |
| 의미 검색 | 문장 임베딩 `intfloat/multilingual-e5-small` + 코사인 유사도 | `backend/nlp/embedding.py` |
| 검색 결합 | RRF (Reciprocal Rank Fusion, k=60) | `backend/nlp/hybrid.py` |
| 학칙 RAG | 조항 단위 코퍼스 → 하이브리드 검색 → 규정 ID·조항과 함께 GPT에 전달 | `backend/nlp/corpus.py` |
| 개체 의미 검색 | 본인 수강 강의로 범위 제한 → 별칭·의미 매칭 → 1·2위 점수 차가 작으면 후보 목록 반환 | `backend/nlp/entity.py` |

의도 분류기 학습, 파인튜닝, 벡터 DB 서버, LangChain은 쓰지 않습니다. 데이터 규모가 작아 메모리 안의 NumPy 배열과 파일 캐시로 충분합니다.

## 🛠️ 기술 스택

| 영역 | 구성 |
|---|---|
| Language | Python 3.14, TypeScript |
| Backend · API | FastAPI, Uvicorn, 세션 쿠키 인증 (itsdangerous) |
| LLM | GPT — Responses API + Function Calling, ChatGPT 계정 로그인(OAuth PKCE) 또는 API 키 |
| NLP | Kiwi (kiwipiepy), rank-bm25, Sentence Transformers, PyTorch |
| Persistence | SQLite, SQLAlchemy |
| Frontend | React 19, React Router 7, Vite 8, oxlint |
| Verification | pytest (unit · contract · integration) |
| Logging | JSONL 파일 로그 (`logs/`) |

### Backend · Agent

![Python](https://img.shields.io/badge/Python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-D71F00?style=for-the-badge&logo=sqlalchemy&logoColor=white)
![OpenAI](https://img.shields.io/badge/GPT-412991?style=for-the-badge&logo=openai&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)

### NLP

![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?style=for-the-badge&logo=pytorch&logoColor=white)
![Sentence Transformers](https://img.shields.io/badge/Sentence%20Transformers-FF9D00?style=for-the-badge&logo=huggingface&logoColor=white)
![BM25](https://img.shields.io/badge/BM25-555555?style=for-the-badge)
![Kiwi](https://img.shields.io/badge/Kiwi-4CAF50?style=for-the-badge)

### Frontend

![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![Vite](https://img.shields.io/badge/Vite-646CFF?style=for-the-badge&logo=vite&logoColor=white)
![React Router](https://img.shields.io/badge/React%20Router-CA4245?style=for-the-badge&logo=reactrouter&logoColor=white)

## 📁 프로젝트 구조

```text
campus-ai-agent/
├── backend/
│   ├── main.py                 # FastAPI 앱, 라우터 연결
│   ├── api/                    # REST 라우터: demo · me · scholarships · study_rooms · chat · actions · admin
│   ├── agent/
│   │   ├── orchestrator.py     # GPT ↔ Tool 호출 루프, 승인 대기 시 일시 정지·재개
│   │   ├── tool_registry.py    # 툴 16개(읽기 11 · 쓰기 5) 스키마와 입력 검증
│   │   ├── approval_gate.py    # 쓰기 보류, 승인 카드, 확인·거절·만료
│   │   ├── system_prompt.py    # 지식·판정·실행 3단 원칙, 범위 밖 응답 규칙
│   │   ├── runtime_context.py  # 요청마다 붙이는 데모 날짜·학기 정보
│   │   ├── llm_client.py       # LLM 어댑터 (ChatGPT 플랜 / API 키)
│   │   └── chatgpt_auth.py     # ChatGPT 로그인·토큰 갱신
│   ├── nlp/                    # 토큰화, BM25, 임베딩, RRF, 학칙 검색, Entity Resolver
│   ├── rules/                  # Rule Engine: 성적 · 장학 · 휴복학 · 좌석 판정
│   ├── services/               # 업무 서비스: 성적 · 강의 · 출결 · 장학 · 신청 · 좌석 · 학기
│   └── db/                     # 스키마(13개 테이블), 세션, 가상 시드 데이터
├── frontend/src/
│   ├── pages/                  # 메뉴 화면(성적·출결·장학·휴복학·좌석), 로그인, Mock 승인 패널
│   ├── components/             # 포털 레이아웃, AI 도우미 채팅창, 승인 카드
│   ├── api/                    # /api 호출과 응답 타입
│   └── styles/
├── policies/
│   ├── sku_*.md                # 사람이 읽는 규정 원문
│   ├── chunks.jsonl            # 검색용 규정 조각 244개
│   └── rules/                  # 판정 규칙 JSON (성적 · 장학 · 휴학 · 복학 · 좌석)
├── scripts/                    # DB 시드·초기화, ChatGPT 로그인
├── tests/                      # unit · contract · integration 테스트
├── docs/                       # 설계 문서 (SPEC · DB_SPEC · API_SPEC · backlog)
├── .env.example
├── requirements.txt            # 실행 의존성 (requirements-dev.txt는 테스트 포함)
└── AGENTS.md                   # 팀 작업 규칙
```

## 🚀 설치 및 실행

### 사전 요구 사항

- **Python 3.14**
- **Node.js 24 LTS** (`frontend/.nvmrc`)
- **ChatGPT 계정**
  - 플랜 사용량으로 GPT를 호출합니다.
  - API 키 방식도 지원합니다. `.env`의 `LLM_BACKEND`를 `api_key`로 바꾸면 됩니다.
- **인터넷 연결**
  - GPT를 호출할 때 필요합니다.
  - 처음 실행할 때 임베딩 모델을 내려받을 때도 필요합니다.

아래 명령은 따로 적지 않으면 저장소 루트에서 실행합니다. Windows는 PowerShell 기준이고, macOS·Linux는 `.\.venv\Scripts\python.exe`를 `.venv/bin/python`으로 바꿔 실행합니다.

### 1. 저장소 받기

```powershell
git clone https://github.com/NLP-01/campus-ai-agent.git
cd campus-ai-agent
```

### 2. 가상환경과 Python 의존성

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

macOS·Linux는 `python3.14 -m venv .venv`로 가상환경을 만듭니다. 이후 Python은 항상 `.venv`의 것을 씁니다. PATH의 `python`은 다른 버전일 수 있습니다.

### 3. 환경 설정

```powershell
Copy-Item .env.example .env     # macOS·Linux: cp .env.example .env
```

`.env`에서 아래 두 값을 직접 채웁니다.

| 항목 | 설명 |
|---|---|
| `ADMIN_TOKEN` | Mock 승인 패널(`/admin`)에 입력할 관리자 토큰. 원하는 문자열 |
| `SESSION_SECRET` | 세션 쿠키 서명 키. 긴 무작위 문자열 |

무작위 문자열은 다음 명령으로 만들 수 있습니다.

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 4. ChatGPT 로그인

```powershell
.\.venv\Scripts\python.exe -m scripts.chatgpt_login login
.\.venv\Scripts\python.exe -m scripts.chatgpt_login status
```

브라우저에서 로그인한 뒤 `status`의 상태가 `READY`인지 확인합니다. 토큰은 `.local/`에 저장되며 공유하거나 커밋하지 않습니다.

로그인이 `READY`가 되지 않으면 PC 시계가 정확한지 먼저 확인하세요. Windows는 설정 → 시간 및 언어 → 지금 동기화에서 맞출 수 있습니다.

### 5. 데모 DB 만들기

```powershell
.\.venv\Scripts\python.exe -m scripts.reset
```

가상 학생 8명(A~H)과 강의·성적·장학·좌석 시드 데이터로 `campus.db`를 만듭니다. 시연 중에 바뀐 데이터를 처음 상태로 되돌릴 때도 같은 명령을 씁니다. 실행 전에 서버를 종료해야 합니다.

### 6. 백엔드 실행

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

### 7. 프론트엔드 실행

새 터미널에서 실행합니다.

```powershell
npm --prefix frontend ci         # 처음 한 번, package.json이 바뀌었을 때
npm --prefix frontend run dev
```

`http://localhost:5173`을 엽니다. `/api` 요청은 백엔드(`localhost:8000`)로 프록시됩니다.

### 8. 사용해 보기

1. 로그인 화면에서 시연할 가상 학생을 고릅니다.

   | 학생 | 시나리오 |
   |---|---|
   | A | 성적 우수 · 다음 학기 휴학 신청 |
   | B | 학사경고 예정 |
   | C | 휴학 중 · 복학 신청 |
   | D | 휴학 신청 접수 대기 중 |
   | E | 열람실 좌석 사용 중 |
   | F | 인공지능개론 출결 조회 |
   | G | 8층 창가 좌석 발급 |
   | H | 2026-2 신입생 |

2. 오른쪽 아래 **AI 도우미 버튼**을 눌러 채팅창을 엽니다. 예시 질문을 누르거나 직접 입력합니다.
3. 신청 요청에는 승인 카드가 나타납니다. **[네]**를 누르면 처리되고, 좌석·신청 내역 같은 메뉴 화면도 자동으로 갱신됩니다.
4. 로그인 화면의 `admin` 링크로 **Mock 승인 패널**을 엽니다. `.env`의 `ADMIN_TOKEN`을 입력하면 다음을 할 수 있습니다.
   - 지도교수·학과장을 대신해 휴·복학 신청 승인·반려
   - 데모 날짜 변경, 열람실 운영 상태 설정
   - 전체 초기화

## 🧪 테스트와 검증

```powershell
.\.venv\Scripts\python.exe -m pytest -q     # 백엔드 테스트 전체
npm --prefix frontend run build             # 타입 검사 + 빌드
npm --prefix frontend run lint              # oxlint
```

- **테스트 범위:**
  - 업무 서비스, Rule Engine 판정, 권한, 승인 게이트 상태 전이, 좌석 동시 발급
  - GPT ↔ Tool 루프, LLM 어댑터, ChatGPT 로그인, REST API
- **GPT 호출 방식:** 기본 테스트는 가짜 모델을 써서 GPT를 호출하지 않습니다. 실제 GPT 호출 점검(`scripts/smoke_llm_adapter.py`)은 사용량이 차감되므로 명시적으로 실행할 때만 동작합니다.
- **로그:** 테스트 로그는 임시 폴더에 기록되어, 시연용 `logs/`에 섞이지 않습니다.

## 🛡️ 설계 원칙과 데이터 안전

- **GPT는 실행 권한이 없습니다.**
  - GPT는 도구 호출을 *요청*만 합니다.
  - 등록된 16개 도구 외에는 실행되지 않습니다.
  - 학생 ID는 GPT가 아니라 서버 세션에서 정합니다.
- **판정은 코드가 합니다.**
  - 자격·기간·중복·정원·평점 계산은 Rule Engine과 DB 제약조건이 판정합니다.
  - 검색된 규정은 설명의 근거로만 씁니다.
- **근거를 밝힙니다.**
  - 규정을 인용할 때는 `policy_id`와 조항을 함께 제시합니다.
  - 근거를 찾지 못하면 추측하지 않고 담당 부서를 안내합니다.
- **완료 문구를 믿지 않습니다.** GPT의 "처리됐습니다"가 아니라 DB 재조회 결과로 성공을 확인합니다.
- **비밀값을 커밋하지 않습니다.**
  - `.env`, ChatGPT 토큰(`.local/`), DB 파일(`*.db`), `logs/`는 저장소에 올리지 않습니다.
  - 대화 기록은 서버 메모리에만 두고, 새 대화나 로그아웃 시 지웁니다.

## 📚 참고 문서

| 문서 | 내용 |
|---|---|
| [`docs/SPEC.md`](docs/SPEC.md) | 전체 아키텍처, NLP 설계, 업무 흐름, 승인 게이트 |
| [`docs/DB_SPEC.md`](docs/DB_SPEC.md) | DB 스키마(13개 테이블), 시드, 상태 전이, 데모 시나리오 |
| [`docs/API_SPEC.md`](docs/API_SPEC.md) | REST API, 채팅·승인 응답 형식, 서비스 계약 |
| [`docs/backlog.md`](docs/backlog.md) | 백로그와 진행 상황 |
| [`policies/README.md`](policies/README.md) | 규정 코퍼스 출처와 형식 |

## 🤝 기여 원칙

브랜치·선행 항목 확인·커밋·PR 규칙은 [`AGENTS.md`](AGENTS.md)를 따릅니다.

- `main`에 직접 커밋하지 않습니다.
- 모든 변경은 기능 브랜치에서 작업하고 PR로 올립니다.
- 설계와 다르게 구현해야 하면 먼저 `docs/`를 갱신하는 PR을 별도로 올립니다.
