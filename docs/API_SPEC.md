# 자연어 기반 학사 행정 AI 에이전트 — REST API 설계안

> **버전:** API v1.12 (2026-12-08) — 구현 결과 반영: 확정 학점이 없을 때 `gpa: null`(4.3), `CourseRef`에 `term_id` 추가(4장 목록 응답·4.4), `demo_date` 이후 출결 기록 제외(4.4), 기준학기가 없으면 `basis.term_id`·`grade_release_date`가 `null`(4.5), 재휴학 판정 예시를 실제 규칙으로 수정(4.5.1), 좌석 예시를 시드 값으로 수정(4.7·9장), 이미 처리된 신청의 재처리 응답(7장). 이전 v1.11 (2026-11-30): 프론트 연동 공백 정리: 목록 응답 형식(2.1·4장), `GET /api/terms`에 `current_term_id`·`next_term_id`, 로그인 목록 `scenario`의 출처(3장), 대화 복원의 사용자 메시지 타입 `user`와 응답 예시(5.2·5.3), 카드 상태 응답(6.3), 관리자 토큰 전달 방식·`GET /api/admin/seat-hours-check`·관리 API 응답 예시(7장). 이전 v1.10: 4.0에 내부 함수 `applications.apply_term_transitions(conn, demo_date)`와 `TermTransition` 추가, 관련 설계 참조를 `SPEC.md`·`DB_SPEC.md`로 정리. 이전 v1.9: 실행 함수의 트랜잭션 주체를 호출하는 쪽(승인 게이트)으로 명시(4.0, 6.1, DB_SPEC 6.1 정합성과 일치). 이전 v1.8: 서비스 계약 4.0절 추가(공통 인자 `conn`·`ServiceContext`, 판정 반환·실행 예외 구분, 쓰기 함수 5종의 실행·사전 검사 함수와 담당, `WriteResult`, 계층 경계), 8장에 `FORBIDDEN` 추가. 이전 v1.7: 교차 검증 반영: 장학 판정 `PENDING_GRADES`·`scholarship_id`·대상 학기 정보(`target_term_id`, `target_semester_no`, 기준학기 확정 여부), 정규학기 공통 검사 `SCH-REGULAR-TERM`, 열람실 운영 상태(`operation`)와 운영일 관리 API, 채팅 대화 항목 원본 보관. 이전 v1.6: 장학 판정 응답에 `selection`, `apply_candidates`, 요약 제외 반영. 이전: 장학 전체 일괄 판정(`GET /api/me/scholarship-eligibility`). 이전: 대화 초기화(`DELETE /api/chat/{id}`), 대화 보관 정책. 이전: 장학 판정 3단 결과·신청 방법, 성적 응답(절사·재수강·학사경고), `APPLY_NOT_SUPPORTED`. 이전: 재휴학(`leave_kind`), 학사일정 기반 신청 기간, 승인 카드 경고 문구, 승인 주체 표기(지도교수·학과장 Mock)
> **관련 설계:** `SPEC.md` (아키텍처) · `DB_SPEC.md` (DB)  
> **서버:** Python FastAPI (로컬 실행), Pydantic 모델 기반 — `/docs`에서 OpenAPI 문서 자동 생성  
> **범위:** 데모 로그인, 메뉴용 조회 API, 채팅 API, 승인 카드 API, Mock 승인·관리 API  
> **주의:** 모든 데이터는 시연용 가상 데이터이며 실제 학교 시스템과 연동하지 않는다.

---

## 1. 설계 원칙

1. **툴과 REST는 같은 서비스 함수를 공유한다.** 채팅 경로(GPT 툴)와 메뉴 경로(REST)가 `services/*`의 같은 함수를 호출하므로 두 경로의 결과가 항상 같다.
2. **메뉴는 조회 전용, 쓰기는 채팅 승인 카드로만.** MVP 기본안이다. 포털 메뉴에서는 조회만 하고, 신청·취소·좌석 발급/반납은 채팅의 승인 카드 [네]로만 실행한다. 메뉴에 쓰기 버튼을 추가할 경우에도 같은 `action_drafts → confirm` 흐름을 사용한다(9장).
3. **학생 신원은 세션에서만 가져온다.** 경로·쿼리·본문 어디에도 `student_id`를 받지 않는다. 모든 학생용 API는 `/api/me/...` 형태다.
4. **응답은 서비스 결과 그대로.** 평점·출결 집계 등 계산은 서버가 하고, 프론트는 표시만 한다.
5. **에러 코드는 툴 결과와 공유한다.** 같은 상황이면 REST 에러와 GPT 툴 결과가 같은 `code`를 쓴다(8장).

---

## 2. 공통 규칙

### 2.1 기본

| 항목 | 규칙 |
|---|---|
| Base path | `/api` |
| 형식 | `application/json; charset=utf-8` |
| 인증 | 데모 로그인 후 HTTP-only 세션 쿠키 (`SessionMiddleware`) |
| 날짜 | `YYYY-MM-DD` (KST 기준 업무 날짜) |
| 시각 | ISO 8601 UTC (`2026-11-16T03:12:45Z`) |
| 학기 ID | `"2026-2"` 형식 문자열 |
| 목록 응답 | 배열을 바로 반환하지 않고 `{ "<복수형 키>": [...] }` 객체로 감싼다(4장 "목록 응답") |
| 업무 기준일 | 서버의 `demo_date` (응답 메타의 `demo_date`로 확인 가능) |

### 2.2 에러 형식

```json
{
  "error": {
    "code": "NOT_ELIGIBLE",
    "message": "직전 학기 평점이 기준(3.5)에 미달합니다.",
    "details": { "required_gpa": 3.5, "actual_gpa": 2.7 }
  }
}
```

| HTTP | 사용 상황 |
|---|---|
| 400 | 잘못된 파라미터 (`INVALID_PARAMETER`) |
| 401 | 로그인 안 됨 (`UNAUTHENTICATED`) |
| 403 | 타인 리소스·관리자 전용 (`FORBIDDEN`) |
| 404 | 없는 리소스, 또는 본인 수강이 아닌 강의 (`NOT_FOUND`) |
| 409 | 상태 충돌 — 이미 처리된 초안, 사용 중 좌석 등 |
| 410 | 만료된 초안 (`DRAFT_EXPIRED`) |
| 502 | GPT API 오류 (`LLM_UNAVAILABLE`) |

본인이 수강하지 않는 강의를 조회하면 존재 여부를 노출하지 않도록 403이 아니라 **404**로 응답한다.

---

## 3. 데모 인증

### `GET /api/demo/students`
로그인 화면의 가상 학생 목록.

```json
{ "students": [
  { "student_id": 1, "name": "김가상", "department": "소프트웨어학과",
    "academic_status": "ENROLLED", "scenario": "성적 우수 · 장학 신청 가능" }
] }
```
`scenario`는 DB 컬럼이 아니라 시드 상수(`backend/db/seed_data.py`)에 둔 학생별 시연 설명이며 로그인 화면 표시 전용이다. 서비스·판정에는 쓰지 않는다.

### `POST /api/demo/login`
```json
// 요청
{ "student_id": 1 }
// 응답 200 — 세션 쿠키 설정
{ "student": { "student_id": 1, "name": "김가상" } }
```

### `POST /api/demo/logout`
세션 삭제. 진행 중인 대화와 `PREPARED` 초안은 `SUPERSEDED` 처리.

---

## 4. 조회 API (메뉴 경로)

| HTTP | Endpoint | 대응 GPT 툴 | 서비스 함수 |
|---|---|---|---|
| GET | `/api/me` | `get_my_academic_status` | `students.get_profile` |
| GET | `/api/terms` | — | `terms.list_terms` |
| GET | `/api/me/dashboard` | — | 여러 서비스 조합 |
| GET | `/api/me/grades?term_id=` | `get_my_grades` | `grades.get_grades` |
| GET | `/api/me/courses?term_id=` | `get_my_courses` | `courses.get_my_courses` |
| GET | `/api/me/courses/{course_id}/attendance` | `get_my_attendance` | `attendance.get_attendance` |
| GET | `/api/scholarships?target_term_id=` | `list_scholarships` | `scholarships.list` |
| GET | `/api/scholarships/{scholarship_id}/eligibility` | `check_scholarship_eligibility(scholarship_id)` | `rules.check_scholarship` |
| GET | `/api/me/scholarship-eligibility` | `check_scholarship_eligibility()` (인자 없음) | `rules.check_all_scholarships` |
| GET | `/api/me/academic-eligibility?type=&target_term_id=` | `check_academic_application_eligibility` | `rules.check_academic` |
| GET | `/api/me/applications` | `get_my_applications` | `applications.list_mine` |
| GET | `/api/study-rooms` | `list_study_rooms` | `seats.list_rooms` |
| GET | `/api/study-rooms/{room_id}/seats?window=&outlet=&available_only=` | `get_available_seats` | `seats.list_seats` |
| GET | `/api/me/seat` | (`get_my_applications`에 포함) | `seats.get_active` |

**목록 응답**
목록은 2.1에 따라 객체로 감싼다. 키는 `/api/terms` → `terms`, `/api/me/courses` → `courses`, `/api/scholarships` → `scholarships`, `/api/study-rooms` → `rooms`다. 항목 필드는 `contracts.py`의 `TermSummary`·`CourseRef`·`ScholarshipSummary`·`RoomRef`와 같다. `CourseRef`는 `term_id`를 포함해 재수강처럼 학기만 다른 같은 강의를 구분한다. `/api/me/seat`은 `{ "active_seat": {...} | null }`이다(4.2 `active_seat`와 같은 필드).

`GET /api/terms`는 `demo_date` 기준 현재 학기와 다음 학기(아직 시작하지 않은 가장 가까운 학기)를 함께 내려 준다. 화면은 이 값을 `academic-eligibility`의 `target_term_id` 등 학기 기본값으로 쓴다. 해당 학기가 없으면 `null`이다.
```json
{ "terms": [ { "term_id": "2026-1", "label": "2026학년도 1학기" },
             { "term_id": "2026-2", "label": "2026학년도 2학기" },
             { "term_id": "2027-1", "label": "2027학년도 1학기" } ],
  "current_term_id": "2026-2", "next_term_id": "2027-1" }
```

### 4.0 서비스 계약 (`backend/services/contracts.py`)

REST와 GPT 툴은 같은 서비스 함수를 호출한다. 시그니처와 반환 타입의 기준은 `backend/services/contracts.py`이며, 이 절과 다르면 이 절을 먼저 고친다.

**공통 인자**
모든 서비스·판정 함수는 `(conn, ctx, ...인자)` 순서로 받는다. `conn`은 `sqlalchemy.Connection`이고, `ctx`는 `ServiceContext(student_id, demo_date, now_kst, seat_operation_check)`다. `now_kst`는 열람실 운영시간 검사에만 쓴다. 함수 안에서 현재 날짜를 직접 조회하거나 전역 상태를 쓰지 않는다.

**오류 처리**
| 함수 종류 | 실패 시 |
|---|---|
| 판정 (`rules.check_*`) | `ErrorBody \| None`을 반환한다. 자격 없음은 정상 결과다 |
| 조회·실행 | `ServiceError(ErrorBody)` 예외를 던진다 |

REST 계층은 예외를 2.2의 에러 형식으로, 툴 계층은 `function_call_output` JSON으로 변환한다.

**쓰기 함수와 사전 검사**
| GPT 툴 | 실행 함수 | 사전 검사 함수 | 구현 담당 |
|---|---|---|---|
| `apply_scholarship(scholarship_id)` | `scholarships.apply` | `rules.check_scholarship` | S-03 |
| `apply_academic_application(type, target_term_id, reason?)` | `applications.apply_academic` | `rules.check_academic` | S-04 |
| `assign_seat(seat_id)` | `seats.assign` | `rules.check_seat_assign(seat_id)` | S-05 |
| `release_seat()` | `seats.release` | `rules.check_seat_release()` | S-05 |
| `cancel_application(kind, application_id)` | `applications.cancel` | `rules.check_cancel(kind, application_id)` | kind=scholarship: S-03, academic: S-04 |

- 실행 함수는 **호출하는 쪽(승인 게이트)이 연 트랜잭션 안에서** 실행된다. 받은 `conn`은 이미 `BEGIN IMMEDIATE` 상태이며, 실행 함수는 `BEGIN`·`COMMIT`·`ROLLBACK`을 하지 않는다. 같은 `conn`으로 사전 검사를 다시 수행한 뒤 변경하고, 실패하면 `ServiceError`를 던진다. 롤백, 초안의 `FAILED` 기록, 커밋 후 재조회(Verify)는 호출하는 쪽이 한다(DB_SPEC 6.1 정합성).
- 휴·복학 신청의 학기 수는 인자로 받지 않고 내부에서 1로 고정한다.
- 실행 결과는 공통 `WriteResult(type, id, status, message)`다. `status`는 신청류가 `PENDING` / `CANCELLED`, 좌석이 `ASSIGNED` / `RELEASED`다. `type`은 `scholarship_application` / `academic_application` / `application_cancel` / `seat_assignment` / `seat_release`이며, `seat_assignment`만 4.7·6.1의 좌석 필드를 추가로 가진다.

**계층 경계**
- 강의 별칭(`course_query`)을 `course_id`로 바꾸는 Entity Resolver는 툴 계층에서 호출한다. 서비스는 `course_id`만 받는다.
- 좌석 조건 인자는 서비스·툴 모두 `want_window` / `want_outlet`이다. REST의 `window` / `outlet` 쿼리는 REST 계층에서 변환한다.
- `GET /api/me/dashboard`(여러 서비스 조합)와 `search_policy`(검색 트랙)는 서비스 계약에 포함하지 않는다.

**내부 함수**
- `applications.apply_term_transitions(conn, demo_date) -> list[TermTransition]` — GPT 툴·REST가 아니다. P-03이 `demo_date` 변경 시(7장 `POST /api/admin/demo-date`)와 Mock 승인 직후에 호출하고, S-04가 구현한다.
- 휴·복학 학적 반영과 성적발표일이 지난 학기의 성적 확정을 모두 처리한다(DB_SPEC 3.2). 멱등이다(이미 반영된 신청·확정된 성적은 건너뜀).
- 전체 학생이 대상이므로 `(conn, ctx)` 공통 인자 규칙의 예외다. 실행 함수와 같이 호출하는 쪽이 연 트랜잭션 안에서 실행되며 `BEGIN`·`COMMIT`·`ROLLBACK`을 하지 않는다.
- `TermTransition`은 7장 응답 `transitions[]` 항목(`student_id`, `application_id`, `from`, `to`)과 같으며 학적 반영 건만 담는다. 성적 확정 건은 반환 목록에 넣지 않는다.



### 4.1 `GET /api/me`
```json
{
  "student_id": 1, "student_no": "20240001", "name": "김가상",
  "department": "소프트웨어학과", "admission_term_id": "2024-1",
  "academic_status": "ENROLLED", "leave_semesters_used": 0,
  "demo_date": "2026-11-16"
}
```

### 4.2 `GET /api/me/dashboard`
포털 메인 위젯을 한 번에 채우는 집계 응답. 화면 배치가 바뀌면 이 응답만 조정한다.
```json
{
  "student": { "name": "김가상", "department": "소프트웨어학과", "academic_status": "ENROLLED" },
  "current_term": { "term_id": "2026-2", "label": "2026학년도 2학기" },
  "courses": [ { "course_id": 3, "course_name": "인공지능개론", "professor_name": "이교수" } ],
  "last_term_gpa": { "term_id": "2026-1", "gpa": 4.2, "earned_credits": 18 },
  "active_seat": { "room_name": "8층 제1열람실", "seat_no": "193", "assigned_at": "2026-11-16T03:12:45Z" },
  "pending_applications": 1
}
```

### 4.3 `GET /api/me/grades?term_id=2026-1`
`term_id` 생략 시 전체 학기.
```json
{
  "terms": [{
    "term_id": "2026-1",
    "courses": [
      { "course_id": 1, "course_name": "자료구조", "credits": 3,
        "grade_status": "FINALIZED", "grade_code": "A+", "is_retake": false, "gpa_excluded_reason": null },
      { "course_id": 7, "course_name": "이산수학", "credits": 3,
        "grade_status": "FINALIZED", "grade_code": "B+", "is_retake": true, "gpa_excluded_reason": null }
    ],
    "gpa": 4.2, "attempted_credits": 18, "earned_credits": 18, "has_ongoing": false,
    "academic_warning": false, "grade_release_date": "2026-07-03"
  }],
  "cumulative": { "gpa": 3.98, "earned_credits": 54 }
}
```
`ONGOING` 과목은 `grade_code: null`로 포함하고 평점 계산에서 제외한다(`has_ongoing: true`). `gpa`는 소수점 셋째 자리 이하 **절사** 값이다. 재수강으로 N/A 처리된 이전 성적은 `gpa_excluded_reason: "RETAKEN"`, `grade_code: "N/A"`로 내려준다(표시용, DB에는 원래 성적 보관). `pending_grade_code`는 응답에 포함하지 않는다. 확정된 학점이 없으면(진행 중인 학기, 수강 기록 없음) 학기·누적 `gpa`는 `null`이고 `attempted_credits`·`earned_credits`는 0이다. `0.0`으로 내려 "평점 0.0"으로 안내되는 일을 막는다.

### 4.4 `GET /api/me/courses/{course_id}/attendance`
```json
{
  "course": { "course_id": 3, "term_id": "2026-2", "course_code": "CS101", "course_name": "인공지능개론", "section": "01" },
  "summary": { "PRESENT": 10, "LATE": 1, "ABSENT": 2, "EXCUSED": 0 },
  "records": [
    { "session_date": "2026-09-08", "session_no": 1, "status": "PRESENT" }
  ],
  "note": "기록이 없는 수업일은 결석으로 처리하지 않습니다."
}
```
`demo_date`보다 뒤 날짜의 출결 기록은 응답에서 제외한다. 메뉴 경로는 `course_id`를 직접 받는다. 별칭("AI개론") 해석은 채팅 경로의 GPT 툴에서만 Entity Resolver가 수행한다.

### 4.5 `GET /api/scholarships/{scholarship_id}/eligibility`
판정 기준은 `policies/rules/scholarship.json`이며, 각 검사 항목에 근거 조항 `source`를 붙인다. `status`는 `ELIGIBLE` / `NEEDS_VERIFICATION` / `PENDING_GRADES` / `NOT_ELIGIBLE` 중 하나다(결정 순서는 `scholarship.json`의 `status_resolution`). 성적 미확정이면 성적 검사는 `passed: null`이고 `basis.finalized: false`, `basis.grade_release_date`가 함께 내려간다. 기준학기가 없으면(입학 첫 학기) `basis.term_id`와 `basis.grade_release_date`는 `null`이다.
```json
{
  "scholarship_id": 4, "name": "면학A장학금", "rule_id": "SCH-MYEONHAK-A",
  "application_method": "PORTAL", "apply_supported": true,
  "status": "ELIGIBLE",
  "basis": { "target_term_id": "2027-1", "target_semester_no": 7, "term_id": "2026-2",
             "finalized": true, "grade_release_date": "2027-01-04" },
  "checks": [
    { "rule": "SCH-NOT-ACADEMIC-WARNING", "required": ">= 1.6", "actual": 2.1, "passed": true, "source": ["SKU-SCHOLAR-011"] },
    { "rule": "SCH-STATUS", "required": "ENROLLED (대상 학기)", "actual": "ENROLLED", "passed": true, "source": ["SKU-SCHOLAR-008"] },
    { "rule": "SCH-REGULAR-TERM", "required": "<= 8", "actual": 7, "passed": true, "source": ["SKU-SCHOLAR-016"] },
    { "rule": "SCH-APPLICATION-WINDOW", "required": "2027-01-26~2027-02-02", "actual": "2027-01-27", "passed": true, "source": ["SKU-SCHOLAR-009"] },
    { "rule": "SCH-MYEONHAK-A.income_bracket", "required": "BASIC_LIVELIHOOD", "actual": "BASIC_LIVELIHOOD", "passed": true, "source": ["SKU-FAQ-017"] },
    { "rule": "SCH-MYEONHAK-A.earned_credits", "required": ">= 12", "actual": 12, "passed": true, "source": ["SKU-SCHOLAR-010"] }
  ],
  "extra_requirements": [],
  "notes": ["등록금 전액 장학이므로 다른 장학금과 이중수혜할 수 없습니다(생활비성 장학 제외)."]
}
```

성적우수장학금처럼 신청 없이 선발되는 장학금은 기준을 충족해도 `application_method: "AUTO_SELECTION"`, `apply_supported: false`로 내려가며, 프론트와 GPT는 “신청이 필요 없다”고 표시한다. 본인 증빙이 필요한 장학금은 확인 가능한 조건을 모두 통과하면 `status: "NEEDS_VERIFICATION"`과 `extra_requirements`(예: “국가유공자 등 (손)자녀 증빙”)를 돌려준다. 학교의 선발·추천은 `selection`으로 따로 내려가며 `status`에 영향을 주지 않는다(예: 성적우수장학금은 `ELIGIBLE` + `selection: ["학과(부)별 성적 70% + 토익 30% 순위 선발"]`).

`GET /api/scholarships`(목록)는 각 장학금의 `application_method`, `apply_supported`, 신청기간을 포함한다.

### 4.5.1 `GET /api/me/scholarship-eligibility` — 전체 일괄 판정
장학금 16종 중 `demo_date` 기준 다음 대상 학기(아직 시작하지 않은 가장 가까운 학기) 행을 한 번에 판정한다. GPT 툴 `check_scholarship_eligibility()`를 인자 없이 호출했을 때와 같은 결과다. 학생 데이터(직전학기 성적, 등록 학기 수, 소득구간)는 한 번만 조회하고 규칙만 반복 적용한다.

```json
{
  "basis": { "target_term_id": "2027-1", "target_semester_no": 7, "term_id": "2026-2",
             "finalized": true, "grade_release_date": "2027-01-04",
             "gpa": 3.42, "earned_credits": 18, "target_term_status": "ENROLLED", "income_bracket": null },
  "results": [
    { "scholarship_id": 1, "rule_id": "SCH-MERIT", "name": "성적우수장학금", "status": "ELIGIBLE",
      "application_method": "AUTO_SELECTION", "apply_supported": false,
      "summary": "15학점·평점 3.0 이상 충족. 신청 없이 학과에서 선발",
      "selection": ["학과(부)별 성적 70% + 토익 30% 순위 선발"], "source": ["SKU-SCHOLAR-010", "SKU-FAQ-016"] },
    { "scholarship_id": 3, "rule_id": "SCH-WORK", "name": "교내근로장학금", "status": "ELIGIBLE",
      "application_method": "NOTICE", "apply_supported": false,
      "summary": "직전학기 9학점 이상 충족", "selection": ["근로 모집 공지 후 선발"], "source": ["SKU-SCHOLAR-010"] },
    { "scholarship_id": 6, "rule_id": "SCH-BOHUN", "name": "보훈장학금", "status": "NEEDS_VERIFICATION",
      "application_method": "EMAIL", "apply_supported": false,
      "extra_requirements": ["국가유공자 등 (손)자녀 증빙"], "source": ["SKU-SCHOLAR-010", "SKU-FAQ-016"] },
    { "scholarship_id": 4, "rule_id": "SCH-MYEONHAK-A", "name": "면학A장학금", "status": "NOT_ELIGIBLE",
      "application_method": "PORTAL", "apply_supported": true,
      "failed": ["소득구간이 기초생활수급이 아님"], "source": ["SKU-FAQ-017"] }
  ],
  "apply_candidates": []
}
```
모든 결과에 `scholarship_id`를 넣어 GPT가 바로 `apply_scholarship(scholarship_id)`로 이어갈 수 있게 한다. `results`는 `ELIGIBLE` → `NEEDS_VERIFICATION` → `PENDING_GRADES` → `NOT_ELIGIBLE` 순으로 정렬하고, `hide_in_summary`인 장학금(특별장학금)은 넣지 않는다. 대신 신청 가능한 장학금은 응답 끝의 `apply_candidates`(포털 신청형이면서 `ELIGIBLE`인 장학금 ID 목록, 없으면 빈 배열)로 알려준다. 개별 검사 항목 전체(`checks[]`)는 단건 API(4.5)에서만 내려 응답 크기를 줄인다.

성적발표일 전(`basis.finalized: false`)에는 성적 외 조건만 판정된다. 예(`demo_date` 2026-11-16):
```json
{ "basis": { "target_term_id": "2027-1", "target_semester_no": 7, "term_id": "2026-2",
             "finalized": false, "grade_release_date": "2027-01-04", "target_term_status": "ENROLLED" },
  "results": [
    { "scholarship_id": 1, "rule_id": "SCH-MERIT", "name": "성적우수장학금", "status": "PENDING_GRADES",
      "application_method": "AUTO_SELECTION", "apply_supported": false,
      "summary": "2026-2 성적 확정(2027-01-04) 후 판정", "source": ["SKU-SCHOLAR-010"] },
    { "scholarship_id": 4, "rule_id": "SCH-MYEONHAK-A", "name": "면학A장학금", "status": "NOT_ELIGIBLE",
      "application_method": "PORTAL", "apply_supported": true,
      "failed": ["소득구간이 기초생활수급이 아님"], "source": ["SKU-FAQ-017"] } ],
  "apply_candidates": [] }
```
성적 외 조건에서 이미 실패한 장학금(위의 면학A)은 성적 확정 전이라도 `NOT_ELIGIBLE`이다.

`GET /api/me/academic-eligibility?type=LEAVE|RETURN&target_term_id=`도 같은 `checks[]` 구조를 쓴다(근거: `rules/leave.json`, `rules/return.json`). `type=LEAVE`는 일반휴학과 재휴학을 함께 뜻하며, 응답의 `leave_kind`(`GENERAL`/`RE_LEAVE`)로 서버가 판정한 구분을 알려준다. 군입대·창업 등 다른 휴학 유형은 API로 신청·판정하지 않는다.

```json
// GET /api/me/academic-eligibility?type=LEAVE&target_term_id=2027-1  (휴학 중 학생)
{
  "type": "LEAVE", "leave_kind": "RE_LEAVE", "target_term_id": "2027-1",
  "eligible": true,
  "checks": [
    { "rule": "LEAVE-CONSECUTIVE-LIMIT", "required": "<= 4", "actual": 2, "passed": true, "source": ["SKU-LEAVE-009", "SKU-FAQ-002"] },
    { "rule": "LEAVE-RE-LEAVE-WINDOW", "required": "2027-01-18 ~ 2027-01-29", "actual": "2027-01-20", "passed": true, "source": ["SKU-LEAVE-009", "SKU-FAQ-007"] }
  ]  // 일부 검사 항목 생략
}
```

### 4.6 `GET /api/me/applications`
```json
{
  "scholarship_applications": [
    { "application_id": 5, "scholarship_name": "성적우수장학금", "status": "PENDING",
      "applied_at": "2026-11-16T03:10:00Z", "cancellable": true }
  ],
  "academic_applications": [
    { "application_id": 2, "type": "LEAVE", "target_term_id": "2027-1",
      "leave_kind": "GENERAL", "requested_semesters": 1, "status": "APPROVED", "applied_to_status_at": null, "cancellable": false }
  ],
  "active_seat": null
}
```

### 4.7 `GET /api/study-rooms/{room_id}/seats`
```json
{
  "room": { "room_id": 1, "name": "8층 제1열람실", "location": "학술정보관 8층" },
  "seats": [
    { "seat_id": 8, "seat_no": "193", "is_window": true, "has_outlet": true,
      "state": "AVAILABLE" }
  ],
  "counts": { "total": 12, "available": 11, "in_use": 0, "disabled": 1 },
  "operation": { "date": "2026-11-16", "mode": "OPEN", "hours": "06:00~23:00", "open_now": true }
}
```
`state`: `AVAILABLE` / `IN_USE` / `DISABLED` / `MINE`. 좌석 배치도 화면은 이 응답으로 그린다. `operation.mode`는 `CLOSED`(휴관일) / `OPEN` / `OPEN_24H`이며 `library_operation_days`와 요일 기본값(토·일 휴관)으로 정한다. `open_now: false`이면 발급 요청은 `OUT_OF_PERIOD`가 된다(반납은 가능).

---

## 5. 채팅 API

### 5.1 대화 상태 저장

- 서버는 `conversation_id → 대화 항목(items) 목록`을 **프로세스 메모리**에 보관한다(로컬 단일 프로세스 데모). 항목은 사용자 메시지, LLM 출력 항목(암호화된 추론·`function_call`·assistant 메시지), `function_call_output`을 **원본 형태와 순서 그대로** 저장한다(아키텍처 6.5). 이 원본 목록은 API 응답으로 내보내지 않고, 화면용 `messages`는 따로 만든다.
- 서버를 재시작하면 대화 기록은 사라지고, 남아 있던 `PREPARED` 초안은 시작 시 `EXPIRED`로 정리한다.
- 대화 하나는 로그인 세션 하나에 속한다. 다른 세션의 `conversation_id`로는 접근할 수 없다(404).
- 서버를 켜 둔 동안 대화는 계속 쌓이며, 시연용이므로 기록 잘라내기는 하지 않는다. LLM 요청마다 서버가 대화 기록 전체를 `input`으로 보낸다(`previous_response_id` 미사용, 아키텍처 2.1).
- **[새 대화]:** `DELETE /api/chat/{conversation_id}`로 메모리에서 지우고, 다음 `POST /api/chat`을 `conversation_id` 없이 보내 새 대화를 시작한다. 대기 중인 승인 초안은 `SUPERSEDED` 처리한다.
- 로그아웃(`POST /api/demo/logout`) 시 그 세션의 대화도 함께 지운다.

### 5.2 `POST /api/chat`
```json
// 요청
{ "conversation_id": "c_7f3a...", "message": "8층 도서관 창가 자리 신청해 줘" }
```
`conversation_id`를 생략하면 새 대화를 만든다. 승인 대기 중에 이 API가 호출되면 대기 초안을 `SUPERSEDED`로 처리한 뒤 새 메시지를 처리한다.

```json
// 응답 200 — 승인 카드가 생긴 경우
{
  "conversation_id": "c_7f3a...",
  "messages": [
    { "type": "tool_activity", "tool": "get_available_seats", "label": "빈 좌석 조회" },
    { "type": "text", "role": "assistant",
      "text": "확인 결과 8층 제1열람실 창가 자리는 193번이 비어 있습니다." },
    { "type": "approval_card", "card": {
        "action_id": "a_19c2...",
        "action_type": "ASSIGN_SEAT",
        "title": "열람실 좌석 발급",
        "question": "193번으로 신청할까요?",
        "fields": [
          { "label": "열람실", "value": "8층 제1열람실" },
          { "label": "좌석", "value": "193번 (창가)" }
        ],
        "warning": null,
        "status": "PREPARED",
        "expires_at": "2026-11-16T03:17:45Z"
    } }
  ],
  "awaiting_approval": true
}
```

| `messages[].type` | 의미 | 프론트 표시 |
|---|---|---|
| `user` | 사용자 메시지(`role: "user"`). 대화 복원(5.3)에만 나온다 | 오른쪽 말풍선 |
| `text` | GPT 응답 문장(`role: "assistant"`) | 말풍선 |
| `tool_activity` | 이번 턴에 실행된 읽기 툴 | “빈 좌석 조회 중…” 같은 작은 상태 줄 (선택) |
| `approval_card` | 승인 대기 쓰기 작업 | 카드 + [네] [아니요] 버튼 |
| `notice` | 서버 고정 안내 (오류, 루프 초과 등) | 회색 시스템 문구 |

`warning`은 작업 유형별 서버 고정 문구다(아키텍처 6.3 표). 휴학 신청 카드 예:

```json
{ "action_type": "APPLY_LEAVE", "title": "휴학 신청", "question": "2026학년도 2학기 일반휴학을 신청할까요?",
  "fields": [ { "label": "구분", "value": "일반휴학" }, { "label": "대상 학기", "value": "2026학년도 2학기 (1학기)" } ],
  "warning": "휴학 신청 전 학과(부)장 면담(또는 유선상담)이 필요합니다. 승인 후 같은 학기 안에서 휴학·복학을 번복할 수 없습니다." }
```

**승인 카드 필드는 서버가 `payload_json`으로 렌더링한다.** GPT 문장과 카드 내용이 다르면 카드가 기준이다.

### 5.3 `GET /api/chat/{conversation_id}`
화면 새로고침·페이지 이동 후 채팅 패널 복원용. 사용자 메시지와 위 메시지 타입 목록을 시간순으로 반환한다. `approval_card`는 현재 상태(`CONFIRMED`, `EXPIRED` 등)로 갱신해서 돌려준다. 사용자 메시지는 `{ "type": "user", "role": "user" }`이며, `tool_activity`도 실행된 순서대로 함께 복원된다.
```json
{ "conversation_id": "c_7f3a...",
  "messages": [
    { "type": "user", "role": "user", "text": "8층 도서관 창가 자리 신청해 줘" },
    { "type": "tool_activity", "tool": "get_available_seats", "label": "빈 좌석 조회" },
    { "type": "text", "role": "assistant", "text": "확인 결과 8층 제1열람실 창가 자리는 193번이 비어 있습니다." },
    { "type": "approval_card", "card": { "action_id": "a_19c2...", "action_type": "ASSIGN_SEAT", "title": "열람실 좌석 발급",
        "question": "193번으로 신청할까요?", "fields": [ { "label": "좌석", "value": "193번 (창가)" } ],
        "warning": null, "status": "CONFIRMED", "expires_at": "2026-11-16T03:17:45Z" } },
    { "type": "text", "role": "assistant", "text": "8층 제1열람실 193번 좌석이 발급되었습니다." }
  ],
  "awaiting_approval": false }
```

### 5.4 응답 방식
MVP는 **비스트리밍**(턴이 끝나면 한 번에 응답)이다. 툴 호출이 여러 번이면 수 초가 걸릴 수 있으므로 프론트는 전송 후 “처리 중” 표시를 하고 입력창을 잠근다. 스트리밍(SSE)은 필요해지면 `POST /api/chat/stream`으로 추가한다.

---

## 6. 승인 카드 API

### 6.1 `POST /api/actions/{action_id}/confirm` — [네]
1. 세션 학생이 초안 소유자인지 확인 (아니면 404)
2. 승인 게이트가 `BEGIN IMMEDIATE` → 초안 상태·만료 재확인 → 실행 함수 호출(내부에서 자격 재검사·변경) → 초안 `CONFIRMED` → `COMMIT`. 실행 함수가 `ServiceError`를 던지면 롤백한 뒤 **별도 트랜잭션**으로 초안을 `FAILED` + `error_code`로 기록한다(DB_SPEC 6.1)
3. 결과 재조회 후 GPT에 `function_call_output`으로 전달하고 Agent 루프 재개
4. 루프 결과를 `POST /api/chat`과 **같은 형식**으로 반환

```json
// 응답 200
{
  "conversation_id": "c_7f3a...",
  "action": { "action_id": "a_19c2...", "status": "CONFIRMED",
    "result": { "type": "seat_assignment", "id": 41, "status": "ASSIGNED",
      "message": "8층 제1열람실 193번 좌석이 발급되었습니다.",
      "room_name": "8층 제1열람실", "seat_no": "193" } },
  "messages": [
    { "type": "text", "role": "assistant", "text": "8층 제1열람실 193번 좌석이 발급되었습니다." }
  ],
  "awaiting_approval": false,
  "invalidate": ["dashboard", "seats", "applications"]
}
```

`invalidate`는 프론트가 다시 불러와야 할 화면 데이터 목록이다. 채팅에서 발급한 좌석이 메뉴 화면에도 바로 반영되게 한다.

| 상황 | HTTP | 응답 |
|---|---|---|
| 정상 실행 | 200 | `status: CONFIRMED` |
| 이미 `CONFIRMED` (재전송·중복 클릭) | 200 | 저장된 결과 그대로, GPT 재호출 없음 |
| 실행 중 실패 (좌석 선점 등) | 200 | `status: FAILED`, `error_code`, GPT의 후속 안내 메시지 |
| 이미 `CANCELLED`/`SUPERSEDED` | 409 | `DRAFT_NOT_PENDING` |
| 만료 | 410 | `DRAFT_EXPIRED` (초안은 `EXPIRED`로 변경) |

실행 실패를 200으로 돌려주는 이유: 초안 처리 자체는 정상 완료됐고, 결과가 실패일 뿐이다. 실패는 GPT가 이어서 다른 좌석 제안 등으로 응답한다.

### 6.2 `POST /api/actions/{action_id}/decline` — [아니요]
초안 `CANCELLED` → GPT에 `USER_DECLINED` 전달 → 루프 재개. 응답 형식은 6.1과 같다.

### 6.3 `GET /api/actions/{action_id}`
카드 상태 확인용 (만료 타이머 표시, 새로고침 복원). 세션 학생의 초안이 아니면 404다. `card`는 5.2 `approval_card.card`와 같은 형식이며, `result`는 `CONFIRMED`일 때 6.1의 `result`, `error_code`는 `FAILED`일 때만 값이 있다.
```json
{ "action_id": "a_19c2...", "status": "FAILED",
  "card": { "action_id": "a_19c2...", "action_type": "ASSIGN_SEAT", "title": "열람실 좌석 발급", "question": "193번으로 신청할까요?",
            "fields": [ { "label": "좌석", "value": "193번 (창가)" } ], "warning": null, "status": "FAILED",
            "expires_at": "2026-11-16T03:17:45Z" },
  "result": null, "error_code": "SEAT_TAKEN" }
```

---

## 7. Mock 승인·관리 API

실제 학교에서 지도교수·학과(부)장이 하는 휴·복학 승인을 데모에서 대신하는 API다(`SKU-FAQ-006`). 로컬 데모 전용이다. 학생 세션으로는 호출할 수 없고, 요청 헤더 `X-Admin-Token`이 `.env`의 `ADMIN_TOKEN`과 일치해야 하며, 없거나 다르면 403 `FORBIDDEN`이다. 프론트 코드·빌드 설정에는 토큰을 넣지 않는다. Mock 승인 패널이 처음 열릴 때 토큰을 입력받아 브라우저 `sessionStorage`에 두고 요청마다 헤더로 보낸다(탭을 닫으면 다시 입력).

| HTTP | Endpoint | 기능 |
|---|---|---|
| GET | `/api/admin/applications?status=PENDING` | 처리 대기 휴·복학 신청 목록 |
| POST | `/api/admin/applications/{application_id}/decide` | 승인·반려 `{ "decision": "APPROVED" \| "REJECTED" }` |
| GET | `/api/admin/demo-date` | 현재 `demo_date` |
| POST | `/api/admin/demo-date` | `{ "demo_date": "2027-03-02" }` 변경 후 `apply_term_transitions()` 실행(휴·복학 학적 반영 + 성적발표일 지난 학기 성적 확정), 반영 내역 반환 |
| GET | `/api/admin/seat-hours-check` | 좌석 운영 검사 현재 설정 `{ "enabled": true }` |
| POST | `/api/admin/seat-hours-check` | `{ "enabled": false }` 좌석 운영 검사(휴관일·06:00~23:00) 켜기/끄기 (시연 요일·시간대 대비) |
| GET | `/api/admin/library-days?from=&to=` | 열람실 운영일 예외 목록 |
| PUT | `/api/admin/library-days/{date}` | `{ "mode": "OPEN_24H", "note": "기말고사 24시간 개방" }` 날짜별 운영 예외 등록·변경 (`DELETE`로 기본값 복귀) |
| POST | `/api/admin/reset` | DB를 시드 상태로 재생성, `demo_date` 초기화, 대화 메모리·로그 초기화 |

```json
// POST /api/admin/demo-date 응답
{ "demo_date": "2027-03-02",
  "transitions": [ { "student_id": 1, "application_id": 2, "from": "ENROLLED", "to": "ON_LEAVE" } ] }
```

```json
// GET /api/admin/applications?status=PENDING 응답 (status 생략 시 전체)
{ "applications": [
  { "application_id": 7, "student_id": 1, "student_name": "김가상", "type": "LEAVE", "leave_kind": "GENERAL",
    "target_term_id": "2027-1", "reason": null, "status": "PENDING", "applied_at": "2026-11-16T03:10:00Z",
    "decided_at": null, "applied_to_status_at": null } ] }

// POST /api/admin/applications/{application_id}/decide 응답 — 승인 직후 apply_term_transitions() 결과 포함(반려면 빈 배열)
// 이미 처리된 신청(APPROVED·REJECTED·CANCELLED)을 다시 decide하면 409 DRAFT_NOT_PENDING
{ "application_id": 7, "status": "APPROVED", "decided_at": "2026-11-16T03:20:00Z", "transitions": [] }

// GET·POST /api/admin/seat-hours-check 응답
{ "enabled": false }

// GET /api/admin/library-days?from=2026-12-01&to=2026-12-31 응답 — 예외로 등록된 날짜만
{ "days": [ { "date": "2026-12-14", "mode": "OPEN_24H", "note": "2학기 기말고사 24시간 개방" } ] }

// PUT /api/admin/library-days/{date} 응답은 등록된 항목 하나, DELETE는 204

// POST /api/admin/reset 응답
{ "demo_date": "2026-11-16", "seat_operation_check": true }
```

---

## 8. 에러·결과 코드

GPT 툴 결과의 `status`/`code`와 REST 에러 `code`가 공유한다.

| 코드 | 의미 | 주 발생 위치 |
|---|---|---|
| `UNAUTHENTICATED` | 로그인 필요 | 모든 학생 API |
| `NOT_FOUND` | 리소스 없음 또는 본인 것 아님 | 조회, 초안 |
| `INVALID_PARAMETER` | 파라미터 형식 오류 | 조회 |
| `INVALID_TOOL_CALL` | 등록되지 않은 툴·인자 | GPT 툴 |
| `APPLY_NOT_SUPPORTED` | 포털 신청형이 아닌 장학금 등 대행 불가 작업 (신청 방법 안내 포함) | 장학 |
| `AMBIGUOUS_ENTITY` | 강의·장학금 후보가 여러 개 | GPT 툴 (출결, 장학) |
| `NO_RELEVANT_POLICY` | 관련 학칙 조항 없음 | `search_policy` |
| `NOT_ELIGIBLE` | 자격 미달 | 장학·휴복학 |
| `OUT_OF_PERIOD` | 신청 기간 아님 | 장학·휴복학 |
| `DUPLICATE_APPLICATION` | 이미 신청함 | 장학·휴복학 |
| `NOT_CANCELLABLE` | `PENDING`이 아닌 신청 취소 시도 | 취소 |
| `SEAT_TAKEN` | 다른 학생이 사용 중 | 좌석 |
| `STUDENT_HAS_SEAT` | 이미 활성 좌석 보유 | 좌석 |
| `SEAT_DISABLED` | 이용 불가 좌석 | 좌석 |
| `NO_ACTIVE_SEAT` | 반납할 좌석 없음 | 좌석 |
| `ONE_APPROVAL_AT_A_TIME` | 이미 승인 대기 작업 있음 | 승인 게이트 |
| `USER_DECLINED` | [아니요] 클릭 | 툴 결과 |
| `USER_SUPERSEDED` | 대기 중 새 메시지 입력 | 툴 결과 |
| `DRAFT_NOT_PENDING` | 이미 처리된 초안 | 승인 API |
| `DRAFT_EXPIRED` | 초안 만료 | 승인 API |
| `VERIFY_FAILED` | 실행 후 재조회 불일치 | 승인 API |
| `LLM_UNAVAILABLE` | GPT API 오류 | 채팅 |
| `LLM_USAGE_LIMIT` | ChatGPT 플랜 사용량 한도 도달 (재시도 안 함, API 키 전환 필요) | 채팅 |
| `TOOL_LOOP_LIMIT` | 한 턴 툴 호출 8회 초과 | 채팅 |
| `FORBIDDEN` | 타인 리소스·관리자 전용 접근 | 모든 API |

---

## 9. 확장 시: 메뉴에서 쓰기 작업

메뉴 화면에 “신청” 버튼을 추가하게 되면 채팅과 같은 승인 흐름을 재사용한다.

| HTTP | Endpoint | 동작 |
|---|---|---|
| POST | `/api/me/actions` | `{ "action_type": "ASSIGN_SEAT", "payload": { "seat_id": 8 } }` → Approval Gate 사전 검사 → 승인 카드 반환 |
| POST | `/api/actions/{id}/confirm` | 6.1과 동일 (`conversation_id` 없는 초안은 GPT 재개 없이 결과만 반환) |

이 경우 `action_drafts.conversation_id`·`call_id`를 NULL 허용으로 바꾸고 `UNIQUE (conversation_id, call_id)`는 둘 다 NOT NULL일 때만 적용한다.

---

## 10. 구현 메모

- **모델:** 요청·응답마다 Pydantic 모델을 정의한다. `/docs`(Swagger UI)가 프론트와의 계약서가 된다.
- **라우터 구성:** `api/demo.py`, `api/me.py`, `api/scholarships.py`, `api/study_rooms.py`, `api/chat.py`, `api/actions.py`, `api/admin.py`.
- **세션:** Starlette `SessionMiddleware` + `.env`의 `SESSION_SECRET`. 쿠키는 `HttpOnly`, `SameSite=Lax`.
- **개발 환경:** Vite 개발 서버의 `/api` 프록시로 FastAPI(`localhost:8000`)에 연결 → CORS 설정 불필요.
- **시연 환경:** 프론트 빌드 결과물을 FastAPI가 정적 파일로 서빙 → 서버 하나로 실행.
- **테스트:** 각 엔드포인트는 서비스 함수 테스트와 별도로 `TestClient`로 권한(타인 리소스 404), 승인 API 상태 전이(200/409/410), `invalidate` 목록을 검증한다.
