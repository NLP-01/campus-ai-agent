# 자연어 기반 학사 행정 AI 에이전트 — Mock DB 설계안

> **버전:** DB v1.7 (2026-12-08)  
> **관련 설계:** `SPEC.md` (아키텍처: GPT + NLP 검색 + 승인 게이트) · `API_SPEC.md` (REST API·서비스 계약)  
> **v1.7 변경:** 3.2에 `registered_semesters` 중복 증가 방지 기준(`PRAGMA user_version`) 명시, 좌석 예시 ID를 시드 값으로 수정.  
> **v1.6 변경:** 7장에 데모 설정 저장 방식 명시(`DEMO_DATE_DEFAULT` 기본값, `var/demo_settings.json`에 `demo_date`·`seat_operation_check` 저장, 리셋 시 삭제), 관련 설계 참조를 `SPEC.md`·`API_SPEC.md`로 정리.  
> **v1.5 변경:** 교차 검증 반영. 장학금 16종을 규칙 JSON과 1:1로 시드(대상 2027-1), 학생별 기준학기·`target_semester_no`·`PENDING_GRADES` 판정 정의, 정규학기 8학기 공통 조건, 복학 예정자 장학 판정, 재휴학은 정규 신청기간만, 휴학생 시드에 반영된 휴학 신청 기록 필수, 열람실 운영일 예외 테이블 `library_operation_days` 추가(13개), 시나리오·테스트 갱신.  
> **v1.4 변경:** 성적·장학·출결·열람실 도메인 보강. `students`에 등록 학기 수·소득구간(가상), `enrollments`에 재수강 표시·평점 제외 사유·데모용 예정 성적, `academic_terms`에 성적발표일, `scholarships`에 신청 방법 추가. 평점 소수 셋째 자리 절사, 학사경고 예외, 장학 시나리오를 신청형(면학A장학금)으로 교체, 좌석 이용 자격(재학·휴학생)·운영시간 반영.  
> **v1.3 변경:** 학교 FAQ·공지·2026 학사일정 반영. `academic_terms`에 휴·복학 신청 시작일·종료일·수업일수 1/4선 추가, `students`에 입학 유형·최근 입학 학기·연속 휴학 학기 수 추가, `academic_applications`에 휴학 구분(일반휴학/재휴학) 추가, 재휴학 신청 지원, 승인 주체를 지도교수·학과장(Mock)으로 표기, 시나리오·테스트 갱신.  
> **v1.2 변경:** 학칙을 서경대 실제 규정 코퍼스로 전환. `scholarships`의 자격 조건 컬럼을 제거하고 `rule_id`로 규칙 JSON을 참조, 휴학 신청을 일반휴학 1학기로 제한(`requested_semesters = 1`), 성적 환산을 학칙 제50조 기준으로 명시, 관리자 승인 시 학적 반영 조건 보완, 시나리오·테스트 추가.  
> **v1.1 변경:** 승인 게이트 방식에 맞춰 `action_drafts` 확장(`conversation_id`, `call_id`, `error_code`, 상태·작업 유형 추가, 학생당 대기 초안 1개), 좌석 반납·신청 취소 흐름 추가, 휴·복학 학적 반영 시점 확정, SQLAlchemy 트랜잭션·시계 기준 명시, Tool 이름을 아키텍처 v3와 통일.  
> **DBMS:** SQLite 3 / Python SQLAlchemy  
> **환경:** 실제 학교 시스템과 연동하지 않는 로컬 데모  
> **범위:** 5개 필수 업무 + `attendance_records` 포함 **총 13개 테이블**  
> **주의:** 학생·강의·성적·신청·좌석 데이터는 **시연용 가상 데이터**다. 학칙(2026학년도 요람)과 시험·성적·휴·복학·장학 규정(규정집 2024. 9. 1. 기준)의 실제 조항을 `policies/`에 두고 참조하며, 규정에 없는 값은 규칙 JSON에 `DEMO_ASSUMPTION`으로 표시한다.

---

## 1. 설계 목적과 범위

학생의 자연어 요청을 GPT 에이전트가 도구 호출 요청으로 변환하면, Python 백엔드가 Mock DB의 데이터를 읽고 검증한다. DB를 바꾸는 쓰기 Tool은 **채팅 내 승인 카드의 [네] 클릭 후에만** 실행한다. GPT에는 임의 SQL 실행 권한을 제공하지 않는다.

| 필수 업무 | 읽는 데이터 | 쓰는 데이터 | 비고 |
|---|---|---|---|
| 성적 조회·확인 | 학생, 학기, 강의, 수강·성적 | 없음 | 평점은 Python에서 계산 |
| 장학금 자격 확인·신청 | 학생, 성적, 장학금 조건, 신청 내역 | 장학금 신청·취소 | 지원 자격 ≠ 수혜 확정 |
| 휴학·복학 자격 확인·신청 | 학생 학적, 학기, 기존 신청, 외부 학칙 | 학사 신청·취소, (학기 전환 시) 학적 | 접수·승인·학적 반영 분리 |
| 열람실 좌석 발급·반납 | 학생, 열람실, 좌석, 활성 발급 | 좌석 발급·반납 | 동시 중복 발급 차단 |
| 강의·출결 조회 | 학생, 강의, 수강, 출결 기록 | 없음 | `attendance_records`가 출결 원본 |

**범위 밖:** 졸업 판정, 수강신청, 실제 학생 인증, 일별 수업 시간표, 수업별 세부 평가·시험 점수, 장학금 지급 처리, 관리자용 정식 포털.

### 아키텍처 문서와의 관계

아키텍처 v2는 확장형으로 `grades`, `audit_logs`까지 별도 테이블로 제안했으나, 아키텍처 v3에서 **이 문서의 테이블안(현재 13개)으로 통일**했다. 정리 내용은 다음과 같다.

- `academic_terms`: 앞선 대화의 `terms`와 **같은 학기 마스터 테이블**이다. 아키텍처의 이름으로 통일했다. 휴·복학 정규 신청기간·수업일수 1/4선·성적발표일 같은 학사일정 값은 이 테이블에 두고, 판정 조건(기간 계산식)은 규칙 JSON에 둔다.
- `enrollments.grade_code`: MVP에서는 별도 `grades` 테이블을 두지 않고 최종 성적을 수강 관계에 보관한다. 여러 번의 성적 변경 이력을 요구하면 `grades`를 분리한다.
- `attendance_records`: 수업 날짜·회차별 출결 **원본**이며 `enrollments`에 출석·지각·결석 누적 카운트를 중복 저장하지 않는다.
- `action_drafts`: 앞선 대화의 `pending_actions`와 **같은 승인 대기 작업**이다. v1.1부터 GPT의 쓰기 Tool 호출 하나(`call_id`)와 1:1로 대응한다.
- `audit_logs`: MVP에서 두지 않는다. Tool 호출·승인·실행·오류는 **JSONL 파일 로그**(`logs/agent-YYYYMMDD.jsonl`)로 기록한다. `action_drafts`만으로 전체 감사 이력을 대체할 수는 없다.

---

## 2. 13개 테이블 총괄

| 번호 | 테이블 | 주요 역할 | 분류 |
|---:|---|---|---|
| 1 | `academic_terms` | 학년도 및 학기 마스터 | 공통 |
| 2 | `students` | 가상 학생·학적 상태 | 공통 |
| 3 | `courses` | 학기별 개설 강의 | 성적/강의 |
| 4 | `enrollments` | 학생의 수강 관계 및 최종 성적 | 성적/강의 |
| 5 | `attendance_records` | 수업 날짜·회차별 출결 기록 | **출결 원본** |
| 6 | `scholarships` | 장학금 종류·지원 조건·기간 | 장학금 |
| 7 | `scholarship_applications` | 장학금 신청 상태 | 장학금 |
| 8 | `academic_applications` | 휴학·복학 신청 상태 | 학적 |
| 9 | `study_rooms` | 열람실 정보 | 좌석 |
| 10 | `study_seats` | 열람실별 좌석과 속성 | 좌석 |
| 11 | `seat_assignments` | 학생별 좌석 발급·반납 | 좌석 |
| 12 | `action_drafts` | 승인 대기 중인 쓰기 Tool 호출·승인/실행 상태 | Agent |
| 13 | `library_operation_days` | 자유열람실 날짜별 운영 예외(공휴일 휴관, 시험기간 24시간 개방 등) | 좌석 |

### ERD (Mermaid)

```mermaid
erDiagram
    ACADEMIC_TERMS ||--o{ STUDENTS : admission_and_entry_term
    ACADEMIC_TERMS ||--o{ COURSES : opens
    ACADEMIC_TERMS ||--o{ SCHOLARSHIPS : target_and_basis
    ACADEMIC_TERMS ||--o{ ACADEMIC_APPLICATIONS : target
    STUDENTS ||--o{ ENROLLMENTS : registers
    COURSES ||--o{ ENROLLMENTS : includes
    ENROLLMENTS ||--o{ ATTENDANCE_RECORDS : records
    STUDENTS ||--o{ SCHOLARSHIP_APPLICATIONS : applies
    SCHOLARSHIPS ||--o{ SCHOLARSHIP_APPLICATIONS : accepts
    STUDENTS ||--o{ ACADEMIC_APPLICATIONS : submits
    STUDY_ROOMS ||--o{ STUDY_SEATS : has
    STUDY_SEATS ||--o{ SEAT_ASSIGNMENTS : assigned
    STUDENTS ||--o{ SEAT_ASSIGNMENTS : receives
    STUDENTS ||--o{ ACTION_DRAFTS : prepares
    LIBRARY_OPERATION_DAYS {
        TEXT op_date PK
        TEXT mode
    }
```

**읽는 법:** `ENROLLMENTS`는 학생↔강의의 N:M 관계를 해소하며, `ATTENDANCE_RECORDS`는 특정 학생이 특정 강의를 수강한 기록에 종속된다. 학칙 전문은 이 ERD에 포함하지 않는다.

---

## 3. 주요 컬럼 명세

### 3.1 공통·성적·출결

| 테이블 | 컬럼 (형식) | 주요 제약 / 의미 |
|---|---|---|
| `academic_terms` | `term_id TEXT PK`, `academic_year INTEGER`, `semester INTEGER`, `start_date TEXT`, `end_date TEXT`, `leave_return_apply_start TEXT`, `leave_return_apply_end TEXT`, `quarter_line_date TEXT`, `grade_release_date TEXT` | 학기 ID 예: `2026-2`, 연도·학기 유일. 휴·복학 정규 신청기간과 수업일수 1/4선은 학사일정 값 |
| `students` | `student_id INTEGER PK`, `student_no TEXT`, `name TEXT`, `department TEXT`, `admission_term_id TEXT FK`, `admission_type TEXT`, `entry_term_id TEXT FK`, `academic_status TEXT`, `registered_semesters INTEGER`, `leave_semesters_used INTEGER`, `consecutive_leave_semesters INTEGER`, `income_bracket TEXT` | 학번 유일, 학적: `ENROLLED` / `ON_LEAVE` / `GRADUATED`. 입학 유형: `NEW`(신입) / `TRANSFER`(편입) / `READMISSION`(재입학). `entry_term_id`는 가장 최근에 들어온(입학·편입·재입학) 학기 |
| `courses` | `course_id INTEGER PK`, `term_id TEXT FK`, `course_code TEXT`, `section TEXT`, `course_name TEXT`, `professor_name TEXT`, `credits INTEGER`, `schedule_text TEXT` | `(학기, 과목코드, 분반)` 유일 |
| `enrollments` | `enrollment_id INTEGER PK`, `student_id INTEGER FK`, `course_id INTEGER FK`, `grade_status TEXT`, `grade_code TEXT`, `is_retake INTEGER`, `gpa_excluded_reason TEXT`, `pending_grade_code TEXT` | `(학생, 개설강의)` 유일, 미확정 성적은 NULL |
| `attendance_records` | `attendance_id INTEGER PK`, `enrollment_id INTEGER FK`, `session_date TEXT`, `session_no INTEGER`, `status TEXT`, `recorded_at TEXT` | `(수강, 날짜, 회차)` 유일, `PRESENT/LATE/ABSENT/EXCUSED` |

`attendance_records`의 `session_no`는 하루에 같은 과목의 수업이 두 번 열릴 수도 있다는 상황을 표현한다. 단순 MVP에서는 항상 `1`로 넣어도 된다.

**성적 계산 규칙** (`policies/rules/grade.json`):
- 환산: 학칙 제50조(`SKU-HAKCHIK-050`) A+=4.5, A0=4.0, B+=3.5, B0=3.0, C+=2.5, C0=2.0, D+=1.5, D0=1.0, F=0.0.
- 평점평균 = 평점계 ÷ 수강신청학점. **소수점 둘째 자리까지 구하고 셋째 자리 이하는 절사**한다(`SKU-GRADE-008`). 반올림하면 장학 기준선(3.0 등) 근처에서 판정이 달라질 수 있다.
- F는 분모(수강신청학점)에 포함하고 취득학점에서는 제외한다. `ONGOING` 과목은 계산에서 제외한다.
- `gpa_excluded_reason`이 있는 기록은 계산에서 제외한다: `RETAKEN`(재수강으로 N/A 처리된 이전 성적, `SKU-SUGANG-009`), `FORFEITED`(학점포기, `SKU-FAQ-014`). 재수강한 새 기록은 `is_retake=1`로 표시해 성적표에 "R"을 붙인다.
- P/NP 과목은 MVP에서 지원하지 않는다.
- 학사경고: 학기 평점평균 1.6 미만. 단, **9차 학기 이상 등록자 중 그 학기 10학점 미만 신청자는 제외**(`SKU-WARN-002`).

### 3.2 장학금·휴복학

| 테이블 | 컬럼 (형식) | 주요 제약 / 의미 |
|---|---|---|
| `scholarships` | `scholarship_id INTEGER PK`, `name TEXT`, `target_term_id TEXT FK`, `basis_term_id TEXT FK`, `application_method TEXT`, `application_start TEXT`, `application_end TEXT`, `rule_id TEXT` | 장학 대상 학기와 자격 평가 기준 학기를 **별도 지정**. 자격 조건은 DB에 두지 않고 `rule_id`로 `rules/scholarship.json` 참조 |
| `scholarship_applications` | `application_id INTEGER PK`, `student_id INTEGER FK`, `scholarship_id INTEGER FK`, `status TEXT`, `applied_at TEXT`, `decided_at TEXT` | `(학생, 장학금)` 유일; 제출·심사 상태 추적 |
| `academic_applications` | `application_id INTEGER PK`, `student_id INTEGER FK`, `target_term_id TEXT FK`, `application_type TEXT`, `leave_kind TEXT`, `requested_semesters INTEGER`, `reason TEXT`, `status TEXT`, `applied_at TEXT`, `decided_at TEXT`, `applied_to_status_at TEXT` | `LEAVE`/`RETURN`. `LEAVE`의 `leave_kind`: `GENERAL`(일반휴학, 재학생) / `RE_LEAVE`(일반휴학 후 재휴학, 휴학생). 항상 1학기. 신청 접수·승인·학적 반영 분리 |

**자격 조건을 DB에서 뺀 이유:** 실제 규정의 조건은 장학금마다 형태가 다르다(성적우수: 취득학점 15·평점 3.0, 8학기 예외 12학점 / 성적향상: 이전 학기 대비 0.5 향상). 컬럼 몇 개로 표현할 수 없고, DB와 JSON에 이중으로 두면 어긋나므로 **규칙 JSON을 단일 기준**으로 한다.

장학금 검증에서는 **학생별 기준학기**의 확정 성적만 사용한다(성적향상장학금은 그 이전 등록 학기 성적도 사용). 학생별 기준학기는 `basis_term_id` 이하에서 학생이 마지막으로 수강 기록을 가진 학기다. 보통 `basis_term_id`와 같고, 복학 예정자는 휴학 직전 학기가 된다. 기준학기 성적이 아직 확정 전이면(`demo_date` < 성적발표일) 성적 조건은 판정하지 않고 `PENDING_GRADES`로 둔다. 기준학기가 아예 없으면(입학 학기가 대상) 규칙의 `first_term_policy`를 따른다.

**“몇 학기째”의 기준 (`target_semester_no`):** 장학 판정은 장학금을 **받을 학기**가 몇 번째 등록 학기인지로 본다. 대상 학기가 현재 학기이고 재학 중이면 `registered_semesters`, 다음 학기(복학 예정 포함)면 `registered_semesters + 1`이다. 정규학기 초과 미지급(`SKU-SCHOLAR-016`, 8학기), 성적우수 8학기 12학점 예외, 면학A 8학기 이내가 모두 이 값을 쓴다. `registered_semesters`는 현재 학기까지 등록한 학기 수이며, 편입생은 인정 학기(3학년 편입 = 4)를 포함해 시드한다.

**학적 이력의 범위:** 학기별 등록 순번·학적 이력은 저장하지 않고 현재 카운터만 둔다. 따라서 지난 학기들의 학사경고(9차 학기 예외 포함)를 다시 계산하거나 연속·통산 휴학 횟수를 이력으로 검증하지 않는다. 학사경고는 성적 조회 대상 학기 단위로만 표시한다. 장학금 신청 가능한 **자격**과 실제 **선발/지급**은 다르므로, `APPROVED`도 데모상 심사 승인일 뿐 지급을 의미하지 않는다.

휴학·복학의 `status`는 `PENDING`, `APPROVED`, `REJECTED`, `CANCELLED`이다. **학적 반영 시점은 다음으로 확정한다.**

- `PENDING`, `APPROVED` 상태 모두 `students.academic_status`를 바꾸지 않는다.
- `demo_date`가 `target_term_id`의 `start_date` 이상이 되면 `apply_term_transitions(demo_date)`가 `APPROVED` 신청을 반영한다.
  - `LEAVE`(`GENERAL`) → `ON_LEAVE`, `leave_semesters_used += 1`, `consecutive_leave_semesters = 1`
  - `LEAVE`(`RE_LEAVE`) → `ON_LEAVE` 유지, `leave_semesters_used += 1`, `consecutive_leave_semesters += 1`
  - `RETURN` → `ENROLLED`, `consecutive_leave_semesters = 0`
- 같은 함수가 **성적 확정**도 처리한다: `demo_date`가 학기의 `grade_release_date` 이상이 되면 그 학기 `ONGOING` 수강 기록 중 `pending_grade_code`가 있는 것을 `FINALIZED`로 바꾸고 `grade_code`에 옮긴다. 학기 전환 시 `registered_semesters`도 1 늘린다(재학 상태로 새 학기를 시작한 학생만). 같은 학기를 두 번 세지 않도록 마지막으로 센 학기의 시작일(`YYYYMMDD` 정수)을 SQLite `PRAGMA user_version`에 기록한다. 이 값은 트랜잭션과 함께 롤백되고, 리셋(DB 재생성) 시 0이 된다. 0이면 시드 기준(강의 기록이 있는 마지막 학기까지 센 상태)으로 본다.
- 반영 여부를 다시 계산하지 않도록 `academic_applications.applied_to_status_at`에 반영 시각을 기록한다.
- `apply_term_transitions()`는 Mock 승인 패널의 `demo_date` 변경 시와 **승인 직후**에 호출되며 멱등이다(이미 반영된 신청은 건너뜀). 따라서 이미 시작된 학기를 대상으로 한 휴학은 승인 즉시 반영된다.

**승인 주체:** 실제 학교는 `학생 신청 → 지도교수·학과(부)장 승인 → 완료` 순서다(`SKU-FAQ-006`). 데모에서는 Mock 승인 패널이 지도교수·학과장 역할을 한다.

**신청 범위:** 실제 서경포털에서 온라인으로 신청할 수 있는 **일반휴학, 일반휴학 후 재휴학, 일반 복학**만 지원한다. 휴학 구분(`GENERAL`/`RE_LEAVE`)은 GPT가 아니라 서버가 학적 상태로 정한다(재학 → 일반휴학, 휴학 중 → 재휴학). 군입대·대체·군제대 후 재휴학·질병·출산·창업휴학과 군제대 복학은 대면·이메일 제출 대상이므로 DB에 기록하지 않고 RAG로 절차·서류·장소만 안내한다.

**모델링하지 않는 것:** 미복학·미등록 제적, 졸업예정자 신청 제한(학위수여일 이후 신청)은 상태로 다루지 않고 안내만 한다.

휴·복학 판정 기준(재학/휴학 상태, 통산 10학기, 입학학기 불가, 개시 90일 이후 불가, 신청 기간)은 `policies/rules/leave.json`·`return.json`에 근거 조항과 함께 둔다. 학생은 `PENDING` 신청만 취소할 수 있다.

### 3.3 열람실·에이전트 작업

| 테이블 | 컬럼 (형식) | 주요 제약 / 의미 |
|---|---|---|
| `study_rooms` | `room_id INTEGER PK`, `name TEXT`, `location TEXT`, `enabled INTEGER` | 이용 가능한 열람실 |
| `study_seats` | `seat_id INTEGER PK`, `room_id INTEGER FK`, `seat_no TEXT`, `is_window INTEGER`, `has_outlet INTEGER`, `enabled INTEGER` | `(열람실, 좌석번호)` 유일; 창가·콘센트 속성 |
| `seat_assignments` | `assignment_id INTEGER PK`, `student_id INTEGER FK`, `seat_id INTEGER FK`, `assigned_at TEXT`, `released_at TEXT` | `released_at IS NULL`이면 활성 발급 |
| `action_drafts` | `action_id TEXT PK`, `student_id INTEGER FK`, `conversation_id TEXT`, `call_id TEXT`, `action_type TEXT`, `payload_json TEXT`, `status TEXT`, `created_at TEXT`, `expires_at TEXT`, `decided_at TEXT`, `result_entity_id INTEGER`, `error_code TEXT` | `PREPARED → CONFIRMED / CANCELLED / SUPERSEDED / EXPIRED / FAILED`, 학생당 `PREPARED` 1개 |

`seat_assignments`는 **활성 좌석당 1명**, **학생당 활성 좌석 1개**를 부분 유일 인덱스로 강제한다. 반납 시 `released_at`을 채운다.

| 테이블 | 컬럼 (형식) | 주요 제약 / 의미 |
|---|---|---|
| `library_operation_days` | `op_date TEXT PK`, `mode TEXT`, `note TEXT` | `CLOSED`(휴관) / `OPEN`(06:00~23:00) / `OPEN_24H`(24시간). 행이 없는 날은 기본값: 토·일 `CLOSED`, 평일 `OPEN` |

**운영일 판정:** 학술정보관 규정 제18조(휴관일: 토요일·법정공휴일)와 운영 안내(`SKU-FAQ-021`: 토·일·공휴일 휴관, 상황에 따라 탄력 운영, 시험기간 등 공지 시 24시간 개방)에 따라, 기본 규칙은 코드에 두고 날짜별 예외만 이 테이블에 둔다. 공휴일은 `CLOSED` 행으로, 시험기간 24시간 개방이나 주말 임시 개방은 `OPEN_24H`/`OPEN` 행으로 넣는다. 판정 날짜는 `demo_date`, 시각은 서버 KST 현재 시각이다.

**`action_drafts` 상태 의미**

| 상태 | 발생 조건 | GPT에 전달하는 Tool 결과 |
|---|---|---|
| `PREPARED` | 쓰기 Tool 호출을 Approval Gate가 보류, 승인 카드 표시 | (대기 — 루프 정지) |
| `CONFIRMED` | [네] 클릭 후 실행·재조회 성공 | `SUCCESS` + 재조회한 레코드 |
| `CANCELLED` | [아니요] 클릭 | `USER_DECLINED` |
| `SUPERSEDED` | 승인 대기 중 사용자가 새 메시지 입력 | `USER_SUPERSEDED` |
| `EXPIRED` | `expires_at` 경과 후 확정 시도 또는 정리 작업 | `EXPIRED` |
| `FAILED` | [네] 이후 재검사·제약 위반으로 실행 실패 | `FAILED` + `error_code` |

`payload_json`에는 Approval Gate가 검증한 입력만 저장한다(학생 ID 제외 — 학생은 세션에서 확인). 승인 카드 문구도 이 `payload_json`으로 서버가 렌더링한다. `call_id`는 GPT Responses API의 function call ID이며, 실행 결과를 `function_call_output`으로 돌려줄 때 사용한다.

---

## 4. 실행 가능한 SQLite DDL

아래 SQL은 새 SQLite DB에서 순서대로 실행할 수 있다. 애플리케이션 시작 시 `PRAGMA foreign_keys = ON`을 **연결마다** 설정해야 한다. 날짜/시간은 서비스 계층에서 ISO 8601 형식으로 검증한다.

**시계 기준 (두 가지를 섞지 않는다)**

| 용도 | 기준 | 예 |
|---|---|---|
| 기록 시각 | 실제 시각, UTC `CURRENT_TIMESTAMP` | `applied_at`, `assigned_at`, `created_at` |
| 승인 카드 만료 | 실제 시각, UTC (`created_at + 5분`) | `action_drafts.expires_at` |
| 업무 규칙 판단 | 서버 설정의 `demo_date` (KST 날짜) | 장학금·휴학 신청 기간, 대상 학기, 학기 전환 |

```sql
PRAGMA foreign_keys = ON;

-- 1. 학기
CREATE TABLE academic_terms (
    term_id       TEXT PRIMARY KEY,         -- 예: '2026-2'
    academic_year INTEGER NOT NULL CHECK (academic_year >= 2020),
    semester      INTEGER NOT NULL CHECK (semester IN (1, 2)),
    start_date    TEXT NOT NULL,
    end_date      TEXT NOT NULL,
    leave_return_apply_start TEXT NOT NULL,  -- 학사일정 휴·복학 정규 신청 시작일
    leave_return_apply_end   TEXT NOT NULL,  -- 학사일정 휴·복학 정규 신청 종료일
    quarter_line_date        TEXT NOT NULL,  -- 수업일수 1/4선 (복학 마감)
    grade_release_date       TEXT NOT NULL,  -- 최종 성적발표일 (이날부터 성적 확정)
    CHECK (start_date < end_date),
    CHECK (leave_return_apply_start <= leave_return_apply_end),
    CHECK (start_date <= quarter_line_date AND quarter_line_date < end_date),
    UNIQUE (academic_year, semester)
);

-- 2. 학생
CREATE TABLE students (
    student_id           INTEGER PRIMARY KEY,
    student_no           TEXT NOT NULL UNIQUE,
    name                 TEXT NOT NULL,
    department           TEXT NOT NULL,
    admission_term_id    TEXT NOT NULL REFERENCES academic_terms(term_id),
    admission_type       TEXT NOT NULL DEFAULT 'NEW'
                         CHECK (admission_type IN ('NEW', 'TRANSFER', 'READMISSION')),
    entry_term_id        TEXT NOT NULL REFERENCES academic_terms(term_id), -- 최근 입학·편입·재입학 학기
    academic_status      TEXT NOT NULL DEFAULT 'ENROLLED'
                         CHECK (academic_status IN ('ENROLLED', 'ON_LEAVE', 'GRADUATED')),
    registered_semesters INTEGER NOT NULL DEFAULT 1 CHECK (registered_semesters >= 0), -- 현재 학기까지 등록 학기 수 (편입 인정 학기 포함, target_semester_no 계산)
    income_bracket       TEXT CHECK (income_bracket IN ('BASIC_LIVELIHOOD', 'NEAR_POOR',
                         'Q1','Q2','Q3','Q4','Q5','Q6','Q7','Q8','Q9','Q10')), -- 국가장학금 소득구간 (가상 값, NULL=미산출)
    leave_semesters_used INTEGER NOT NULL DEFAULT 0 CHECK (leave_semesters_used >= 0),
    consecutive_leave_semesters INTEGER NOT NULL DEFAULT 0
                         CHECK (consecutive_leave_semesters BETWEEN 0 AND 4),
    CHECK (academic_status = 'ON_LEAVE' OR consecutive_leave_semesters = 0)
);

-- 3. 개설 강의
CREATE TABLE courses (
    course_id      INTEGER PRIMARY KEY,
    term_id        TEXT NOT NULL REFERENCES academic_terms(term_id),
    course_code    TEXT NOT NULL,
    section        TEXT NOT NULL DEFAULT '01',
    course_name    TEXT NOT NULL,
    professor_name TEXT,
    credits        INTEGER NOT NULL CHECK (credits BETWEEN 1 AND 6),
    schedule_text  TEXT,
    UNIQUE (term_id, course_code, section)
);

-- 4. 수강 관계 + 최종 성적
CREATE TABLE enrollments (
    enrollment_id INTEGER PRIMARY KEY,
    student_id    INTEGER NOT NULL REFERENCES students(student_id),
    course_id     INTEGER NOT NULL REFERENCES courses(course_id),
    grade_status  TEXT NOT NULL DEFAULT 'ONGOING'
                  CHECK (grade_status IN ('ONGOING', 'FINALIZED')),
    grade_code    TEXT CHECK (grade_code IN
                  ('A+', 'A0', 'B+', 'B0', 'C+', 'C0', 'D+', 'D0', 'F')),
    is_retake     INTEGER NOT NULL DEFAULT 0 CHECK (is_retake IN (0, 1)),  -- 재수강 과목 ("R" 표시)
    gpa_excluded_reason TEXT CHECK (gpa_excluded_reason IN ('RETAKEN', 'FORFEITED')),
    pending_grade_code  TEXT CHECK (pending_grade_code IN
                  ('A+', 'A0', 'B+', 'B0', 'C+', 'C0', 'D+', 'D0', 'F')),  -- 데모 전용: 성적발표일에 확정될 성적 (API 비노출)
    CHECK (gpa_excluded_reason IS NULL OR grade_status = 'FINALIZED'),
    CHECK ((grade_status = 'ONGOING' AND grade_code IS NULL)
        OR (grade_status = 'FINALIZED' AND grade_code IS NOT NULL)),
    UNIQUE (student_id, course_id)
);

-- 5. 수업 날짜/회차별 출결 원본
CREATE TABLE attendance_records (
    attendance_id INTEGER PRIMARY KEY,
    enrollment_id INTEGER NOT NULL REFERENCES enrollments(enrollment_id),
    session_date  TEXT NOT NULL,            -- YYYY-MM-DD
    session_no    INTEGER NOT NULL DEFAULT 1 CHECK (session_no >= 1),
    status        TEXT NOT NULL CHECK
                  (status IN ('PRESENT', 'LATE', 'ABSENT', 'EXCUSED')),
    recorded_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (enrollment_id, session_date, session_no)
);

-- 6. 장학금 및 자격 조건
CREATE TABLE scholarships (
    scholarship_id     INTEGER PRIMARY KEY,
    name               TEXT NOT NULL,
    target_term_id     TEXT NOT NULL REFERENCES academic_terms(term_id),
    basis_term_id      TEXT NOT NULL REFERENCES academic_terms(term_id),
    application_method TEXT NOT NULL CHECK (application_method IN ('AUTO_SELECTION', 'PORTAL', 'EMAIL', 'NOTICE')),
    application_start  TEXT,                -- PORTAL만 필수 (YYYY-MM-DD)
    application_end    TEXT,
    rule_id            TEXT NOT NULL,       -- rules/scholarship.json 의 rule_id (예: 'SCH-MYEONHAK-A')
    CHECK (application_method <> 'PORTAL'
           OR (application_start IS NOT NULL AND application_end IS NOT NULL
               AND application_start <= application_end)),
    UNIQUE (name, target_term_id)
);

-- 7. 장학금 신청
CREATE TABLE scholarship_applications (
    application_id INTEGER PRIMARY KEY,
    student_id    INTEGER NOT NULL REFERENCES students(student_id),
    scholarship_id INTEGER NOT NULL REFERENCES scholarships(scholarship_id),
    status        TEXT NOT NULL DEFAULT 'PENDING'
                  CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'CANCELLED')),
    applied_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at    TEXT,
    UNIQUE (student_id, scholarship_id)
);

-- 8. 휴학/복학 신청
CREATE TABLE academic_applications (
    application_id     INTEGER PRIMARY KEY,
    student_id         INTEGER NOT NULL REFERENCES students(student_id),
    target_term_id     TEXT NOT NULL REFERENCES academic_terms(term_id),
    application_type   TEXT NOT NULL CHECK (application_type IN ('LEAVE', 'RETURN')),
    leave_kind         TEXT CHECK (leave_kind IN ('GENERAL', 'RE_LEAVE')),
    requested_semesters INTEGER,
    reason             TEXT,
    status             TEXT NOT NULL DEFAULT 'PENDING'
                       CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'CANCELLED')),
    applied_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at         TEXT,
    applied_to_status_at TEXT,               -- 학기 전환 시 학적 반영 시각
    CHECK (applied_to_status_at IS NULL OR status = 'APPROVED'),
    CHECK ((application_type = 'LEAVE' AND leave_kind IS NOT NULL
            AND requested_semesters = 1)   -- 휴학·재휴학 모두 1회 1학기 (학칙 제29조, 휴·복학 규정 제9조)
        OR (application_type = 'RETURN' AND leave_kind IS NULL
            AND requested_semesters IS NULL))
);

-- 9. 열람실
CREATE TABLE study_rooms (
    room_id   INTEGER PRIMARY KEY,
    name      TEXT NOT NULL UNIQUE,
    location  TEXT,
    enabled   INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1))
);

-- 10. 좌석
CREATE TABLE study_seats (
    seat_id     INTEGER PRIMARY KEY,
    room_id     INTEGER NOT NULL REFERENCES study_rooms(room_id),
    seat_no     TEXT NOT NULL,
    is_window   INTEGER NOT NULL DEFAULT 0 CHECK (is_window IN (0, 1)),
    has_outlet  INTEGER NOT NULL DEFAULT 0 CHECK (has_outlet IN (0, 1)),
    enabled     INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    UNIQUE (room_id, seat_no)
);

-- 11. 좌석 발급 이력
CREATE TABLE seat_assignments (
    assignment_id INTEGER PRIMARY KEY,
    student_id    INTEGER NOT NULL REFERENCES students(student_id),
    seat_id       INTEGER NOT NULL REFERENCES study_seats(seat_id),
    assigned_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    released_at   TEXT
);

-- 12. 승인 대기 중인 쓰기 Tool 호출
CREATE TABLE action_drafts (
    action_id        TEXT PRIMARY KEY,      -- 백엔드가 생성한 UUID
    student_id       INTEGER NOT NULL REFERENCES students(student_id),
    conversation_id  TEXT NOT NULL,
    call_id          TEXT NOT NULL,         -- GPT function call ID
    action_type      TEXT NOT NULL CHECK (action_type IN
                     ('APPLY_SCHOLARSHIP', 'APPLY_LEAVE', 'APPLY_RETURN',
                      'ASSIGN_SEAT', 'RELEASE_SEAT',
                      'CANCEL_SCHOLARSHIP_APPLICATION', 'CANCEL_ACADEMIC_APPLICATION')),
    payload_json     TEXT NOT NULL CHECK (json_valid(payload_json)),
    status           TEXT NOT NULL DEFAULT 'PREPARED' CHECK (status IN
                     ('PREPARED', 'CONFIRMED', 'CANCELLED', 'SUPERSEDED', 'EXPIRED', 'FAILED')),
    created_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at       TEXT NOT NULL,
    decided_at       TEXT,                  -- 확정·거절·만료·실패 처리 시각
    result_entity_id INTEGER,               -- 생성/변경된 신청·발급 레코드 ID
    error_code       TEXT,
    CHECK (status <> 'FAILED' OR error_code IS NOT NULL),
    UNIQUE (conversation_id, call_id)
);

-- 13. 자유열람실 운영일 예외 (행이 없으면 토·일 휴관, 평일 06:00~23:00)
CREATE TABLE library_operation_days (
    op_date TEXT PRIMARY KEY,               -- YYYY-MM-DD
    mode    TEXT NOT NULL CHECK (mode IN ('CLOSED', 'OPEN', 'OPEN_24H')),
    note    TEXT                            -- 예: '개천절', '2학기 기말고사 24시간 개방'
);

-- 필수 인덱스
CREATE INDEX idx_courses_term ON courses(term_id);
CREATE INDEX idx_enrollments_student ON enrollments(student_id);
CREATE INDEX idx_attendance_enrollment_date
    ON attendance_records(enrollment_id, session_date);
CREATE INDEX idx_scholarships_target ON scholarships(target_term_id);
CREATE INDEX idx_scholarship_app_student ON scholarship_applications(student_id);
CREATE INDEX idx_academic_app_student ON academic_applications(student_id, target_term_id);
CREATE INDEX idx_seats_room ON study_seats(room_id);
CREATE INDEX idx_seat_assignments_student ON seat_assignments(student_id);
CREATE INDEX idx_drafts_student_status ON action_drafts(student_id, status);

-- 살아 있는 학사 신청: 학생/대상학기당 1개만
CREATE UNIQUE INDEX ux_academic_active_application
    ON academic_applications(student_id, target_term_id)
    WHERE status IN ('PENDING', 'APPROVED');

-- 활성 발급: 같은 좌석을 두 사람이 사용할 수 없음
CREATE UNIQUE INDEX ux_active_seat
    ON seat_assignments(seat_id)
    WHERE released_at IS NULL;

-- 활성 발급: 같은 학생이 여러 좌석을 동시에 사용할 수 없음
CREATE UNIQUE INDEX ux_active_student_seat
    ON seat_assignments(student_id)
    WHERE released_at IS NULL;

-- 승인 대기 초안: 학생당 1개만
CREATE UNIQUE INDEX ux_one_prepared_draft
    ON action_drafts(student_id)
    WHERE status = 'PREPARED';
```

**SQLAlchemy에서 `BEGIN IMMEDIATE` 사용 시 주의:** Python `sqlite3`(pysqlite) 드라이버는 기본 설정에서 트랜잭션 시작을 자체적으로 지연·생략하므로, `session.execute("BEGIN IMMEDIATE")`만으로는 의도대로 동작하지 않을 수 있다. 엔진 생성 시 드라이버의 자동 트랜잭션을 끄고 BEGIN을 직접 내보내도록 설정한다.

```python
engine = create_engine(
    "sqlite:///campus.db",
    connect_args={"check_same_thread": False, "timeout": 5},  # busy timeout 5초
)

@event.listens_for(engine, "connect")
def _on_connect(dbapi_conn, _):
    dbapi_conn.isolation_level = None          # pysqlite 자동 BEGIN 비활성화
    dbapi_conn.execute("PRAGMA foreign_keys = ON")

@event.listens_for(engine, "begin")
def _on_begin(conn):
    conn.exec_driver_sql("BEGIN IMMEDIATE")    # 쓰기 트랜잭션 즉시 잠금
```

읽기 전용 경로까지 `IMMEDIATE`로 잡히는 것이 부담되면, 쓰기 실행용 엔진을 별도로 두고 confirm 경로에서만 사용한다.

**DB 제약과 서비스 규칙의 경계:** 위 DDL은 자료형·참조·중복 등 기본 무결성을 보장한다. `session_date`가 실제 강의 학기 안에 있는지, 장학 규칙을 어떤 기준 학기 성적에 적용하는지, 정원이 닫혔는지, 신청이 기간 내인지 등 **서로 다른 테이블을 결합해야 하는 업무 규칙은 Python 서비스 계층에서 검사**한다. SQLite `CHECK`로 다른 테이블을 직접 참조하지 않는다.

---

## 5. 다섯 업무의 조회·변경 흐름

### 5.1 성적 조회 — `get_my_grades(term_id)`

1. 서버 세션의 `student_id`를 읽는다.
2. `enrollments → courses → academic_terms`를 조회한다.
3. `grade_status='FINALIZED'`이고 `gpa_excluded_reason`이 없는 기록만 평점에 포함하고, 결과를 소수점 둘째 자리에서 **절사**한다.
4. 과목별 성적·GPA·취득 학점·학사경고 여부를 반환한다. 재수강 과목은 "R", 제외된 이전 성적은 "N/A"로 표시한다. 성적발표일 전 학기는 **미확정**으로 표시하고, 성적 열람·정정 기간과 조회 경로(`SKU-FAQ-013`)를 함께 안내할 수 있다.

```sql
SELECT c.course_name, c.credits, e.grade_status, e.grade_code
FROM enrollments AS e
JOIN courses AS c ON c.course_id = e.course_id
WHERE e.student_id = :session_student_id
  AND c.term_id = :term_id
ORDER BY c.course_name;
```

### 5.2 장학금 자격 확인 및 신청

**판정 범위:** `rules/scholarship.json`에 장학금 16종(지급 규정 제10조 성적기준 대상 + 별표의 희망플러스장학금)을 규칙으로 두고, `scholarships` 테이블에 같은 16종을 `rule_id`로 1:1 시드한다. 판정 결과는 네 가지다(결정 순서는 `status_resolution`).
- `ELIGIBLE`: 데이터로 확인되는 조건을 모두 충족하고 본인 증빙 요건이 없다. 학교 선발·추천(`selection`)이 있으면 메모로 붙는다.
- `NEEDS_VERIFICATION`: 데이터로 확인되는 조건은 충족했지만 본인 신분·증빙 요건(`extra_requirements`)이 남아 있다.
- `PENDING_GRADES`: 성적 외 조건은 충족했지만 기준학기 성적이 아직 확정 전이다. 성적발표일을 함께 돌려준다.
- `NOT_ELIGIBLE`: 확인 가능한 조건 중 하나라도 미충족.

**일괄 판정의 대상 행:** `demo_date` 기준 아직 시작하지 않은 가장 가까운 학기를 `target_term_id`로 가진 행만 평가한다(데모 기본값 2027-1). 결과마다 `scholarship_id`를 포함해 GPT가 바로 `apply_scholarship(scholarship_id)`로 이어갈 수 있게 한다.

**신청 방법(`scholarships.application_method`)에 따른 처리:**

| 방법 | 예 | 에이전트 동작 |
|---|---|---|
| `AUTO_SELECTION` | 성적우수장학금, 법인장학금 | 기준 충족 여부만 알리고 **신청이 필요 없다**고 안내 (`SKU-FAQ-016`) |
| `PORTAL` | 면학A·면학B장학금 | `apply_supported=true`이면 승인 카드로 신청 대행 |
| `EMAIL` | 보훈·새터민장학금 | 증빙서류와 장학과 메일 주소 안내, 대행 불가 |
| `NOTICE` | 근로·학과추천 등 | 학기별 공지 확인 안내, 대행 불가 |

**신청 흐름 (PORTAL만):**
1. 학생별 기준학기를 정하고 확정 성적·취득 학점을 계산한다. 확정 전이면 성적 검사는 `passed: null`이다.
2. 공통 규칙(직전학기 평점 1.6, 대상 학기 재학(복학 예정 포함), 정규학기 8학기 이내, 신청기간, 중복)과 해당 장학금 규칙(소득구간, 학점, 평점)을 검사하고 각 항목에 근거 `policy_id`를 붙인다. `PENDING_GRADES`인 장학금은 승인 카드를 띄우지 않는다.
3. GPT가 `apply_scholarship(scholarship_id)`을 호출하면 Approval Gate가 사전 검사한다. PORTAL이 아니면 `APPLY_NOT_SUPPORTED`와 신청 방법을 반환한다. 통과하면 `action_drafts(APPLY_SCHOLARSHIP, PREPARED)`와 승인 카드를 만든다.
4. [네] 클릭 시 트랜잭션 안에서 재검사하고 `scholarship_applications`에 `PENDING`으로 접수한다.
5. 재조회로 완료 여부를 표시한다.

**취소:** `cancel_application(kind='SCHOLARSHIP', application_id)` → 승인 카드 → [네] → `PENDING`인 경우에만 `CANCELLED`. 취소 카드에 “취소 후에는 같은 장학금에 다시 신청할 수 없습니다”를 표시한다.

**주의:** 자격 판정은 수혜 보장이 아니다. 면학A장학금은 등록금 전액 장학이라 다른 장학금과 이중수혜가 불가하다(생활비성 장학 제외)는 점을 안내한다. 소득구간은 실제로는 국가장학금 신청으로 산출되며, 데모에서는 가상 값이다.

### 5.3 휴학·복학 자격 확인 및 신청

1. 학생의 현재 `academic_status`와 기존 신청을 조회한다.
2. 외부 정책 파일의 규칙 ID를 기준으로 Python Rule Engine이 신청 자격·기간·휴학 가능 횟수를 검사한다. 일반휴학은 정규 신청 시작일~학기개시 90일, **재휴학은 정규 신청기간(`leave_return_apply_start`~`leave_return_apply_end`)만** 허용한다(`SKU-LEAVE-009` “매학기 등록기간”). 재휴학 대상 학기는 현재 휴학 학기(`applied_to_status_at`이 있는 가장 최근 `LEAVE` 신청의 대상 학기)의 다음 학기다.
3. GPT가 `apply_academic_application(type, target_term_id, reason?)`을 호출하면 Approval Gate가 사전 검사 후 `action_drafts(APPLY_LEAVE/APPLY_RETURN, PREPARED)`와 승인 카드를 만든다. 휴학 학기 수는 인자로 받지 않고 서버가 1로 고정한다(API_SPEC 4.0).
4. [네] 클릭 후 `academic_applications`에 `PENDING` 기록을 생성한다.
5. Mock 승인 패널(지도교수·학과장 역할)에서 `APPROVED`/`REJECTED`로 처리한다. 대상 학기가 아직 시작 전이면 학적은 유지된다.
6. `demo_date`가 대상 학기 시작일에 도달하면 `apply_term_transitions()`가 학적을 반영한다(3.2).

**상태 전이:** `PENDING → APPROVED / REJECTED / CANCELLED`. 학생 취소는 `cancel_application(kind='ACADEMIC', application_id)`로 `PENDING`일 때만 가능하다.

### 5.4 열람실 좌석 발급

0. 발급 전 운영 여부를 본다: `library_operation_days`에 `demo_date` 행이 있으면 그 `mode`, 없으면 토·일 `CLOSED`·평일 `OPEN`. `CLOSED`면 휴관일, `OPEN`이면 06:00~23:00만 `OUT_OF_PERIOD` 없이 통과, `OPEN_24H`면 시간 검사 생략. 관리 패널에서 운영 검사를 끌 수 있고, 반납은 항상 허용한다.
1. `study_rooms`와 `study_seats`에서 이용 가능한 좌석을 찾는다.
2. `seat_assignments`에서 `released_at IS NULL`인 활성 발급을 제외한다.
3. 창가/콘센트 선호 조건으로 후보를 좁힌다. 여러 후보면 GPT가 하나를 제안하거나 사용자에게 고르게 한다.
4. GPT가 `assign_seat(seat_id)`을 호출하면 Approval Gate가 좌석 사용 가능 여부·학생 기존 발급 여부를 사전 검사하고 승인 카드(“193번으로 신청할까요? [네] [아니요]”)를 띄운다.
5. [네] 클릭 후 트랜잭션에서 **좌석 비활성/중복/학생 기존 발급 여부를 재검사**하고 `seat_assignments`에 기록한다.
6. 유일성 제약 위반 시 초안을 `FAILED(SEAT_TAKEN)`으로 두고, GPT가 다른 좌석을 제안하게 한다. 성공이라고 말하지 않는다.

**반납:** `release_seat()` → 활성 발급이 있으면 승인 카드(“8층 제1열람실 193번 좌석을 반납할까요?”) → [네] → `released_at = CURRENT_TIMESTAMP`. 활성 발급이 없으면 카드 없이 `NO_ACTIVE_SEAT` 반환.

```sql
SELECT s.seat_id, s.seat_no, s.is_window, s.has_outlet
FROM study_seats AS s
JOIN study_rooms AS r ON r.room_id = s.room_id
WHERE r.room_id = :room_id
  AND r.enabled = 1 AND s.enabled = 1
  AND (:want_window = 0 OR s.is_window = 1)
  AND (:want_outlet = 0 OR s.has_outlet = 1)
  AND NOT EXISTS (
    SELECT 1 FROM seat_assignments AS a
    WHERE a.seat_id = s.seat_id AND a.released_at IS NULL
  )
ORDER BY s.seat_no;
```

발급 확정 시에는 **SQLite `BEGIN IMMEDIATE` + 재검사 + INSERT + COMMIT**을 사용한다(4장의 SQLAlchemy 설정 필수). 단일 SQLite DB의 동시 쓰기를 직렬화하며, 부분 유일 인덱스가 최후의 중복 발급 방어선이다.

### 5.5 강의·출결 조회 — `get_my_attendance(course_query?, course_id?)`

1. `course_id`가 주어지면 그대로 사용한다. `course_query`(별칭)만 주어지면 세션 학생의 수강 강의로 범위를 제한한 뒤 **BM25 + 문장 임베딩 기반 후보 검색**을 하고, 모호하면 `AMBIGUOUS_ENTITY`와 후보를 반환한다. 사용자가 고르면 GPT가 `course_id`로 다시 호출한다.
2. 서버 세션 학생에게 속한 `enrollments`인지 검증한다.
3. `attendance_records`를 조회해 출석·지각·결석·공결의 횟수와 날짜 목록을 반환한다.

```sql
SELECT ar.status, COUNT(*) AS count
FROM attendance_records AS ar
JOIN enrollments AS e ON e.enrollment_id = ar.enrollment_id
WHERE e.student_id = :session_student_id
  AND e.course_id = :course_id
GROUP BY ar.status;
```

**중요:** `attendance_records`에 기록이 없는 날짜는 자동으로 결석 처리하지 않는다. 누락 기록은 `미기록` 또는 `확인 필요`로 두고, 전체 수업 예정 횟수나 출석률은 별도의 강의 일정 데이터가 없으면 확정 계산하지 않는다.

---

## 6. 에이전트의 승인 처리와 데이터 무결성

### 6.1 Hold → 버튼 승인 → Commit → Verify

```mermaid
sequenceDiagram
    participant U as 학생/채팅 UI
    participant A as GPT
    participant S as FastAPI / Approval Gate
    participant D as SQLite
    U->>S: "8층 도서관 창가 자리 신청해 줘"
    S->>A: 대화 + Tool 스키마
    A-->>S: assign_seat(seat_id=8) 호출 요청 (call_id)
    S->>D: 세션 학생 데이터·좌석·규칙 사전 검사
    S->>D: action_drafts(PREPARED, call_id) 저장
    S-->>U: 승인 카드 "193번으로 신청할까요?" [네] [아니요]
    Note over S,A: Agent 루프 정지
    U->>S: [네] → POST /api/actions/{id}/confirm
    S->>D: BEGIN IMMEDIATE · 초안 상태 재확인 · 재검사 · INSERT · 초안 CONFIRMED · COMMIT
    S->>D: 결과 재조회
    S->>A: function_call_output(call_id, SUCCESS + 레코드)
    A-->>S: 결과 설명
    S-->>U: "193번 좌석이 발급되었습니다."
```

- **학생 신원:** 로그인한 학생은 백엔드 세션에서 가져온다. 쓰기 Tool 인자에 `student_id`를 두지 않는다.
- **승인 수단:** [네] / [아니요] 버튼(`/confirm`, `/decline`)만 인정한다. 채팅 텍스트는 승인으로 처리하지 않는다.
- **승인 소유권:** `action_drafts.student_id == session.student_id`를 확인한다.
- **초안 상태 재확인:** `status = 'PREPARED'` 여부를 **`BEGIN IMMEDIATE` 이후 트랜잭션 안에서** 다시 읽는다. 트랜잭션 밖에서 확인하면 [네] 중복 요청 두 개가 모두 통과할 수 있다.
- **초안 만료:** `expires_at` 경과 시 확정을 거부하고 `EXPIRED`로 바꾼다.
- **멱등성:** 이미 `CONFIRMED`된 `action_id`를 다시 실행하지 않고 저장된 결과(`result_entity_id`로 재조회)를 돌려준다.
- **새 메시지 입력:** 대기 중 초안을 `SUPERSEDED`로 바꾸고 해당 `call_id`에 `USER_SUPERSEDED` 결과를 채운 뒤 새 메시지를 처리한다.
- **검증된 값만 저장:** `payload_json`에 임의 SQL, 직접 실행할 코드, 임의 학생 ID를 넣어 실행하지 않는다.
- **정합성:** 업무 INSERT/UPDATE와 `action_drafts` 상태 변경을 **하나의 트랜잭션**으로 수행한다. 실패하면 둘 다 롤백하고, 그다음 **별도 트랜잭션**으로 초안을 `FAILED` + `error_code`로 기록한다.
- **결과 검증:** 결과를 실제 DB에서 재조회한다. 재조회 실패 시 GPT에 성공을 전달하지 않는다.
- **동시성:** 좌석 중복·신청 중복·대기 초안 중복은 SQL 부분 유일 인덱스로 추가 차단한다.

**`error_code` 예시:** `SEAT_TAKEN`, `STUDENT_HAS_SEAT`, `SEAT_DISABLED`, `NOT_ELIGIBLE`, `OUT_OF_PERIOD`, `DUPLICATE_APPLICATION`, `NOT_CANCELLABLE`, `DRAFT_EXPIRED`, `VERIFY_FAILED`.

### 6.2 Mock DB와 검색 인덱스의 관계

- **SQLite:** 학생 상태, 신청서, 좌석 발급처럼 **정확한 원본 데이터**를 저장.
- **`policies/chunks.jsonl`:** 서경대 실제 규정 153개 조항 + 휴·복학 운영 안내 12개. RAG 검색 대상.
- **`policies/rules/*.json`:** 자격 판정 규칙. 각 규칙의 `source`가 `chunks.jsonl`의 `policy_id`를 가리킨다.
- **NLP 검색(BM25/임베딩):** 학칙 조항과 강의명·장학금명을 검색해 **후보 ID**를 반환. 검색 점수만으로 사용자 학적이나 신청 자격을 결정하지 않음.
- **GPT:** 검색 후보와 서비스 결과를 받아 대화·도구 호출 요청. SQL을 직접 실행하지 않음.

엔티티 검색 인덱스는 `course_id`, `scholarship_id`, `policy_id`를 저장하고, 이름·별칭·설명은 **외부 JSON/시드 또는 인덱스 전처리**로 관리할 수 있다. 이 때문에 별칭 테이블을 새로 만들 필요는 없다.

---

## 7. Mock 시드 데이터 설계

| 항목 | 권장량 | 의도적인 테스트 상태 |
|---|---:|---|
| 가상 학생 | 13~15명 | 재학, 휴학(연속 1학기·연속 4학기), 성적 우수, 학사경고, 신입생·편입생(입학학기), 기초생활수급(면학A), 재수강 이력, 8학기 등록 중(정규학기 초과), 9학기 이상 저학점 신청, 중복 신청 보유 |
| 학기 | 3개 + 이전 학기 | 이전 성적 학기(2026-1), 현재 학기(2026-2), 다음 신청 대상 학기(2027-1). 입학·휴학 참조용 이전 학기(2022-2~2025-2)는 수강 기록 없음 |
| 개설 강의 | 15~20개 | 과목 별칭·유사 강의명·다른 분반 |
| 수강 내역 | 40~60건 | 확정 성적과 진행 중인 강의 구분, 재수강 1건(이전 성적 `RETAKEN`), 2026-2 진행 과목에 `pending_grade_code` |
| **출결 기록** | **100~200건** | 출석/지각/결석/공결, 미기록 날짜, 2회차 수업 |
| 장학금 | 16종 | 규칙 JSON 16종과 1:1, 모두 대상 2027-1·기준 2026-2 (아래 장학금 시드 표) |
| 학사 신청 내역 | 5~10건 | 진행 중·승인·반려. **휴학 중인 학생은 모두 학적에 반영된 휴학 신청(`APPROVED`, `applied_to_status_at` 기록)이 있어야 한다**(재휴학 대상 학기 계산). 연속 N학기 휴학생은 N건 |
| 열람실·좌석 | 2곳, 20~30석 | 이용 불가 좌석, 사용 중 좌석, 조건별 좌석 |
| 열람실 운영일 예외 | 5~10건 | 2026-2~2027-1 공휴일 `CLOSED`(예: 2026-12-25, 2027-01-01, 설 연휴), 2학기 기말고사 주간 `OPEN_24H`(예: 2026-12-14~2026-12-18*) |
| 에이전트 초안 | 테스트 시 생성 | 확인 대기, 만료, 이미 확정됨 |

**학기 시드 값** (2026학년도 요람 학사일정 기준 — 2026-2 신청 7/20~7/31, 1/4선 9/29, 학기개시 90일 11/29, 2027-1 신청 1/18~1/29 확인, `*`는 학사일정에 없어 정한 데모 가정)

| term_id | start_date | end_date | 휴·복학 정규 신청 | quarter_line_date (1/4선) | grade_release_date |
|---|---|---|---|---|---|
| 2022-2 | 2022-09-01* | 2023-02-28* | 2022-07-20* ~ 2022-07-31* | 2022-09-29* | 2023-01-04* |
| 2023-1 | 2023-03-02* | 2023-08-31* | 2023-01-19* ~ 2023-01-30* | 2023-03-27* | 2023-07-03* |
| 2023-2 | 2023-09-01* | 2024-02-29* | 2023-07-20* ~ 2023-07-31* | 2023-09-29* | 2024-01-04* |
| 2024-1 | 2024-03-02* | 2024-08-31* | 2024-01-19* ~ 2024-01-30* | 2024-03-27* | 2024-07-03* |
| 2024-2 | 2024-09-01* | 2025-02-28* | 2024-07-20* ~ 2024-07-31* | 2024-09-29* | 2025-01-04* |
| 2025-1 | 2025-03-02* | 2025-08-31* | 2025-01-19* ~ 2025-01-30* | 2025-03-27* | 2025-07-03* |
| 2025-2 | 2025-09-01* | 2026-02-28* | 2025-07-20* ~ 2025-07-31* | 2025-09-29* | 2026-01-04* |
| 2026-1 | 2026-03-03 | 2026-08-31 | 2026-01-19* ~ 2026-01-30* | 2026-03-27 | 2026-07-03 |
| 2026-2 | 2026-09-01 | 2027-02-28 | 2026-07-20 ~ 2026-07-31 | 2026-09-29 | 2027-01-04 |
| 2027-1 | 2027-03-02* | 2027-08-31 | 2027-01-18 ~ 2027-01-29 | 2027-03-29* | 2027-07-02* |

**이전 학기(2022-2~2025-2):** 시드 학생 중 가장 이른 입학 학기(9학기 이상 등록 학생, 2022-2)부터 2025-2까지 `admission_term_id`·`entry_term_id`와 연속 휴학 신청(학생 K: 2025-1~2026-2)의 참조 대상으로만 둔다. 값은 모두 데모 가정이며 패턴은 1학기 03-02~08-31(신청 01-19~01-30, 1/4선 03-27, 성적발표 07-03), 2학기 09-01~다음 해 2월 말일(신청 07-20~07-31, 1/4선 09-29, 성적발표 다음 해 01-04)이다. 이전 학기에는 강의·수강·성적 기록을 넣지 않는다(판정은 현재·다음 학기 기준이며, 학적 이력은 3.2의 범위대로 현재 카운터만 둔다).

**장학금 시드** (`scholarship_id`는 규칙 JSON 순서, 대상 2027-1·기준 2026-2, `*`는 데모 가정)

| id | rule_id | 이름 | 방법 | 신청기간 |
|---:|---|---|---|---|
| 1 | SCH-MERIT | 성적우수장학금 | AUTO_SELECTION | — |
| 2 | SCH-CORP | 법인장학금 | AUTO_SELECTION | — |
| 3 | SCH-WORK | 교내근로장학금 | NOTICE | — |
| 4 | SCH-MYEONHAK-A | 면학A장학금 | PORTAL | 2027-01-26 ~ 2027-02-02* |
| 5 | SCH-MYEONHAK-B | 면학B장학금 | PORTAL | 2027-03-16 ~ 2027-03-27* (기본 시나리오에서는 기간 외) |
| 6 | SCH-BOHUN | 보훈장학금 | EMAIL | — |
| 7 | SCH-SAETEO | 새터민장학금 | EMAIL | — |
| 8 | SCH-IMPROVE | 성적향상장학금(서경CREOS) | NOTICE | — |
| 9 | SCH-HOPEPLUS | 희망플러스장학금(서경CREOS) | PORTAL (대행 안 함) | 2027-01-26 ~ 2027-02-02* |
| 10 | SCH-STAFFCHILD | 교직원자녀장학금 | NOTICE | — |
| 11 | SCH-FAMILY | 가족사랑(형제)장학금 | NOTICE | — |
| 12 | SCH-FOREIGN | 외국인학생장학금 | NOTICE | — |
| 13 | SCH-GLOBAL | 글로벌인재장학금(서경Elite) | NOTICE | — |
| 14 | SCH-DEPT | 학과추천장학금 | NOTICE | — |
| 15 | SCH-SPECIAL | 특별장학금 | NOTICE | — |
| 16 | SCH-LEESB | 이상복장학금 | NOTICE | — |

시드 스크립트는 규칙 JSON의 `rule_id` 집합과 `scholarships.rule_id` 집합이 같은지 시작 시 검사하고, 다르면 실행을 멈춘다.

**재현 가능한 데모 날짜**는 예를 들어 `2026-11-16`처럼 설정 파일에 고정한다. SQL의 `CURRENT_TIMESTAMP`는 기록 시각에 쓰되, 신청 마감/대상 학기 판단은 **서버가 주입하는 `demo_date`**를 사용해야 테스트 실행 시점이 바뀌어도 결과가 일정하다.

**데모 설정 저장:** `demo_date` 기본값은 `.env`의 `DEMO_DATE_DEFAULT`(없으면 `2026-11-16`)이고, 실행 중 Mock 패널에서 바뀐 값은 `var/demo_settings.json`(git 제외)에 저장한다. 좌석 운영 검사 설정 `seat_operation_check`(기본 `true`)도 같은 파일에 둔다. 리셋은 이 파일을 지워 두 값을 기본값으로 되돌린다.

**리셋:** `scripts/reset.py`(또는 `/api/admin/reset`)는 DB 파일을 삭제하고 DDL·시드를 다시 실행하며 `demo_date`를 기본값으로 되돌린다. 시연 전에 항상 실행한다.

### 예시 시나리오

1. 학생 A(6학기 등록, 2026-2 진행 과목 18학점에 `pending_grade_code`로 평점 4.25 예정 — A+ 3과목·A0 3과목, 3학점씩): `demo_date` 2026-11-16에 “나 장학금 받을 수 있어?” → 2027-1 대상 장학금은 2026-2 성적이 확정 전이라 성적 조건이 있는 장학금은 `PENDING_GRADES`(성적발표일 2027-01-04 안내), 면학A는 소득구간 미해당으로 `NOT_ELIGIBLE`.
1-1. 같은 학생 A, `demo_date`를 2027-01-05로 변경 후 다시 질문 → 성적우수장학금 기준 충족이지만 **신청 없이 학과에서 선발**(`SKU-FAQ-016`)한다고 안내, 보훈·새터민처럼 증빙이 필요한 장학금은 `NEEDS_VERIFICATION`으로 조건과 신청 방법만 안내.
2. 학생 L(소득구간 기초생활수급, 6학기 등록, 2026-2 진행 과목 12학점에 `pending_grade_code`로 평점 2.12 예정 — C+ 1과목·C0 3과목, 3학점씩, 2.125 절사): Mock 패널에서 `demo_date`를 2027-01-27로 변경 → 2026-2 성적 확정 → “면학A장학금 신청해 줘” → 승인 카드 [네] → `PENDING` 접수.
2-1. 학생 B(2026-2 예정 평점 1.4): `demo_date` 2027-01-05 이후 장학 요청 → 직전학기 평점 1.6 미만 선발 제외(`SKU-SCHOLAR-011`) 안내.
2-2. 학생 A: “성적우수장학금 신청해 줘” → `APPLY_NOT_SUPPORTED`, 신청 없이 선발된다고 안내(카드 없음).
2-3. 학생 M(재수강 이력: 2026-1 데이터베이스 F → 2026-2 재수강): 성적 조회 → 이전 성적 N/A, 재수강 과목 R 표시. `demo_date` 2027-01-05 이후(재수강 성적 확정) 평점은 재수강 성적으로 계산. 이전 학기에는 수강 기록이 없으므로 재수강은 2026-2 진행 과목이다.
2-4. 학생 N(8학기 등록 중, 2026-2가 8학기): 2027-1 장학 확인 → `target_semester_no`=9로 정규학기 초과(`SKU-SCHOLAR-016`), 모든 장학금 `NOT_ELIGIBLE`.
2-5. 학생 C(휴학 중) 복학 신청 접수 후 장학 확인 → 대상 학기 재학 예정으로 공통 조건 통과, 기준학기는 휴학 직전 학기(확정 성적)로 판정하고 “복학 승인을 전제로 한 판정”을 함께 안내.
3. 학생 C: 현재 `ON_LEAVE`(연속 1학기, 2026-2 휴학 신청 `APPROVED`·학적 반영 기록 있음) → 2027-1 휴학 요청은 **재휴학**으로 처리. 2026-11-16에는 정규 신청기간 전이라 `OUT_OF_PERIOD`, `demo_date` 2027-01-20이면 신청 가능, 2027-02-05면 정규 기간 이후라 다시 `OUT_OF_PERIOD`(일반휴학과 달리 개시 90일까지 허용하지 않음).
4. 학생 D: 이미 휴학 신청 `PENDING` → 동일 대상 학기 중복 신청 차단.
5. 학생 E: 좌석 활성 발급 중 → 두 번째 좌석 발급은 카드 없이 거부 → “자리 반납해 줘” → 반납 카드 [네] → 반납.
6. 학생 F: “AI개론 출결” 요청 → 실제 수강 중인 `인공지능개론` 후보 찾기 → 날짜별 결석 확인.
7. 학생 G: “8층 도서관 창가 자리 신청해 줘” → 193번 카드 → [아니요] → GPT가 다른 창가 좌석 제안 → [네] → 발급.
8. 학생 A 이번 학기 휴학: `demo_date` 2026-11-16(2학기 개시 후 76일, 90일 이전) → 2026-2학기 일반휴학 신청 → 승인 카드(학과장 면담·번복 불가 경고) [네] → Mock 승인 → 즉시 `ON_LEAVE` 반영.
9. 학생 H(2026-2 신입생)와 학생 J(2026-2 편입생): 이번 학기 휴학 요청 → 입학학기 휴학 불가, 근거 `SKU-LEAVE-006`·`SKU-FAQ-003` 안내, 카드 없음.
10. 학생 A 다음 학기 휴학: `demo_date` 2026-11-16에 2027-1학기 휴학 요청 → 신청 기간 외(`OUT_OF_PERIOD`, 정규 신청 시작 2027-01-18). Mock 패널에서 `demo_date`를 2027-01-20으로 바꾸면 신청 가능 → 승인 → `demo_date` 2027-03-02로 바꾸면 `ON_LEAVE` 반영.
11. 학생 I: “군대 가는데 휴학 신청해 줘” → 군입대휴학은 대면 제출 대상이라 신청 미지원. `SKU-LEAVE-004`와 `SKU-FAQ-004`로 휴학원서·입영통지서, 학과장·학술정보관·장학과 도장, 혜인관 1층 교무과 제출을 안내.
12. 학생 K: 연속 4학기(2년) 휴학 중 → 재휴학 요청 거부(`SKU-LEAVE-009`), 복학 안내.
13. 학생 C 복학: `demo_date` 2027-01-20 → 2027-1학기 복학 신청 [네] → 승인 → 2027-03-02에 `ENROLLED`, 연속 휴학 수 0.
14. 학생 G: 토요일(`demo_date` 2026-11-21) 좌석 신청 → 휴관일 안내(`SKU-LIB-018`, `SKU-FAQ-021`), 카드 없음. 기말고사 주간 `OPEN_24H`일에는 밤 23시 이후에도 발급 가능.

---

## 8. 테스트 및 완료 기준

| 테스트 | 기대 결과 |
|---|---|
| 동일 학생·동일 강의 중복 수강 등록 | UNIQUE 위반으로 실패 |
| 하나의 날짜/회차에 중복 출결 기록 | UNIQUE 위반으로 실패 |
| 결석 2회·지각 1회 기록 | 집계가 `ABSENT=2`, `LATE=1` |
| 출결 미기록 날짜 존재 | 자동 결석 처리하지 않음 |
| 성적이 `ONGOING`인 강의 | GPA 계산에서 제외 |
| F 학점 포함 | GPA에는 0점 반영, 취득 학점에는 미반영 |
| 장학금 기준 미충족 / 신청 기간 외 | 승인 카드 없이 사유 코드 반환, `action_drafts` 미생성 |
| AUTO_SELECTION·EMAIL·NOTICE 장학금 신청 시도 | `APPLY_NOT_SUPPORTED`, `action_drafts` 미생성 |
| 기준학기 성적 미확정(`demo_date` < 성적발표일) | 성적 조건 장학금 `PENDING_GRADES`, 성적 검사 `passed: null`, 신청 카드 미생성 |
| `registered_semesters`=8, 대상 학기가 다음 학기 | `target_semester_no`=9 → `SCH-REGULAR-TERM` 실패 |
| `registered_semesters`=7, 다음 학기 성적우수 판정 | 8학기 예외 적용(12학점 기준) |
| 기준학기 없음(입학 학기 대상, 픽스처) | 희망플러스는 성적 검사 생략, 나머지 성적 조건 장학금 `NOT_ELIGIBLE` |
| 휴학생 + 대상 학기 복학 신청 `PENDING` | `SCH-STATUS` 통과, 기준학기 = 휴학 직전 학기 |
| 일괄 판정 결과 | 모든 항목에 `scholarship_id` 포함, 규칙 JSON `rule_id` 16개 = DB 시드 16개 |
| 평점 4.236 계산 | 4.23 (절사) |
| 9학기 등록·9학점 신청·평점 1.2 | 학사경고 아님 |
| `RETAKEN` 기록 | 평점·취득학점에서 제외 |
| `demo_date` ≥ 성적발표일 | `pending_grade_code` → `FINALIZED` |
| 휴학생 좌석 발급 | 허용 (`SKU-LIB-016`) |
| 23:00 이후 좌석 발급 | `OUT_OF_PERIOD` (시간 검사 켠 경우) |
| 토요일·공휴일(`CLOSED` 행) 좌석 발급 | `OUT_OF_PERIOD`(휴관일) |
| `OPEN_24H` 날 02:00 좌석 발급 | 허용 |
| 휴관일 좌석 반납 | 허용 |
| 입학학기 휴학 / 개시 90일 이후 휴학 | `NOT_ELIGIBLE` / `OUT_OF_PERIOD`, 근거 `SKU-LEAVE-006` |
| 재휴학: 정규 신청기간 종료 다음 날 | `OUT_OF_PERIOD` (일반휴학은 같은 날 허용) |
| 휴학생 시드에 반영된 휴학 신청 없음 | 시드 검증 실패 |
| 휴학 `requested_semesters = 2` INSERT | CHECK 위반으로 실패 |
| 규칙 JSON의 모든 `source` | `DEMO_ASSUMPTION`이 아니면 `chunks.jsonl`에 존재 |
| 휴학 신청서 접수 | `academic_applications=PENDING`, 학생 현재 학적 불변 |
| 휴학 신청 Mock 승인 (대상 학기 시작 전) | `APPROVED`, 학적 여전히 불변 |
| 재학생 휴학 신청 / 휴학생 휴학 신청 | `leave_kind` = `GENERAL` / `RE_LEAVE` 로 서버가 결정 |
| 연속 4학기 휴학생의 재휴학 | `NOT_ELIGIBLE` (연속 한도) |
| 편입·재입학 학기 휴학 | `NOT_ELIGIBLE` (`entry_term_id`) |
| 복학 신청: 1/4선 다음 날 | `OUT_OF_PERIOD` |
| `RETURN` 반영 | `ENROLLED`, `consecutive_leave_semesters = 0` |
| `demo_date`를 대상 학기 시작일로 변경 | 학적 `ON_LEAVE`, `leave_semesters_used` 증가, 재실행해도 중복 반영 없음 |
| 중복 휴학/복학 신청 | 활성 신청 유일 인덱스 위반 또는 서비스 단계 차단 |
| 같은 좌석을 두 학생이 동시에 발급 | 최대 한 건만 성공 |
| 같은 학생에게 활성 좌석 두 개 발급 | 두 번째 요청 실패 |
| 만료된 초안/타 학생 초안 확정 | 실패, 업무 DB 변경 없음 |
| 초안 확정 요청 재전송·동시 2회 | 한 번만 실행, 두 번째는 기존 결과 반환 |
| [아니요] 클릭 | 초안 `CANCELLED`, 업무 DB 변경 없음, GPT에 `USER_DECLINED` 전달 |
| 승인 대기 중 새 메시지 입력 | 초안 `SUPERSEDED`, 업무 DB 변경 없음 |
| 학생에게 `PREPARED` 초안 2개 생성 시도 | 두 번째 실패 (`ux_one_prepared_draft`) |
| 사용자가 채팅에 “응 신청해” 입력 | 실행되지 않음 (새 메시지로 처리되어 기존 초안 `SUPERSEDED`) |
| 좌석 반납 | `released_at` 기록, 같은 좌석 재발급 가능 |
| `APPROVED` 신청 취소 시도 | `NOT_CANCELLABLE`로 거부 |
| [네] 이후 DB INSERT 실패 | 초안 `FAILED` + `error_code`, 성공 메시지 미표시 |

### API·Tool 대응표 (아키텍처 v3와 동일)

| 업무 | 읽기 Tool (즉시 실행) | 쓰기 Tool (승인 필요) | `action_type` |
|---|---|---|---|
| 성적 | `get_my_grades` | — | — |
| 장학금 | `list_scholarships`, `check_scholarship_eligibility` | `apply_scholarship` | `APPLY_SCHOLARSHIP` |
| 휴·복학 | `get_my_academic_status`, `check_academic_application_eligibility` | `apply_academic_application` | `APPLY_LEAVE` / `APPLY_RETURN` |
| 열람실 | `list_study_rooms`, `get_available_seats` | `assign_seat`, `release_seat` | `ASSIGN_SEAT` / `RELEASE_SEAT` |
| 강의·출결 | `get_my_courses`, `get_my_attendance` | — | — |
| 공통 | `search_policy`, `get_my_applications` | `cancel_application` | `CANCEL_SCHOLARSHIP_APPLICATION` / `CANCEL_ACADEMIC_APPLICATION` |

쓰기 Tool의 호출 요청은 Approval Gate가 가로채 `action_drafts`에 보류하며, 실제 실행은 **학생의 [네] 클릭 → `POST /api/actions/{id}/confirm`** 경로에서만 일어난다.

---

## 9. 최종 의사결정과 향후 확장

**MVP 확정:** `academic_terms`, `students`, `courses`, `enrollments`, `attendance_records`, `scholarships`, `scholarship_applications`, `academic_applications`, `study_rooms`, `study_seats`, `seat_assignments`, `action_drafts`, `library_operation_days` — **총 13개**.

**추후 필요할 때만 추가:**

- `grades`: 중간·기말·평가 항목별 성적 또는 정정 이력을 별도로 관리할 때.
- `audit_logs`: 도구 호출·신청 승인·오류 등을 DB에서 완전하게 추적하고자 할 때.
- `course_aliases`: 강의 별칭을 독립적으로 관리해야 할 때.
- `class_sessions`: 강의별 예정 회차와 출결 미기록 여부·출석률을 정확히 계산해야 할 때.
- 관리자 계정·승인 이력 테이블: 실제 관리자 워크플로가 필요할 때.

### 구현 순서

1. 위 DDL로 DB 생성, SQLAlchemy 엔진 설정(`foreign_keys`, `BEGIN IMMEDIATE`).
2. Mock 학생·학기·강의·수강·`attendance_records` 시드 데이터와 리셋 스크립트 작성.
3. 5개 업무 서비스(쓰기 포함)를 **GPT 없이 독립 테스트**.
4. Approval Gate·confirm/decline·`apply_term_transitions()` 구현 및 테스트.
5. GPT Tool Calling(일시 정지/재개), 학칙 RAG, 의미 검색 모듈 연결.
6. 최소 포털에서 승인 카드 → DB 반영 결과 확인.

**핵심 원칙:** GPT는 *요청을 이해하고 도구 실행을 요청*한다. 쓰기 실행은 *학생의 버튼 승인*으로만 일어난다. Python 서비스와 Rule Engine이 *업무 조건을 검증*한다. SQLite가 *실제 데이터와 무결성을 보장*한다. `attendance_records`는 출결의 단일 원본이다.
