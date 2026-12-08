# 자연어 기반 학사 행정 AI 에이전트 — 최종 시스템 아키텍처

> **문서 유형:** NLP 기말 팀 프로젝트 설계안  
> **버전:** v3.10 — GPT + 직접 구현한 NLP 검색 + 승인 게이트(Approval Gate)  
> **수정일:** 2026-11-23  
> **관련 설계:** `DB_SPEC.md` (DB v1.7, 13개 테이블) · `API_SPEC.md` (REST API v1.12)  
> **실행 환경:** 로컬 웹 애플리케이션 + GPT API(인터넷 필요)  
> **데이터 범위:** 학생·강의·성적·신청·좌석은 가상(Mock) 데이터. RAG 코퍼스는 **서경대 규정 223개 조항**(학칙은 2026학년도 요람, 시험·성적·휴·복학·장학금 지급·수강신청 세칙·학사경고·수업 운영·학술정보관 규정은 2024. 9. 1. 규정집, 재입학 세칙은 요람) + **학사 운영 안내 21개**(휴·복학·성적·장학·출결·열람실 FAQ·공지·학사일정) = 총 244개(`policies/chunks.jsonl`)  
> **v3.10 변경:** 9장 디렉터리를 실제 저장소 구조로 다시 작성(예정 파일 표시, `backend/actions`·`admin`·`policies` 삭제, 프론트 소스 공유), 참조 파일명 정리(8.2 → `API_SPEC.md`), 관련 설계 버전 갱신.  
> **v3.9 변경:** A-04·A-04b 교차 검증 반영 — `parallel_tool_calls:false` 전송 계약, `output_item.done` 원형 보존과 `response.completed` 완료 확인의 역할 분리, 승인된 SC-001과 별도 암호화 왕복 진단의 완료 근거, API 키 실호출·원격 확인 제외 범위 명시(2.1, 6.5).  
> **v3.8 변경:** 교차 검증 반영 — 요청마다 `instructions`에 데모 날짜·학기 컨텍스트 주입(1.4), 추론 항목(`reasoning.encrypted_content`) 보관·재전송과 `response.completed` 기준 결과 수집(2.1, 6.5), 한 응답의 여러 툴 호출 처리 순서(6.3), 장학 판정 `PENDING_GRADES`·정규학기 8학기 공통 조건·`target_semester_no`·신입생·복학 예정자 처리(5.2), 재휴학 신청기간을 정규 기간으로 제한(5.3), 열람실 휴관일·시험기간 24시간 개방(5.4, `library_operation_days`), 판정 범위(현재 카운터 기준) 명시(1.4)  
> **v3.7 변경:** 장학 판정의 확인 불가 조건을 `extra_requirements`(본인 증빙)와 `selection`(학교 선발)로 분리, 요약 제외 표시와 일괄 판정 답변 형식 추가  
> **v3.6 변경:** `check_scholarship_eligibility`의 `scholarship_id`를 선택 인자로 바꿔 전체 일괄 판정 지원  
> **v3.5 변경:** LLM 연결을 어댑터로 분리(ChatGPT 플랜 사용량 / API 키 전환), 플랜 사용 시 제약(`instructions`, `store:false`, 스트리밍, `previous_response_id` 미사용) 반영, 대화 기록 메모리 보관 정책 명시  
> **v3.4 변경:** 지식·판정·실행 3단 원칙과 도메인 범위표(1.4), 범위 밖 응답 정책 추가. 코퍼스에 수강신청 세칙·학사경고 규정·수업 운영 규정·학술정보관 규정·재입학 세칙과 성적·장학·출결 운영 안내 추가(총 243개). 장학 시나리오를 신청형(면학A)으로 교체, 장학 판정 15종, 평점 절사·학사경고 예외, 좌석 이용 자격·운영시간 반영  
> **v3.3 변경:** 학칙을 2026학년도 요람 기준으로 교체(졸업학점·전공이수학점 등 개정 반영, 삭제 조항 3개 제외). 휴·복학·성적 관련 조항은 변경 없음. 학기 시드 값이 요람 학사일정과 일치함을 확인  
> **v3.2 변경:** 학교 FAQ·공지·2026 학사일정 반영 — 재휴학 신청 지원, 신청 기간·1/4선을 학사일정 값으로, 편입·재입학 학기 휴학 불가, 승인 주체를 지도교수·학과장(Mock)으로 표기, 휴학 승인 카드 경고 문구, `SKU-FAQ-*` 운영 안내 코퍼스 추가  
> **v3.1 변경:** 가상 학칙 → 실제 규정 코퍼스로 전환, 규칙 JSON 5종(`policies/rules/`)과 근거 조항 연결, 휴·복학 신청 범위를 일반휴학·복학으로 확정  
> **v3 변경 요약**
> - 프로젝트 목표를 **완성된 에이전트 구축**으로 명확히 함. 성능 비교 실험(구 10장)과 연구 질문을 삭제.
> - 쓰기 작업 승인을 **권한 요청형 승인 게이트**로 변경: GPT가 쓰기 Tool을 호출하면 실행을 보류하고, 채팅 안의 **[네] / [아니요] 버튼**으로만 승인받는다. 채팅 텍스트("응 해줘")로는 승인되지 않는다.
> - `prepare_*` Tool을 없애고 **승인 필요 쓰기 Tool**(`apply_*`, `assign_seat`, `release_seat`, `cancel_application`)로 교체.
> - 좌석 반납·신청 취소 Tool, Mock 관리자 승인·학기 전환·데모 리셋 경로를 추가.
> - DB 설계안과의 불일치(테이블 수, 휴학 학적 반영 시점, Tool 이름, 출결 Tool 인자, 감사 로그)를 정리.

---

## 1. 프로젝트 정의와 범위

### 1.1 목표

학생의 한국어 자연어 요청을 **GPT가 이해하고 필요한 Tool 호출을 결정**하면, 우리가 구현한 **Agent Engine**이 허용된 백엔드 도구를 실행하여 학사 정보를 조회하고, 자격을 검증하고, 신청·좌석 발급 등 실제 **Mock DB 상태를 변경**한다.

**프로젝트의 목표는 5개 업무를 끝까지 수행하는 완성된 에이전트**다. 성능 비교 실험은 범위에 포함하지 않는다.

**NLP 기술 요소**는 GPT가 수행하는 일반 언어 이해를 중복 구현하는 것이 아니라, **학교별 외부 지식(학칙)과 DB 개체(강의·장학금)를 정확히 찾아 GPT의 판단과 실행에 연결하는 검색 모듈**을 직접 구현하는 데 있다.

학교 포털 UI는 기능 시연에 필요한 필수 부분만 구현한다. 실제 학교 포털 API 연동이나 실서비스 배포는 목적이 아니다.

### 1.2 MVP 필수 업무 5개

| 번호 | 기능 | 학생의 자연어 요청 예시 | 결과 |
|---|---|---|---|
| 1 | 성적 조회·확인 | “지난 학기 평점하고 과목별 성적 보여줘.” | 성적·평점·이수 학점 조회 |
| 2 | 장학금 자격 확인·신청 | “내 성적으로 신청할 수 있는 장학금 확인하고 신청해 줘.” | 적격성 검사 → 신청 초안 → 확인 후 접수 |
| 3 | 휴학·복학 자격 확인·신청 | “이번 학기 휴학하고 싶은데 신청해 줘.” / “군대 가는데 휴학 어떻게 해?” | 학적·규정 검사 → 신청 초안 → 확인 후 접수 |
| 4 | 열람실 좌석 발급·반납 | “8층 도서관 창가 자리 신청해 줘.” / “자리 반납해 줘.” | 빈 좌석 탐색 → 버튼 승인 후 발급·반납 |
| 5 | 강의·출결 조회 | “AI개론 강의 이번 학기 결석 몇 번 했어?” | 강의 후보 의미 매칭 → 해당 과목 출결 조회 |

**이번 MVP 제외:** 졸업 요건 계산, 수강 신청, 실제 학교 계정 로그인·연동, 외부 학사 사이트 조작, 모델 처음부터 학습, GPT 파인튜닝, 복잡한 다중 에이전트 구조.

### 1.3 확정 설계 원칙

1. **GPT 중심:** 자연어 의도 이해, 복합 요청 해석, 도구 선택·조합, 부족한 정보 질문, 자연어 응답은 GPT가 담당한다.
2. **NLP 검색 직접 구현:** 학칙 검색과 학사 개체 검색에 BM25·문장 임베딩·하이브리드 검색을 적용한다. 의도 분류 모델을 별도로 학습하지 않는다.
3. **RAG와 임베딩은 중복 항목이 아니다:** 임베딩 검색은 RAG의 검색 단계에도 사용되며, 같은 검색 기술을 강의명·장학금명 매칭에도 재사용한다.
4. **백엔드가 실행 권한 보유:** GPT는 도구 호출을 *요청*할 뿐 직접 Python 함수를 실행하거나 DB에 접근하지 않는다.
5. **확정적 업무 규칙:** 자격·기간·중복·정원·학점 계산은 Python Rule Engine과 DB 제약조건이 판정한다. 검색된 문서는 설명 근거다.
6. **승인 게이트:** DB를 바꾸는 모든 Tool(신청·취소·좌석 발급/반납)은 GPT가 호출을 요청해도 **즉시 실행하지 않는다**. 백엔드가 실행을 보류하고 채팅에 **[네] / [아니요] 승인 카드**를 띄우며, 사용자가 [네]를 눌렀을 때만 실행한다(`Hold → 버튼 승인 → Commit → Verify`). 채팅 텍스트로는 승인되지 않는다.
7. **출처와 개체 식별:** 학칙은 규정 ID·버전, 강의는 DB의 `course_id` 등 실제 식별자로 연결한다. 애매한 매칭을 조용히 단정하지 않는다.

### 1.4 지식 · 판정 · 실행 3단 원칙

에이전트가 "어떤 건 알고 어떤 건 모르는" 상태가 되지 않도록, 지원하는 5개 도메인에 대해 능력을 세 단계로 나누고 단계마다 범위를 명시한다.

| 단계 | 원칙 | 구현 | 범위 밖일 때 응답 |
|---|---|---|---|
| **지식** | 5개 도메인의 **규정과 운영 안내를 빠짐없이** 가진다 | RAG 코퍼스(`policies/chunks.jsonl`) | 도메인 안인데 근거가 없으면 “근거를 찾지 못했다 + 담당 부서 문의” |
| **판정** | 데이터로 확인할 수 있는 조건만 판정하고, 나머지는 **확인 불가 조건으로 명시**한다 | Rule Engine + 규칙 JSON | “○○ 조건은 증빙이 필요해 직접 판정할 수 없다”(`NEEDS_VERIFICATION`) |
| **실행** | **실제 서경포털에서 온라인으로 되는 것만** 대신 실행한다 | 쓰기 Tool + 승인 게이트 | “이건 ○○에 직접 제출해야 해서 대신 신청할 수 없다. 서류는 …, 제출처는 …” |

도메인별 범위:

| 도메인 | 지식 | 판정 | 실행 |
|---|---|---|---|
| 성적 | 학칙, 시험·성적 규정, 수강신청 세칙(재수강), 학사경고 규정, 성적 조회·학점포기 안내 | 평점(절사), 학사경고 | 조회만 |
| 장학 | 장학금 지급 규정·별표, 장학 신청 방법·면학장학 안내 | 장학금 16종 성적·학점 기준, 정규학기(8학기) 이내 | 포털 신청형(면학A·B) 신청 |
| 휴·복학 | 학칙, 휴·복학 규정, 재입학 세칙, 휴·복학 운영 안내 | 일반휴학·재휴학·복학 | 일반휴학·재휴학·복학 신청 |
| 열람실 | 학술정보관 규정, 자유열람실 운영 안내 | 이용 자격, 휴관일, 운영시간 | 좌석 발급·반납 |
| 강의·출결 | 수업 운영 규정(유고결석 표), 출결 확인·지각·보건결석 안내 | 출결 집계 | 조회만 |

**판정의 데이터 범위:** 학적 이력은 학기별로 저장하지 않고 현재 카운터(`registered_semesters`, `leave_semesters_used`, `consecutive_leave_semesters`)만 둔다. 그래서 판정은 **현재 학기와 다음 학기 기준**으로만 하고, 지난 학기들의 학사경고 재계산이나 휴학 이력 검증은 하지 않는다. 학사경고 누적 제적(`SKU-WARN-*`)도 설명만 한다.

**5개 도메인 밖의 질문**(수강신청, 졸업요건 판정, 등록금 납부 등)은 반쯤 아는 척하지 않고 “이 서비스의 지원 범위 밖”이라고 답한 뒤 관련 부서나 포털 메뉴를 안내한다. 코퍼스에 있는 규정(예: 학칙의 졸업학점 조항)은 인용할 수 있지만, 개인 판정은 하지 않는다.

**시스템 프롬프트에 넣을 응답 규칙:**
- 규정·안내를 인용할 때는 `policy_id`와 조항을 밝힌다.
- 실행할 수 없는 요청은 “못 한다”로 끝내지 말고 신청 방법·서류·제출처를 함께 안내한다.
- 출결 질문에는 조회 결과와 함께 서경포탈 '수강교과목' 위젯에서 직접 확인할 수 있다고 안내한다.
- 지각 처리 기준(30분당 0.5점)을 안내할 때는 성적 반영 방식이 교과목·담당교수마다 다를 수 있으니 수업계획서나 담당교수에게 확인하라고 덧붙인다.
- 보건결석은 처음에 결석으로 표시되고 학기말에 출석으로 바뀐다고 안내한다.
- 쓰기 툴은 **한 번에 하나만** 호출한다. 사용자가 여러 작업을 한꺼번에 요청하면 첫 작업의 승인 결과를 받은 뒤 다음 작업을 요청한다.
- 학기 ID와 날짜는 아래 런타임 컨텍스트의 값만 쓰고, 자기 지식으로 오늘 날짜나 학기를 추측하지 않는다.

**런타임 컨텍스트 (요청마다 `instructions` 끝에 서버가 붙인다):** GPT는 데모 날짜와 학기 ID 형식을 모르므로, 매 요청에 아래 블록을 고정 지시문 뒤에 붙여 보낸다. 관리 패널에서 `demo_date`를 바꾸면 다음 요청부터 반영된다.

```text
[현재 상황]
오늘(데모 날짜): 2026-11-16 (월)
현재 학기: 2026-2 (2026-09-01 ~ 2027-02-28), 성적발표일 2027-01-04
다음 학기: 2027-1 (2027-03-02 ~ 2027-08-31), 휴·복학 정규 신청 2027-01-18 ~ 2027-01-29
학기 ID 형식: YYYY-N (N=1 또는 2). "이번 학기"=2026-2, "다음 학기"=2027-1
로그인 학생: 홍길동(소프트웨어학과), 학적 ENROLLED
```

학생 정보는 이름·학과·학적만 넣는다. 성적·신청 내역 같은 데이터는 툴로만 조회한다(수치를 GPT가 미리 알고 지어내지 않게).

---

## 2. 기술 스택 및 역할 분리

| 계층 | 권장 기술 | 책임 |
|---|---|---|
| 최소 포털 UI | React + Vite *(또는 순수 HTML/CSS/JS)* | 데모 로그인, 채팅, 채팅 내 승인 카드, 조회 결과, DB 변경 시각화, Mock 관리자 패널 |
| API·Agent Engine | Python + FastAPI | 인증 세션, GPT 호출/도구 반복 실행, Tool Dispatcher, 작업 흐름 관리 |
| 범용 언어 이해 | OpenAI GPT — Responses API + Function Calling | 의도·슬롯 파악, 문맥 유지, 호출 도구 선택, 설명 생성 |
| LLM 연결 | `llm_client.py` 어댑터 (ChatGPT 플랜 OAuth / API 키) | 인증·요청 옵션 차이를 감추고 Orchestrator에 같은 인터페이스 제공 (2.1) |
| **직접 구현 NLP ①** | **BM25** (`rank-bm25` 등) + 한국어 토큰화 | 규정·강의명 등의 어휘 기반 검색 |
| **직접 구현 NLP ②** | **Sentence Transformers 기반 다국어/한국어 임베딩 모델** | 의미 유사도 검색 및 후보 순위화 |
| **검색 결합** | **Hybrid Retriever (RRF 등)** | BM25·임베딩 결과 병합, 중복 제거, 검색 후보 정리 |
| **학칙 RAG** | Markdown 규정 → 문서 조각 → Hybrid Retriever → GPT | 질의 관련 조항과 규정 ID·본문을 근거로 제공 |
| **개체 의미 검색** | Course/Scholarship Entity Resolver | 사용자의 별칭·구어체 강의명 등을 실제 DB ID와 연결 |
| 업무 규칙 | Python Rule Engine | 장학금·휴학·복학 자격 및 좌석 발급 조건 판정 |
| 업무 실행 | 사전 등록된 Python Services/Tools | DB 조회, 신청 초안 생성, 승인 후 저장 |
| DB | SQLite + SQLAlchemy | Mock 학사·신청·좌석·이력 데이터 |
| 로그 | JSONL 파일 로그 | 대화별 Tool 호출·승인·실행 결과·오류 기록 (DB `audit_logs` 테이블 대신) |
| 검증·테스트 | pytest | 업무 서비스·권한·승인 게이트·좌석 동시성 테스트, 데모 시나리오 E2E 테스트 |

**로컬 구성:** 별도 클라우드 서버 없이 `localhost`에서 FastAPI와 UI를 실행한다. 다만 GPT 호출은 외부 요청이므로 인터넷 연결이 필요하다. 비용은 2.1의 연결 방식에 따른다. 로컬 임베딩 모델은 최초 다운로드 이후 캐시하여 사용할 수 있고, 16GB RAM·CPU 장비를 고려해 소형 모델 1종부터 시작한다. 모델 선택은 한국어 검색 성능과 실제 속도 테스트 후 확정한다.

**의도적으로 제외하는 것:** 의도 분류기 별도 학습, 한국어 NER 모델 별도 학습, 파인튜닝, 벡터 DB 서버, LangChain 의존성, 여러 개의 LLM을 순차적으로 호출하는 복잡한 구조. 필요가 확인되기 전에는 추가하지 않는다.

### 2.1 LLM 연결 방식

API 크레딧 비용을 피하기 위해 **ChatGPT 플랜 사용량(Sign in with ChatGPT)** 을 기본으로 쓰고, 담당자가 **API 키**로 명시적으로 전환할 수 있게 LLM 호출부를 어댑터로 분리한다. `.env`의 `LLM_BACKEND=chatgpt_plan | api_key`로 선택한다. 실패를 이유로 계정·모델·연결 방식을 자동 전환하지 않는다.

| 항목 | `chatgpt_plan` (기본) | `api_key` (예비) |
|---|---|---|
| 인증 | OAuth(Authorization Code + PKCE), scope `chatgpt.tokens.use.direct`, 콜백 `http://127.0.0.1:<port>/auth/callback` | `OPENAI_API_KEY` |
| 비용 | 로그인한 계정의 ChatGPT 플랜 사용량에서 차감 (Plus: 5시간·주간 한도, 한도 도달 시 요청 중단, 자동 과금 없음) | 토큰 단위 과금 |
| 사용 조건 | 사용자 컴퓨터에서 실행되는 **오픈소스 도구**는 별도 승인 없이 사용 가능 → 백엔드 저장소를 공개 저장소로 둔다. 비공개 앱은 조건 미확인 | 없음 |
| 상태 | 미리보기 기능(2026. 9. 30.~), 정책·API가 바뀔 수 있음 | 정식 |

**두 방식 공통으로 지키는 요청 형식** (플랜 방식의 제약에 맞춘다):
- 시스템 프롬프트는 `system` 메시지가 아니라 `instructions` 필드로 보낸다.
- `store: false`, `stream: true`로 요청하고, 어댑터가 스트림을 모아 `response.completed`를 받은 뒤에만 결과로 취급한다(`response.failed` 처리 포함).
- `previous_response_id`를 쓰지 않는다. 대화 기록은 서버가 들고 매 요청의 `input`에 담는다(6.5).
- 툴은 직접 정의한 function tool만 쓴다(호스티드 도구 미사용). `temperature` 등 샘플링 파라미터는 보내지 않는다.
- **추론 항목 보관:** `include: ["reasoning.encrypted_content"]`로 암호화 내용을 요청하고, 반환된 모든 출력 항목을 다음 요청의 `input`에 **받은 순서 그대로** 다시 넣는다. 추론 항목이 반환되면 암호화 내용까지 해석·변경 없이 보존한다. 필수 추론 항목을 누락하면 `function_call was provided without its required reasoning item` 오류가 발생할 수 있다. 추론 항목이 없는 응답도 허용하며 반환되지 않은 항목을 생성하지 않는다.
- **결과 수집:** `response.output_item.done`의 완료 항목을 `output_index`별로 원형 보관한다. `response.completed`와 최종 `response.status == completed`를 모두 확인한 후, 최종 `response.output`의 위치·ID·타입이 일치하는 항목을 보관한 done 항목 전체로 대체한다. done이 없는 위치는 최종 output 항목 전체를 사용한다. 항목 내부 필드를 병합·재작성하지 않고 배열 순서·확장 필드·명시적 null을 보존한다. 중복·음수·범위 밖 index 또는 ID·타입 불일치는 실패다. done만 받고 completed가 없으면 실패이며, 실패 시 부분 결과를 반환하지 않는다. 최종 스냅샷에서 생략될 수 있는 암호화 내용을 보존하기 위한 계약이다. 텍스트·인자 delta는 이력을 구성하거나 툴을 실행하는 근거로 쓰지 않는다.
- `parallel_tool_calls: false`를 양 연결 방식의 모든 요청에 명시한다. 필드 거부 시 자동 제거·재요청하지 않는다. 여러 호출이 반환되더라도 6.3의 처리 순서를 따른다.
- 일반 요청과 스모크의 `reasoning.effort` 기본값은 `medium`이다. 호출자의 명시적 low/high를 허용하고, 명시적 None만 생략한다. A-04b의 진단 전용 high는 유지한다.

**한도·오류:** 플랜 한도 초과(`subscription_sharing_usage_limit_exceeded`, 429)는 재시도하지 않고 “사용량 한도에 도달했다”는 고정 안내를 보낸다(SDK 재시도 0회). 자격 오류(403)도 재시도하지 않는다.

**자격증명 관리:** 토큰 파일은 권한 0600(Windows는 상속을 차단한 owner-only DACL), `.gitignore` 대상. 팀원은 각자 자기 ChatGPT 계정으로 로그인하고 토큰을 공유하지 않는다. API 키가 별도로 준비된 경우에만 담당자가 `LLM_BACKEND=api_key`로 전환한다.

**A-04·A-04b 인수 및 검증 범위 — 2026-11-19 승인 반영:**

- A-04의 SC-001은 실제 플랜의 연속 모델 요청 2회 완료, 받은 output 전체의 원형·순서·호출 대응 보존, 후속 fixture 정답 확인으로 판정한다. 추론 항목의 부재 자체는 실패가 아니다. 이 기준으로 A-04는 완료했다([기능 명세](../specs/001-llm-adapter/spec.md), [T039 기록](../specs/001-llm-adapter/t039-diagnosis.md)).
- 실제 암호화 추론 항목 왕복은 별도 A-04b로 완료했다. 진단 전용 timeout 300초·실제 요청 최대 3회를 적용했고, 2번째 응답의 암호화 항목 1개를 3번째 요청에 원형 재전송해 completed·고정 fixture 정답을 확인했다. 일반 timeout은 10/120/180초(연결/읽기/전체)이며 진단 설정은 전파하지 않는다. summary=auto 조건부 분기는 오프라인 검증만 했고 실제로 사용하지 않았다([진단 기록](../specs/001-llm-adapter/a04b-diagnostic.md)).
- SC-002 API 키 실호출은 **범위 외(크레딧 미사용 방침)**다. API 키 발급·유료 호출 없이 가짜 인증·응답으로 설정 전환과 공통 요청·결과 계약을 검증한다. 스모크의 api_key --live는 외부 요청 전에 중단한다. 추후 실제 유료 검증은 별도 범위 결정이 필요하다.
- 이번 인수에서는 원격 저장소 확인·공개·배포를 제외하고, 로컬 `.gitignore`와 `git check-ignore`로 토큰·.env·DB·로그 제외만 검증한다. 위 공개 백엔드 조건은 별도 배포 전제로 유지하며, 이번 완료 판정은 그 조건의 충족이나 비공개 앱의 사용 조건을 확인했다는 뜻이 아니다.
- 기존 실제 호출 증거는 당시 요청 옵션에 대한 기록이다. 이번 `parallel_tool_calls:false` 누락 보완 후 요청 계약은 오프라인으로 검증하며 기존 증거를 새 옵션의 실호출 성공으로 소급하지 않는다. A-04b의 3회 소진 기록과 시작 표식은 유지한다.

---

## 3. 전체 시스템 아키텍처

```mermaid
flowchart TD
    U[학생 / 데모 사용자] --> F[최소 Mock 포털 UI\n데모 로그인 · AI 채팅 · 신청 현황]
    F <-->|HTTP REST| B[FastAPI\n세션 인증 · API · 실행 상태]
    B <--> O[Agent Orchestrator\nGPT 요청 · Tool Calling Loop · 대화 관리]
    O <--> G[GPT API\n자연어 이해 · 도구 선택 · 응답 생성]
    O <--> T[Tool Registry / Dispatcher\n허용된 도구 실행 · 입력/권한 검증]

    T --> K[Policy Retriever / RAG\nBM25 + 임베딩 + 결과 결합]
    T --> E[Entity Resolver\n강의명 · 장학금명 의미 검색]
    T --> S[Business Services\n성적 · 장학금 · 학적 · 좌석 · 출결]
    T --> R[Rule Engine\n자격 · 기간 · 중복 · 정원 검증]

    K --> P[(Mock 학칙 문서\nMarkdown · 규정 ID/버전)]
    E <--> D[(SQLite Mock DB)]
    S <--> D
    R <--> D

    T -->|쓰기 Tool 호출| A[Approval Gate\n실행 보류 · 승인 카드 생성]
    F -->|"[네] / [아니요] 클릭"| B
    B --> C[Action Executor\n재검사 → Commit]
    A --> R
    C --> R
    C --> S
    C --> V[Verifier\nDB 재조회 · 상태 검증 · JSONL 로그]
    V <--> D
    V --> B
```

### 3.1 각 구성 요소의 정확한 책임

| 구성 요소 | 한다 | 하지 않는다 |
|---|---|---|
| **GPT** | 사용자 요청 해석, Tool 호출 요청·인자 생성, 후속 질문·자연어 응답 | 직접 SQL 실행, 자격 최종 승인, 실제 DB 수정 |
| **Agent Orchestrator** | GPT ↔ Python 도구 실행 반복, 허용 목록·실행 횟수 관리, 도구 결과 반환 | 모델처럼 자유로운 자연어 의미 추론을 독자적으로 수행 |
| **NLP Retriever** | 질문과 문서의 단어·의미 유사도 계산, 근거 후보 검색 | 학칙의 유효성이나 신청 적격성을 임의 결정 |
| **Entity Resolver** | “AI개론”처럼 모호한 표현을 등록된 `course_id` 후보로 매핑 | 애매한 후보를 근거 없이 하나로 확정 |
| **Rule Engine** | DB 상태·구조화 규칙으로 결정적 자격 판정 | 사용자와 자유 대화 |
| **Business Services** | 실제 조회·신청·발급·취소 등 허용된 업무 함수 실행 | 사용자의 요청을 임의 재해석 |
| **Approval Gate** | 쓰기 Tool 호출을 가로채 인자 검증·사전 자격 검사 후 `action_drafts`에 보류, 서버가 만든 승인 카드 반환 | GPT의 요청만으로 쓰기 실행, 채팅 텍스트를 승인으로 인정 |
| **Action Executor / Verifier** | [네] 클릭 시 세션·초안 소유권 확인, 트랜잭션 재검사·실행, 재조회·로그, 결과를 GPT에 Tool 결과로 반환 | GPT의 완료 문구를 성공 증거로 신뢰 |

### 3.2 핵심 구분: GPT가 도구를 직접 실행하는가?

**아니다.** 백엔드가 도구의 이름·설명·JSON Schema를 GPT API에 전달하면, GPT는 `get_my_grades` 같은 **도구 호출 요청 데이터**를 반환한다. Python Agent Engine이 해당 요청을 받아 실제 등록된 Python 함수를 실행하고, 함수 결과를 GPT에 다시 제공한다. LLM이 내부 소스코드를 읽어서 임의 함수를 찾아 호출하는 방식이 아니다.

**쓰기 Tool은 한 단계가 더 있다.** GPT가 `assign_seat` 같은 쓰기 Tool을 요청하면 Agent Engine은 바로 실행하지 않고 **사용자 승인 대기 상태로 루프를 멈춘다**. Claude·ChatGPT가 도구 실행 전에 사용자에게 권한을 묻는 방식과 같다(6.3 참고).

---

## 4. 하이브리드 NLP 기술 설계

이번 프로젝트에서 **직접 구현하는 NLP 요소**다. 튜닝·성능 비교보다 **에이전트 안에서 안정적으로 동작하는 것**을 우선한다. 두 검색 모듈은 공통 전처리·임베딩·랭킹 코드를 공유하지만 **검색 대상과 결과 해석 방식**이 다르다.

### 4.1 학칙 RAG (Policy Retrieval-Augmented Generation)

**목적:** GPT의 일반 지식 대신 **서경대학교 실제 규정(학칙, 시험 및 성적에 관한 규정, 휴·복학에 관한 규정, 장학금 지급 규정)**을 정확한 근거로 제공한다.

**검색 흐름**

1. 요람·규정집 PDF에서 변환한 `policies/chunks.jsonl`을 읽는다. 한 줄이 한 조항이며 `policy_id`(예: `SKU-LEAVE-006`), `version`, `regulation`, `section`, `categories`, `text`를 가진다. `policies/*.md`는 사람이 읽는 동일 내용의 원본이며 엔진은 읽지 않는다.
2. 조항 단위 분할은 변환 단계에서 끝나 있다. 조건과 단서(“다만, …”)가 한 청크에 함께 남는다.
3. 문서 조각에 대해 한국어 토큰화 후 BM25 인덱스와 문장 임베딩 벡터를 미리 생성·캐시한다.
4. `search_policy(query, category?)`가 호출되면 `category`(leave, return, grade, attendance, scholarship, seat, enrollment, general)로 후보를 먼저 거르고, **BM25 Top-k**와 **임베딩 코사인 유사도 Top-k**를 각각 구한다.
5. **RRF(Reciprocal Rank Fusion)** 등의 기법으로 검색 결과를 병합해 중복을 제거하고 상위 근거를 고른다.
6. `policy_id`, `version`, `regulation`, `section`, `text`를 GPT에 제공한다. GPT는 **검색된 조항**과 업무 도구 결과를 연결해 설명한다.
7. 검색 결과가 부적절하거나 규정이 없으면 추측하지 않고 **근거 확인 불가**로 안내한다.

**예시**

> 사용자: “신입생 첫 학기에 휴학 가능한가?”  
> Retriever: `SKU-LEAVE-006`(휴·복학에 관한 규정 제6조 — 병역·질병·출산 외에는 입학학기 휴학 불허) 검색  
> Rule Engine: 세션 학생의 학적·학기 상태와 구조화 규칙 비교  
> GPT: 적용 조항과 자격 판정 결과를 설명

**중요:** RAG의 임베딩 검색은 아래 Entity Resolver에도 재사용된다. 즉, `RAG + Sentence Embedding`을 서로 독립적인 두 NLP 모델인 것처럼 기술하지 않는다.

### 4.2 학사 개체 의미 검색 (Semantic Entity Resolution)

**목적:** 학생의 자유로운 표현을 실제 DB의 **정확한 강의/장학금 개체**와 연결한다.

- 학생 요청: “AI개론 출결 알려줘.”
- DB의 실제 과목명: `인공지능개론` / 과목 코드 `course_code='CS101'`, 개설 강의 PK `course_id=3` (가상 예시)
- 처리: `course_query="AI개론"` → 본인이 수강 중인 강의로 범위 제한 → 후보 검색 → `course_id=3`으로 조회

**처리 순서**

1. 권한 범위를 먼저 제한한다. 출결은 **로그인 학생이 수강하는 강의**만 검색 대상으로 한다.
2. 정규화 및 정확한 이름·별칭 매칭을 시도한다.
3. 매칭 실패 또는 복수 후보가 있으면 BM25·임베딩 의미 검색으로 상위 후보를 반환한다.
4. 후보가 하나라고 해서 무조건 확정하지 않는다. **유사도와 1·2위 점수 차이를 참고**하여 확실하지 않으면 `AMBIGUOUS_ENTITY`와 후보 목록(`course_id`, 과목명, 분반)을 반환한다. 임계값은 개발 중 예시 질의 몇십 개로 정하고 설정 파일에 둔다.
5. 사용자가 후보 중 하나를 고르면 GPT는 같은 Tool을 **`course_id`로 다시 호출**한다. 실제 서비스 함수에는 자연어 이름 대신 **확인된 DB 개체 ID**만 전달한다.

장학금명도 같은 구조를 재사용할 수 있다. 열람실은 데이터가 적으면 정확 매칭·별칭 사전만 써도 된다.

### 4.3 검색 기술 선택 기준

| 방법 | 역할 | 예상 장점 | 주의점 |
|---|---|---|---|
| 정확 매칭·별칭 사전 | 구조화된 명칭을 빠르게 매핑 | 빠르고 결과가 안정적 | 새로운 표현에 약함 |
| BM25 | 명시적 용어·숫자·조항명 검색 | 특정 키워드에 강함 | 다른 말로 표현한 질문에 약할 수 있음 |
| 문장 임베딩 + 코사인 유사도 | 의미상 비슷한 표현 검색 | 구어체·동의 표현 대응 | 비슷하지만 다른 개체를 혼동할 수 있음 |
| Hybrid (BM25 + 임베딩 + RRF) | 두 검색 결과를 결합 | 상호 보완 가능 | 파라미터 튜닝에 시간을 쓰지 않음 (RRF k=60 기본값) |

**구현 규모:** Mock 문서와 강의 수가 적으므로 FAISS/Chroma 같은 벡터 DB를 필수로 사용하지 않는다. Python 메모리·NumPy 배열과 파일 캐시로 충분하다. BM25는 `rank-bm25`, 한국어 토큰화는 Kiwi 등을 검토하고, 임베딩은 한국어를 지원하는 소형 Sentence Transformers 모델을 선택한다. 다국어 E5 계열을 선택했다면 모델이 요구하는 `query:`/`passage:` 형식을 지킨다.

### 4.4 Rule Engine과 문서 검색의 정합성

- `policies/chunks.jsonl` (+ 원본 `policies/*.md`) = 학생에게 설명할 **실제 규정 문장**.
- `policies/rules/*.json` = 자격 검증에 사용할 **구조화된 조건**. 각 규칙의 `source`에 근거 조항 `policy_id`를 적는다.
- 규정에 없는 값(신청 시작일, 좌석 규칙 등)은 `source`에 `DEMO_ASSUMPTION`을 넣어 데모 가정임을 표시한다.
- 테스트로 모든 `source`의 `policy_id`가 `chunks.jsonl`에 존재하는지 검사한다. 규정을 다시 변환하면 규칙 JSON의 근거도 함께 확인한다.
- **RAG가 해당 조항을 찾아도 신청 가능 여부를 최종 판정하지 않는다.** `check_*_eligibility()`의 결과가 기준이다.

---

## 5. 핵심 업무 5개 — 실행 흐름

### 5.1 성적 조회 및 확인

- **도구:** `get_my_grades(term)`
- 로그인 학생의 성적·학점·과목별 등급·학사경고 여부 조회.
- 평점은 Python에서 계산한다: 평점계 ÷ 수강신청학점, **소수점 셋째 자리 이하 절사**(`SKU-GRADE-008`), 재수강으로 N/A 처리된 이전 성적과 학점포기 과목 제외. 학사경고는 1.6 미만이되 9차 학기 이상·10학점 미만 신청자는 제외(`SKU-WARN-002`). 데이터 미존재 시 `NO_DATA`.
- 성적발표일(`academic_terms.grade_release_date`) 전 학기는 미확정으로 표시하고, 열람·정정 기간과 조회 경로를 안내한다.
- 재수강·학점포기·학사경고 제적 기준은 `search_policy`로 설명만 한다(수강신청·학점포기 신청은 범위 밖).
- GPT는 조회 결과의 수치를 임의 생성하지 않고 자연어로 요약한다.

### 5.2 장학금 자격 확인 및 신청

- **도구:** `list_scholarships` → `check_scholarship_eligibility` → `apply_scholarship` *(승인 필요, 포털 신청형만)*
- “장학금 받을 수 있는지 확인해 줘”처럼 특정 장학금을 지목하지 않으면 `check_scholarship_eligibility()`를 **인자 없이 한 번** 호출해 16종 전체 결과를 받는다. 장학금마다 따로 호출하면 한 턴 툴 호출 한도(8회)를 넘는다. 결과는 `ELIGIBLE` → `NEEDS_VERIFICATION` → `PENDING_GRADES` → `NOT_ELIGIBLE` 순으로 정렬하고, `hide_in_summary` 장학금(특별장학금 등)은 요약에서 뺀다. GPT의 답변 형식(`scholarship.json`의 `summary_format`):
  1. **기준을 충족한 장학금:** 신청 방법을 함께 말한다. 선발·추천이 붙은 장학금은 “기준은 충족, 선발은 학교가 결정”으로 안내한다.
  2. **해당되면 받을 수 있는 장학금(증빙 필요):** 한 줄로 묶어 나열한다.
  3. **성적 확정 후 판정할 장학금:** 성적 외 조건은 충족했지만 기준학기 성적이 아직 확정 전인 장학금. 한 줄로 묶고 성적발표일을 알려준다.
  4. **이번에는 어려운 장학금:** 미충족 이유만 짧게 말한다.
  5. **마무리:** 대신 신청할 수 있는 장학금(포털 신청형)이 있는지 알려준다.
- **판정:** `rules/scholarship.json`에 장학금 16종(지급 규정 제10조 성적기준 대상 + 별표의 희망플러스)을 둔다. 결과는 `ELIGIBLE` / `NEEDS_VERIFICATION`(확인 가능한 조건은 충족했고, **본인 신분·증빙 요건**만 남음) / `PENDING_GRADES`(성적 외 조건은 충족, 기준학기 성적 미확정) / `NOT_ELIGIBLE`. 결정 순서는 `scholarship.json`의 `status_resolution`을 따른다.
- **대상 학기와 기준학기:** 일괄 판정은 `demo_date` 기준 아직 시작하지 않은 가장 가까운 학기(데모 기본값 2027-1)를 대상으로 한다. 기준학기(직전학기)는 학생별로 정한다. 보통 대상 학기 바로 전 학기이고, 복학 예정자는 휴학 직전 학기다. 2026-11-16에는 2026-2 성적이 확정 전이라 성적 조건이 있는 장학금은 `PENDING_GRADES`가 되고, 성적발표일(2027-01-04) 이후 다시 확인하면 확정 판정이 나온다.
- **공통 조건:** 직전학기 평점 1.6 이상(`SKU-SCHOLAR-011`), 대상 학기 재학(복학 신청이 접수·승인된 휴학생 포함, `SKU-SCHOLAR-008`), **정규학기 8학기 이내**(`SKU-SCHOLAR-016` — 모든 장학금 공통), 포털 신청형은 신청기간·중복. “몇 학기째”는 장학금을 받을 학기 기준인 `target_semester_no`로 판정한다(성적우수의 8학기 12학점 예외도 같은 값).
- **신입생(기준학기 없음):** 입학 학기가 대상이면 직전학기 성적이 없다. 성적 조건이 있는 장학금은 `NOT_ELIGIBLE`(신입생 장학은 입학 성적으로 별도 선발)로 처리하고, 첫 학기 성적기준이 없는 희망플러스장학금만 성적 검사를 건너뛴다(`first_term_policy`).
- 데이터로 확인할 수 없는 조건은 두 종류로 나눈다. `extra_requirements`는 학생 본인이 판단·증빙하는 요건(국가유공자 자녀, 장애 등록, 형제 동시 재학, 토익 성적 등)으로 `NEEDS_VERIFICATION`을 만든다. `selection`은 학교가 정하는 선발·추천(성적우수 순위 선발, 근로 선발, 학과 추천 등)으로 판정 결과에는 영향이 없고 메모로만 붙는다.
- **신청 방법별 처리** (실제 학교 방식, `SKU-FAQ-016`):
  - 성적우수장학금처럼 **신청 없이 선발**되는 장학금(`AUTO_SELECTION`)은 기준 충족 여부만 알리고 신청이 필요 없다고 안내한다.
  - **서경포탈 신청형**(`PORTAL`, 면학A·B)만 `apply_scholarship`으로 승인 카드를 띄워 대신 신청한다.
  - 메일 제출형(`EMAIL`, 보훈·새터민)과 공지 선발형(`NOTICE`)은 서류·제출처·공지 확인을 안내하고, `apply_scholarship` 호출 시 `APPLY_NOT_SUPPORTED`를 반환한다.
- **대표 시나리오:** 기초생활수급 학생이 “면학A장학금 신청해 줘” → 정규학기 8학기 이내·직전학기 12학점·평점 1.6 이상·소득구간 확인 → 승인 카드 → 접수. 소득구간은 데모용 가상 값이다.
- `search_policy`는 장학 조건과 예외의 **설명 근거**를 제공한다. 장학금 이름이 모호하면 Entity Resolver로 후보를 찾고 확인한다.
- 자격 미달이면 승인 카드를 띄우지 않고 사유 코드와 근거 조항을 바로 반환한다.
- **지원 가능 ≠ 장학금 지급 확정.** MVP는 접수까지만 처리한다. 면학A는 이중수혜 불가를 함께 안내한다.

### 5.3 휴학·복학 자격 확인 및 신청

- **도구:** `get_my_academic_status` → `check_academic_application_eligibility` → `apply_academic_application` *(승인 필요)*
- **신청 지원 범위 = 실제 서경포털 온라인 신청 대상:** 일반휴학(재학생), 일반휴학 후 재휴학(휴학생), 일반 복학. 휴학 구분(`GENERAL`/`RE_LEAVE`)은 GPT가 아니라 서버가 학적 상태로 정한다.
- **안내만 하는 대상:** 군입대·대체휴학, 군제대 후 재휴학, 질병·출산·창업휴학, 군제대 복학. 실제로도 휴학원서·증빙서류를 교무과(혜인관 1층)에 제출하거나 이메일로 보내야 하는 절차다. GPT는 `search_policy`로 규정 조항(`SKU-LEAVE-*`)과 운영 안내(`SKU-FAQ-*`)를 찾아 서류·도장·제출처를 안내하고 신청은 진행하지 않는다.
- 휴학 판정 규칙(`policies/rules/leave.json`): 재학 또는 휴학 상태, **1회 1학기**, 재휴학 시 **연속 4학기(최장 2년) 이내**, 통산 10학기(5년) 이내, **입학·편입·재입학 학기 불가**(`students.entry_term_id`), 신청 기간(일반휴학은 학사일정 정규 신청 시작일 ~ **학기개시일 90일 전**, 재휴학은 **정규 신청기간 안에서만** — 휴·복학 규정 제9조 “매학기 등록기간”), 같은 학기 중복·번복 불가. 재휴학 대상 학기는 현재 휴학 학기(학적에 반영된 가장 최근 휴학 신청)의 바로 다음 학기다.
- 복학 판정 규칙(`policies/rules/return.json`): 휴학 상태, 신청 기간(학사일정 정규 신청 시작일 ~ **수업일수 1/4선**), 같은 학기 중복·번복 불가.
- 신청 기간과 1/4선은 `academic_terms`의 학사일정 값(`leave_return_apply_start`, `leave_return_apply_end`, `quarter_line_date`)을 쓴다. 2026학년도 요람 학사일정 기준이며, 학사일정에 없는 값만 데모 가정으로 표시한다.
- 미복학 제적, 졸업예정자 신청 시기 제한은 상태로 모델링하지 않고 안내만 한다.
- 학칙 RAG로 적용 조항과 예외를 검색하고, Python Rule Engine이 신청 가능 여부를 판정.
- [네] 클릭 후 `academic_applications`에 `PENDING` 상태로 접수.
- **접수·승인·학적 반영은 모두 분리한다.**
  - 접수: 학생 [네] 클릭 → `PENDING`. 학적 불변.
  - 승인/반려: Mock 승인 패널(실제 학교의 **지도교수·학과(부)장 승인** 역할, `SKU-FAQ-006`) → `APPROVED` / `REJECTED`. 대상 학기 시작 전이면 학적 불변.
  - 반영: `demo_date`가 대상 학기 시작일 이상이 되면 `apply_term_transitions()`가 `APPROVED` 신청을 학적에 반영한다. 일반휴학 → `ON_LEAVE`, 재휴학 → 연속 휴학 수 증가, 복학 → `ENROLLED`·연속 휴학 수 0. 승인 직후에도 호출하므로 이미 시작된 학기의 휴학은 바로 반영된다.
- 학생은 `PENDING` 상태의 신청을 `cancel_application`*(승인 필요)*으로 취소할 수 있다.

```mermaid
stateDiagram-v2
    [*] --> PENDING: 승인 카드 [네]
    PENDING --> CANCELLED: 학생 취소 (승인 카드 [네])
    PENDING --> APPROVED: 지도교수·학과장 승인 (Mock)
    PENDING --> REJECTED: 지도교수·학과장 반려 (Mock)
    APPROVED --> [*]: 대상 학기 시작 시 학적 반영
    REJECTED --> [*]: 기존 학적 유지
    CANCELLED --> [*]
```

신청 전 초안 단계는 `academic_applications`가 아니라 `action_drafts`에서 관리한다.

### 5.4 열람실 좌석 발급

- **도구:** `list_study_rooms` → `get_available_seats` → `assign_seat` *(승인 필요)* / `release_seat` *(승인 필요)*
- 열람실·창가·콘센트 등 조건 추출 후 후보 검색. 후보가 여러 개면 GPT가 하나를 골라 제안하거나 사용자에게 묻는다.
- 판정 규칙(`rules/seat.json`): **재학생·휴학생** 이용 가능(학술정보관 규정 제16조), **휴관일은 토·일·공휴일**(제18조, `SKU-FAQ-021`), 자유열람실 **06:00~23:00**(제17조), 1인 1좌석. 학술정보관은 상황에 따라 탄력적으로 운영하고 시험기간 등에는 공지로 24시간 개방할 수 있으므로, 날짜별 예외(공휴일 휴관, 24시간 개방일, 임시 개방)는 DB `library_operation_days`에 둔다. 판정 날짜는 `demo_date`, 시각은 서버 KST 현재 시각이며, 관리 패널에서 운영 검사를 끌 수 있다. 반납은 휴관일에도 가능하다. 1회 이용시간·연장·경고 제재는 공식 최신 출처가 없어 데모 가정으로 두고 “학술정보관 공지를 따른다”고 안내한다.
- GPT가 `assign_seat(seat_id)`을 호출하면 승인 카드가 뜨고, [네] 클릭 시 DB 트랜잭션에서 **좌석 재검증 + 발급**.
- 동일 좌석의 중복 활성 발급 및 학생의 중복 활성 발급을 DB 제약과 트랜잭션으로 차단.
- 최종 발급 내역을 DB에서 재조회한 후 결과 안내. 반납도 같은 흐름이다.

**대화 예시**

> 학생: “8층 도서관 창가 자리 신청해 줘.”  
> GPT: `list_study_rooms` → `get_available_seats(room_id=1, want_window=true)` → `assign_seat(seat_id=8)` 호출  
> 화면: “확인 결과 창가 자리는 **193번**입니다. 193번으로 신청할까요?” **[네] [아니요]**  
> 학생: [네] 클릭 → 발급 실행·재조회 → “8층 제1열람실 193번 좌석이 발급되었습니다.”

### 5.5 강의·출결 조회

- **도구:** `get_my_courses`, `get_my_attendance(course_query?, course_id?)` — 둘 중 하나는 필수
- “AI개론”, “인공지능 기초” 같은 다양한 강의 표현을 **Entity Resolver**로 매핑.
- 수강 강의 목록 내에서 실제 `course_id`를 확인한 뒤 출결 조회.
- 후보가 여러 개이거나 정보가 부족하면 GPT가 어느 과목인지 재질문.
- 이때 **의미상 유사한 다른 강의의 출결을 조용히 반환하면 실패**로 처리.
- 응답에는 출석·지각·결석·공결 집계와 함께, 서경포탈 '수강교과목' 위젯(또는 '내강의 조회')에서 직접 확인할 수 있다는 안내를 붙인다(`SKU-FAQ-018`).
- 지각·보건결석·유고결석 질문은 `search_policy`로 근거를 찾는다. 지각은 30분당 0.5점으로 처리되지만 성적 반영 방식은 교과목마다 다를 수 있다고 덧붙인다(`SKU-FAQ-019`). 유고결석은 사유별 허용일수 표(`SKU-CLASS-T01`)와 2주 이내 신청 절차(`SKU-FAQ-020`)를 안내한다.

---

## 6. 도구 호출과 백엔드 실행 제어

### 6.1 GPT가 접근할 Tool Registry — 16개

**읽기 Tool (11개, 즉시 실행)**

| 도메인 | 도구 이름 | 책임 |
|---|---|---|
| 성적 | `get_my_grades(term_id?)` | 학기별 성적·평점 조회 |
| 장학 | `list_scholarships` | 신청 가능한 가상 장학금 종류 조회 |
| 장학 | `check_scholarship_eligibility(scholarship_id?)` | 장학 자격 검증. `scholarship_id`를 생략하면 16종 전체를 한 번에 판정해 목록으로 반환 |
| 학적 | `get_my_academic_status` | 재학·휴학 등 학적 조회 |
| 학적 | `check_academic_application_eligibility(type, target_term_id)` | 휴학·복학 자격 검증 |
| 열람실 | `list_study_rooms` | 열람실 목록·현황 조회 |
| 열람실 | `get_available_seats(room_id, want_window?, want_outlet?)` | 조건별 좌석 조회 |
| 강의 | `get_my_courses(term_id?)` | 학생 수강 강의 조회 |
| 출결 | `get_my_attendance(course_query?, course_id?)` | 특정 강의의 출결 조회 |
| 공통 | `search_policy(query)` | 하이브리드 RAG로 학칙 근거 검색 |
| 공통 | `get_my_applications` | 학생 본인의 신청·처리 내역·활성 좌석 조회 |

**쓰기 Tool (5개, 승인 필요 — `requires_approval=True`)**

| 도메인 | 도구 이름 | 실행 내용 |
|---|---|---|
| 장학 | `apply_scholarship(scholarship_id)` | 포털 신청형 장학 신청 `PENDING` 접수 (그 외는 `APPLY_NOT_SUPPORTED`) |
| 학적 | `apply_academic_application(type, target_term_id, reason?)` | 휴학(`LEAVE`, 1학기 고정. 일반휴학/재휴학은 서버가 판정)·복학(`RETURN`) 신청 `PENDING` 접수 |
| 열람실 | `assign_seat(seat_id)` | 좌석 발급 |
| 열람실 | `release_seat()` | 본인의 활성 좌석 반납 |
| 공통 | `cancel_application(kind, application_id)` | 본인의 `PENDING` 장학·학사 신청 취소 |

쓰기 Tool의 스키마는 GPT에 공개되지만, **호출 요청은 항상 Approval Gate가 가로챈다**. Tool 설명문에 “이 도구는 사용자의 버튼 승인 후에만 실행된다”를 적어 GPT가 실행 완료를 단정하지 않게 한다.

`resolve_course_name`과 같은 의미 매칭 모듈은 **별도의 공개 Tool로 추가하지 않아도** `get_my_attendance` 등 서비스 함수 내부에서 호출할 수 있다. 검색 후보를 모델에 제공하고 선택하게 하는 방식도 가능하나, 후보의 실제 DB ID 확정 및 권한 범위는 백엔드가 관리한다.

### 6.2 Tool Calling 실행 순서

```mermaid
sequenceDiagram
    actor U as 학생
    participant API as FastAPI / Agent Engine
    participant G as GPT API
    participant T as Tool Dispatcher
    participant N as NLP Retriever / Resolver
    participant D as SQLite / Rule Engine

    U->>API: "AI개론 출결 알려줘"
    API->>G: 대화 내용 + Tool 스키마 전달
    G-->>API: get_my_attendance(course_query="AI개론") 호출 요청
    API->>T: Tool 이름 및 인자 검증
    T->>N: 로그인 학생의 수강 강의에서 개체 검색
    N-->>T: course_id 후보 + 유사도 / 모호성
    T->>D: 확인된 course_id의 출결 조회
    D-->>T: 실제 출결 데이터
    T-->>API: Tool 실행 결과
    API->>G: 결과 전달
    G-->>API: 학생에게 보여줄 설명
    API-->>U: 과목명 + 출결 결과
```

**모호한 후보라면:** `Tool Dispatcher → GPT`에 `AMBIGUOUS_ENTITY`와 후보 목록을 반환하고, GPT는 선택을 질문한다. **학생의 답변을 받은 후에만** 출결을 조회한다. 위 시퀀스는 후보가 충분히 명확한 경우의 정상 흐름이다.

**도구 실행의 실제 주체**는 항상 Python Agent Engine이다. GPT는 함수 이름과 인자를 지정한 요청 메시지만 반환한다. 실행 결과를 GPT에 다시 주고, GPT가 추가 도구 호출을 요청할 수 있는 반복 구조를 만든다.

### 6.3 승인 게이트 — 권한 요청형 실행

Claude·ChatGPT가 도구 실행 전에 사용자에게 권한을 묻는 것과 같은 방식이다. **승인 수단은 채팅 안의 [네] / [아니요] 버튼뿐**이며, 사용자가 “응 해줘”라고 입력해도 실행되지 않는다.

```mermaid
sequenceDiagram
    actor U as 학생
    participant UI as 채팅 UI
    participant API as FastAPI / Agent Engine
    participant G as GPT API
    participant AG as Approval Gate
    participant D as SQLite / Rule Engine

    U->>UI: "8층 도서관 창가 자리 신청해 줘"
    UI->>API: POST /api/chat
    API->>G: 대화 + Tool 스키마
    G-->>API: get_available_seats(...) 요청
    API->>D: 빈 좌석 조회
    API->>G: 결과 (193번 등)
    G-->>API: assign_seat(seat_id=8) 요청
    API->>AG: 쓰기 Tool → 가로챔
    AG->>D: 인자·권한 검증 + 사전 자격 검사
    AG->>D: action_drafts(PREPARED, call_id) 저장
    AG-->>UI: 승인 카드 (서버 템플릿) + action_id
    Note over API,G: Agent 루프 일시 정지
    U->>UI: [네] 클릭
    UI->>API: POST /api/actions/{id}/confirm
    API->>D: BEGIN IMMEDIATE · 초안 상태/만료/소유권 재확인 · 자격 재검사 · INSERT · 초안 CONFIRMED · COMMIT
    API->>D: 결과 재조회 (Verify)
    API->>G: function_call_output(call_id, 검증된 결과)
    G-->>API: 결과 설명
    API-->>UI: "193번 좌석이 발급되었습니다."
```

**규칙**

| 상황 | 처리 |
|---|---|
| 사전 검사 실패 (자격 미달, 좌석 사용 중 등) | 승인 카드를 띄우지 않고 사유 코드를 Tool 결과로 GPT에 즉시 반환 |
| [네] 클릭 | 트랜잭션 안에서 재검사 후 실행, DB 재조회 결과를 `function_call_output`으로 GPT에 전달하고 루프 재개 |
| [아니요] 클릭 | 초안 `CANCELLED`, Tool 결과로 `USER_DECLINED`를 전달. GPT는 다른 좌석 제안 등 후속 응답 |
| 승인 대기 중 새 메시지 입력 | 대기 초안 `SUPERSEDED`, 해당 call에 `USER_SUPERSEDED` 결과를 채운 뒤 새 메시지 처리 (Responses API는 모든 function call에 output이 있어야 다음 턴 진행 가능) |
| 만료 (`expires_at`, 기본 5분) | 버튼 비활성화, 확정 요청 거부, `EXPIRED` |
| 실행 실패 (제약 위반 등) | 롤백 후 초안 `FAILED` + `error_code` 기록(별도 트랜잭션), 실패 결과를 GPT에 전달. 성공 문구 금지 |
| [네] 중복 클릭·재전송 | 이미 `CONFIRMED`면 저장된 결과를 그대로 반환, 재실행 없음 |

**승인 카드 경고 문구:** 작업 유형별로 서버 템플릿에 고정 경고를 넣는다. 근거 조항이 있는 문구만 쓴다.

| 작업 | 경고 문구 | 근거 |
|---|---|---|
| 휴학·재휴학 신청 | “휴학 신청 전 학과(부)장 면담(또는 유선상담)이 필요합니다. 승인 후 같은 학기 안에서 휴학·복학을 번복할 수 없습니다.” | `SKU-FAQ-006`, `SKU-FAQ-008` |
| 휴학 신청 (장학 신청 이력이 있는 학생) | 위 문구 + “장학 대상자는 등록 후 휴학해야 합니다.” | `SKU-FAQ-008` |
| 복학 신청 | “복학 후 지정된 등록 기간에 등록금 납부와 수강신청을 해야 합니다.” | `SKU-FAQ-010` |
| 장학 신청 취소 | “취소 후에는 같은 장학금에 다시 신청할 수 없습니다.” | 데모 정책 |

**승인 카드 문구의 출처:** 카드에 표시되는 대상(좌석 번호, 장학금명, 학기 등)은 GPT가 쓴 문장이 아니라 **서버가 `payload_json`으로 렌더링한 템플릿**이다. GPT의 설명과 실제 실행 대상이 어긋나는 것을 막는다. GPT의 안내 문장은 카드 위에 함께 표시할 수 있다.

**동시 대기 제한:** 학생당 `PREPARED` 초안은 1개만 허용한다.

**한 응답에 툴 호출이 여러 개 올 때:** Responses API는 응답의 모든 `function_call`에 output이 있어야 다음 요청을 받으므로, 다음 순서로 처리한다.
1. 읽기 툴을 응답에 나온 순서대로 모두 실행해 output을 채운다.
2. 쓰기 툴은 **첫 번째만** Approval Gate로 보낸다(사전 검사 실패면 카드 없이 사유 코드를 output으로 채움).
3. 나머지 쓰기 툴에는 실행하지 않고 `ONE_APPROVAL_AT_A_TIME`을 output으로 채운다. GPT는 승인 결과를 받은 뒤 다시 요청한다.
4. 카드가 떴으면 루프를 멈춘다. [네]/[아니요] 후에는 그 call의 output을 채우고, 대화 저장소에 이미 저장된 다른 output들과 함께 다음 요청을 보낸다.

예: “자리 반납하고 휴학 신청해 줘” → `release_seat`, `apply_academic_application` 동시 요청 → 반납 카드만 표시, 휴학은 `ONE_APPROVAL_AT_A_TIME` → [네] 후 GPT가 휴학을 다시 요청 → 휴학 카드.

**구현 체크리스트:** 세션 학생 = 초안 소유자 확인, `action_id` 멱등 처리, 초안 상태를 **트랜잭션 안에서** 재확인, TOCTOU 재검사, 실행 결과는 DB 재조회로만 판정.

### 6.4 오류 처리

(LLM 한도·자격 오류는 2.1 참고)

| 상황 | 처리 |
|---|---|
| GPT API 오류·타임아웃 | 1회 재시도 후 “일시적으로 응답할 수 없습니다” 고정 문구. 대기 중 초안은 유지 |
| Tool 루프 과다 | 한 턴당 Tool 호출 최대 8회(한 응답의 여러 호출도 각각 센다). 초과 시 중단하고 고정 안내. 장학 전체 확인처럼 반복이 필요한 경우는 일괄 툴로 한 번에 처리한다 |
| 등록되지 않은 Tool·잘못된 인자 | 실행하지 않고 `INVALID_TOOL_CALL`을 GPT에 반환 |
| 타 학생 데이터 요청 | 모든 Tool이 세션 `student_id`만 사용하므로 구조적으로 불가. 인자에 학생 ID를 두지 않음 |

모든 Tool 호출·승인·실행 결과·오류는 `logs/agent-YYYYMMDD.jsonl`에 대화 ID와 함께 기록한다.

---

### 6.5 대화 기록 보관

- 대화 기록(`conversation_id → input 항목 목록`)은 **서버 프로세스 메모리**에 보관한다. 사용자 메시지, 2.1의 완료 항목 선택 규칙으로 수집한 API 출력 항목(반환된 암호화 추론·`function_call`·assistant 메시지), 서버가 만든 `function_call_output`을 **받은·만든 순서 그대로** 원본 형태로 저장하고, 다음 요청의 `input`에 그대로 넣는다. 승인 대기로 루프가 멈췄다가 재개할 때도 같은 목록에 이어 붙인다. 서버를 끄면 대화 기록은 사라지고, 남아 있던 `PREPARED` 승인 초안은 재시작 시 `EXPIRED`로 정리한다.
- 서버를 켜 둔 동안에는 대화가 계속 쌓인다. 시연용이므로 토큰 절약을 위한 기록 잘라내기·요약은 하지 않는다(필요해지면 최근 N턴만 보내도록 `conversations.py`에서 처리).
- 채팅 패널의 **[새 대화]** 버튼과 로그아웃 시 해당 대화를 메모리에서 지운다.
- 대화가 사라져도 신청·발급 등 실제 결과는 DB에 남는다. 사용자는 “내 신청 내역 보여줘”로 다시 조회할 수 있다.
- 대화 보존이 필요해지면 SQLite `conversations` 테이블을 추가한다(현재 범위 밖).

## 7. Mock DB 및 정책 데이터 구조

### 7.1 테이블 — 13개 (상세 스키마는 DB 설계안 v1.1)

| 테이블 | 주요 컬럼/내용 |
|---|---|
| `academic_terms` | 학년도·학기·시작/종료일, 휴·복학 정규 신청기간, 수업일수 1/4선, 성적발표일 |
| `students` | 학생 ID, 학번, 이름, 학과, 학적 상태, 입학 학기, 사용한 휴학 학기 수 |
| `courses` | 개설 강의 ID, 공식 강의명, 과목 코드, 분반, 교수, 시간, 학점 |
| `enrollments` | 학생별 수강 관계 + 최종 성적 (`grades` 테이블 대신) |
| `attendance_records` | 수업 날짜·회차별 출결 원본 |
| `scholarships` | 장학금 ID, 명칭, 대상/기준 학기, 신청 기간, `rule_id` (자격 조건은 `rules/scholarship.json`) |
| `scholarship_applications` | 장학 신청 상태·접수 시간 |
| `academic_applications` | 휴학·복학 신청 상태·처리 시간 |
| `study_rooms` | 열람실 위치·명칭 |
| `study_seats` | 좌석 ID, 창가/콘센트 속성 등 |
| `seat_assignments` | 학생별 발급·반납 이력 |
| `library_operation_days` | 자유열람실 날짜별 운영 예외 (공휴일 휴관, 시험기간 24시간 개방 등) |
| `action_drafts` | 승인 대기 쓰기 Tool 호출, 만료, 승인/실패 상태 |

`grades`(세부 성적 이력)와 `audit_logs`는 MVP에서 두지 않는다. 감사·디버깅 기록은 JSONL 파일 로그로 대신한다(6.4).

**의미 검색용 추가 데이터:** 강의·장학금의 **별칭/검색용 설명**과 검색 문서 캐시를 둔다. 작은 MVP에서는 별도의 DB 테이블 없이 JSON/파이썬 메모리 인덱스로 유지해도 된다.

### 7.2 Mock 데이터 규모

- 가상 학생 12~14명(재학·휴학·학점 우수·학사경고·신입생·편입생·기초생활수급·재수강·중복 신청 등, DB 설계안 7장).
- 장학금 16종(2027-1 대상, 규칙 JSON의 16종과 1:1); 열람실 2곳; 학생당 3~5개 강의.
- RAG 코퍼스: 서경대 규정 9종 223개 조항 + 학사 운영 안내 21개(`SKU-FAQ-*`) = 244개(`chunks.jsonl`). 규정 텍스트는 직접 작성하지 않는다. 운영 안내는 학교 FAQ·공지를 요약한 것이며 각 항목에 원문 URL(`source_url`)을 둔다.
- `demo_date`를 고정해 신청 기간 관련 시나리오 재현.
- 개인정보와 실제 대학 계정은 사용하지 않는다.

### 7.3 정책 파일

```text
policies/
├── README.md
├── chunks.jsonl          # RAG 엔진 입력 (규정 223 + 운영 안내 21)
├── sku_hakchik.md        # 서경대학교 학칙 (2026학년도 요람 기준)
├── sku_exam_grade.md     # 시험 및 성적에 관한 규정
├── sku_leave_return.md   # 휴·복학에 관한 규정
├── sku_scholarship.md    # 장학금 지급 규정 + 별표 1
├── sku_faq_leave_return.md  # 휴·복학 운영 안내 (FAQ·공지·학사일정)
├── sku_faq_academic.md   # 성적·장학·출결·열람실 운영 안내
├── sku_course_registration.md  # 수강신청에 관한 시행세칙 (재수강)
├── sku_academic_warning.md     # 학사경고 및 학사경고 제적에 관한 규정
├── sku_class_operation.md      # 수업 운영에 관한 규정 (출결·유고결석 + 별표)
├── sku_library.md        # 학술정보관 규정 (열람실)
├── sku_readmission_bylaw.md    # 재입학에 관한 시행세칙 (요람)
└── rules/
    ├── leave.json        # 일반휴학·재휴학 판정
    ├── return.json       # 복학 판정
    ├── scholarship.json  # 공통 + 장학금 16종 판정, 신청 방법(AUTO/PORTAL/EMAIL/NOTICE)
    ├── grade.json        # 평점 환산·절사, 재수강·학점포기 제외, 학사경고(예외 포함)
    └── seat.json         # 이용 자격·휴관일·운영시간(학술정보관 규정·운영 안내) + 데모 가정
```

규칙의 `source`는 `chunks.jsonl`의 `policy_id`를 가리킨다. 엔진이 판정 결과를 반환할 때 근거 `policy_id`를 함께 돌려주면, GPT가 “휴·복학에 관한 규정 제6조에 따라…”처럼 판정과 근거를 같이 설명할 수 있다.

---

## 8. REST API와 최소 Mock 포털

### 8.1 포털 최소 화면

1. **데모 로그인:** 가상 학생 계정을 선택하는 화면.
2. **AI 채팅:** 복합 요청, 후속 질문, 상태 표시.
3. **채팅 내 승인 카드:** 쓰기 Tool 요청 시 메시지 안에 대상 요약과 **[네] / [아니요]** 버튼 표시. 처리 후 버튼은 결과 상태(완료·거절·만료·실패)로 바뀐다.
4. **학사 결과:** 성적·장학 자격·강의·출결 표.
5. **검증 화면:** 신청 내역과 좌석 현황에 실제 DB 변경 내용 반영.
6. **Mock 승인 패널 (최소):** 지도교수·학과장 역할로 휴·복학 신청 승인/반려, `demo_date` 변경·학기 전환, 데모 DB 리셋.

### 8.2 API

API 상세(엔드포인트, 요청·응답 형식, 에러 코드, 승인 카드 스키마)는 **`API_SPEC.md`**를 따른다. 요약:

- **조회 API (메뉴 경로):** `/api/me/...`, `/api/scholarships`, `/api/study-rooms` — GPT 툴과 같은 서비스 함수를 공유하며 메뉴는 조회 전용.
- **채팅 API:** `POST /api/chat`, `GET /api/chat/{id}` — 응답에 텍스트·툴 활동·승인 카드 메시지 포함.
- **승인 카드 API:** `POST /api/actions/{id}/confirm`([네]), `/decline`([아니요]) — 실행 후 GPT 루프 재개.
- **Mock 승인 API:** `/api/admin/*` — 지도교수·학과장 역할의 휴·복학 승인/반려, `demo_date` 변경, 리셋. 로컬 데모 전용.

---

## 9. 권장 프로젝트 디렉터리

실제 저장소 구조다. `(예정)`은 아직 없는 파일·폴더이며 괄호 안은 담당 백로그 ID다. 여기에 없는 위치가 필요하면 먼저 이 장을 갱신한다. 

```text
campus-ai-agent/
├── frontend/                    # React + Vite + TypeScript 포털 (F-01~05), Node 24. 소스는 공유, 빌드 산출물(dist/)·node_modules/는 git 제외
│   └── src/
│       ├── pages/               # 메뉴 화면 (F-02), Mock 승인 패널 (F-04)
│       ├── components/          # 포털 레이아웃, 채팅 패널·승인 카드 (F-01, F-03), 공용 컴포넌트
│       ├── api/                 # /api 호출과 응답 타입 (API_SPEC)
│       └── styles/              # 전역·포털 스타일
├── backend/
│   ├── main.py                  # FastAPI 앱, 라우터 연결 (예정)
│   ├── api/                     # REST 라우터 (예정, P-01~03): API_SPEC 10장 구성
│   │   └── demo.py · me.py · scholarships.py · study_rooms.py · chat.py · actions.py · admin.py
│   ├── agent/
│   │   ├── orchestrator.py      # GPT ↔ Tool 호출 루프, 일시 정지/재개 (A-01)
│   │   ├── ports.py             # 엔진 의존 포트: ModelPort, ContextProvider, ToolAccess, ApprovalPort
│   │   ├── conversation.py      # 대화·턴·툴 호출 값 객체 (메모리 전용)
│   │   ├── conversations.py     # 대화 기록 메모리 저장소, 출력 항목 원본·순서 보관 (6.5)
│   │   ├── llm_client.py        # LLM 어댑터 (chatgpt_plan / api_key), done 원형 보존·completed 완료 확인 (A-04)
│   │   ├── chatgpt_auth.py      # Sign in with ChatGPT 로그인·토큰 갱신 (로컬 1회 로그인)
│   │   ├── (툴 레지스트리)       # 툴 16개 스키마·설명문, requires_approval 플래그 (예정, A-02a)
│   │   ├── approval_gate.py     # ApprovalPort 구현: 쓰기 Tool 보류, 승인 카드, confirm/decline, 만료·SUPERSEDED (예정, G-01~03)
│   │   ├── tool_services.py     # 툴 16개 ↔ 서비스 함수: 읽기 핸들러, 쓰기 툴 사전 검사·실행 함수 표 (A-02b)
│   │   └── runtime_context.py   # ContextProvider 구현: instructions에 붙일 데모 날짜·학기 컨텍스트 (A-02b)
│   ├── rules/
│   │   ├── validators.py        # 규칙 JSON 무결성·source 검증 (B-03)
│   │   └── (판정 함수)           # rules.check_* — 장학·휴복학·좌석·취소 사전 검사 (예정, S-03~05)
│   ├── services/
│   │   ├── contracts.py         # 서비스 계약: ServiceContext, ServiceError, 반환 타입, Protocol (B-04, API_SPEC 4.0)
│   │   ├── (계약 모듈)           # students · terms · grades · courses · attendance · scholarships · applications · seats (예정, B-05·S-01~05)
│   │   └── (데모 설정 저장소)     # demo_date·seat_operation_check 읽기·쓰기·기본값 복원 (예정, B-05, DB_SPEC 7장)
│   ├── nlp/                     # 한국어 토큰화, BM25, 임베딩, RRF, 학칙 검색, Entity Resolver (예정, N-01~06)
│   └── db/
│       ├── schema.sql           # DB_SPEC 4장 DDL 13개 테이블
│       ├── schema.py            # DDL 실행 (B-01)
│       ├── session.py           # SQLAlchemy 엔진 (foreign_keys, BEGIN IMMEDIATE, busy_timeout) (B-01)
│       ├── seed.py              # 시드 적재·검증 (B-02)
│       └── seed_data.py         # 가상 시드 데이터 (B-02)
├── policies/                    # 규정 코퍼스·규칙 JSON (7.3)
├── scripts/
│   ├── seed.py                  # 시드 DB 생성
│   ├── reset.py                 # 데모 DB 초기화
│   ├── chatgpt_login.py         # ChatGPT 로그인·상태 확인
│   ├── smoke_llm_adapter.py     # LLM 어댑터 실호출 점검 (명시적 실행만)
│   └── diagnose_reasoning_roundtrip.py  # A-04b 진단
├── tests/                       # unit / contract / integration: 업무, 권한, 승인 게이트, 좌석 동시성, E2E 데모 시나리오
├── specs/                       # 기능별 Spec Kit 산출물 (spec·plan·tasks)
├── .specify/                    # Spec Kit 설정, 헌장(memory/constitution.md)
├── docs/                        # 기준 문서 (SPEC, DB_SPEC, API_SPEC, backlog)
├── var/                         # 실행 중 데모 설정 demo_settings.json (예정, git 제외)
├── logs/                        # JSONL 에이전트 로그 (예정, git 제외)
├── .env.example                 # LLM_BACKEND, 토큰 파일 경로 등 항목 예시; 실제 비밀값 미포함
├── .gitignore                   # .env, ChatGPT 토큰 파일, logs/, DB 파일, 빌드 산출물 제외
├── .gitattributes               # 줄바꿈 LF 고정 (.ps1·.bat은 CRLF)
├── AGENTS.md                    # 작업 규칙
└── README.md                    # 설치 순서
```

규칙·코퍼스는 루트 `policies/`에 있으며 `backend/` 아래에 두지 않는다. 승인 실행·관리 기능은 별도 `actions/`·`admin/` 폴더 없이 `agent/approval_gate.py`와 `api/actions.py`·`api/admin.py`, 서비스 계약 모듈로 나눈다.
s
`.env`에 있는 GPT API 키를 프런트엔드나 저장소에 노출하지 않는다.

`rules.check_*`는 `backend/rules/` 아래 도메인별 파일에 구현하고 `backend/rules/__init__.py`에서 다시 내보낸다(from backend import rules)

---

## 10. 한 달 개발 로드맵

| 주차 | 우선 구현 | 완료 기준 |
|---|---|---|
| **1주차** | Mock DB·시드/리셋 스크립트, 규칙 JSON 검토, 업무 서비스 5개, Rule Engine, Tool 인터페이스 | GPT 없이 Python 서비스 함수로 조회·자격 검사·쓰기 실행 가능 |
| **2주차** | GPT Tool Calling + Agent 루프, 조회 Tool 전부, 최소 채팅 UI, BM25/임베딩 검색 1차 | 자연어로 성적·출결·장학 조회 및 학칙 근거 설명 가능 |
| **3주차** | **승인 게이트**(일시 정지/재개, 승인 카드, confirm/decline), 쓰기 Tool 5개, Entity Resolver, Mock 승인 패널 | 5개 업무가 승인 카드를 거쳐 끝까지 동작 |
| **4주차** | Hybrid/RRF 연결, 오류 처리, E2E 데모 시나리오 테스트, UI 마무리, 데모 리허설 | 리셋 → 시나리오 전체 시연이 반복 실행해도 같은 결과 |

**우선순위:** `DB/업무 안정성 → GPT Tool Calling → 승인 게이트 → 직접 구현 NLP 검색 → UI 다듬기`.

일정이 밀리면 **Hybrid/RRF는 BM25 또는 임베딩 단독으로, 승인 패널은 스크립트로** 줄인다. 5개 업무와 승인 게이트는 유지한다.

---

## 11. 완료 기준(Definition of Done)

### 기능

- [ ] 자연어로 5개 필수 업무에 접근할 수 있다.
- [ ] 성적·강의·출결은 로그인 학생의 Mock DB 값으로만 응답한다.
- [ ] 장학금과 휴·복학의 신청 자격은 Python 규칙 엔진에서 검증한다.
- [ ] 모든 쓰기 작업은 **채팅 내 승인 카드의 [네] 클릭 후에만** 실행되고, 채팅 텍스트로는 실행되지 않는다.
- [ ] [아니요]·만료·새 메시지 입력 시 DB가 바뀌지 않고 GPT가 상황에 맞게 이어서 응답한다.
- [ ] 신청·발급 성공은 DB 재조회로 증명하며, 실패 시 성공으로 말하지 않는다.
- [ ] 좌석 반납과 `PENDING` 신청 취소가 대화로 가능하다.
- [ ] 타인 정보 접근, 중복 신청, 좌석 중복 발급을 차단한다.
- [ ] 대신 실행할 수 없는 요청(군휴학, 성적우수장학금 신청, 보훈장학금 등)은 거절로 끝내지 않고 신청 방법·서류·제출처를 안내한다.
- [ ] 5개 도메인 밖 질문에는 지원 범위 밖이라고 일관되게 답한다.
- [ ] 평점은 소수점 셋째 자리 절사로 계산하고 재수강 이전 성적·학점포기 과목을 제외한다.
- [ ] “이번 학기”·“다음 학기”가 `demo_date` 기준 학기 ID로 정확히 해석된다(데모 날짜를 바꿔도).
- [ ] 승인 대기 후 재개한 대화가 추론 항목 누락 오류 없이 이어진다.

### NLP 기술 요소

- [ ] 직접 구현한 **BM25 검색**과 **임베딩 기반 의미 검색**이 동작한다.
- [ ] **Hybrid/RRF 검색**으로 학칙 근거를 반환하고 규정 ID·버전을 명시한다.
- [ ] “AI개론” 같은 별칭을 실제 `course_id`로 매핑하고, 모호하면 후보를 제시해 사용자 선택을 받는다.

### 시연

- [ ] Mock 포털 채팅창에서 요청 → 도구 선택 → 실제 DB 조회가 시연된다.
- [ ] 승인 카드 → [네] → 실행 → DB 상태 갱신이 화면에서 확인된다.
- [ ] 휴학 신청 → 지도교수·학과장 승인(Mock) → 학기 전환 → 학적 변경까지 한 흐름으로 시연된다.
- [ ] 휴학 중인 학생의 휴학 요청은 재휴학으로 처리되고, 연속 2년 초과 시 거부된다.
- [ ] 학칙 설명에 근거 규정·조항(`policy_id`)이 표시된다.
- [ ] 지원하지 않는 휴학 유형(군입대·창업 등)을 요청하면 조항을 안내하고 신청은 진행하지 않는다.
- [ ] 리셋 후 동일 시나리오를 재실행할 수 있다.

---

## 12. 최종 아키텍처 결론

**프로젝트명:** 자연어 기반 학사 행정 AI 에이전트  
**목표:** 5개 업무를 자연어로 끝까지 수행하는 완성된 에이전트  
**필수 업무:** 성적 조회 / 장학금 자격 확인·신청 / 휴학·복학 신청 / 열람실 좌석 발급·반납 / 강의·출결 조회  
**언어 이해:** GPT API — 자연어 해석, 대화, 복합 명령, Tool Calling  
**직접 구현 NLP:** BM25 + Sentence Embedding + Hybrid Retrieval / 학칙 RAG / 학사 개체 의미 매칭  
**업무 실행:** FastAPI Agent Engine + 등록된 Python Tools + Rule Engine + **승인 게이트** + Action Verification  
**데이터:** SQLite Mock DB(13개 테이블) + 서경대 실제 규정 코퍼스(`chunks.jsonl`) + 근거 조항이 연결된 규칙 JSON  
**UI:** 로컬에서 실행하는 최소 포털 프로토타입 + 채팅 내 승인 카드  
**파인튜닝:** 제외

> **최종 원칙:** GPT는 *요청을 이해하고 도구 실행을 요청*한다. 읽기는 바로 실행하고, 쓰기는 **사용자의 버튼 승인**을 받아야만 실행한다. 업무 조건은 Rule Engine이, 데이터 무결성은 SQLite가 보장한다. 학칙과 학사 개체의 정확한 검색·연결은 우리가 구현한 NLP 모듈이 담당한다.
