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
