"""Fixed demo seed data (B-02). All people, grades and applications are fictional.

Values follow docs/DB_SPEC.md section 7 and specs/003-db-seed/data-model.md section 2.
Nothing here reads the clock or uses randomness: every reset yields the same rows,
record timestamps included (UTC, 'YYYY-MM-DD HH:MM:SS').
"""
from __future__ import annotations

from datetime import date, timedelta

# ---------------------------------------------------------------- 학기 (10)
TERM_COLUMNS = ("term_id", "academic_year", "semester", "start_date", "end_date",
                "leave_return_apply_start", "leave_return_apply_end",
                "quarter_line_date", "grade_release_date")
TERMS = [
    ("2022-2", 2022, 2, "2022-09-01", "2023-02-28", "2022-07-20", "2022-07-31", "2022-09-29", "2023-01-04"),
    ("2023-1", 2023, 1, "2023-03-02", "2023-08-31", "2023-01-19", "2023-01-30", "2023-03-27", "2023-07-03"),
    ("2023-2", 2023, 2, "2023-09-01", "2024-02-29", "2023-07-20", "2023-07-31", "2023-09-29", "2024-01-04"),
    ("2024-1", 2024, 1, "2024-03-02", "2024-08-31", "2024-01-19", "2024-01-30", "2024-03-27", "2024-07-03"),
    ("2024-2", 2024, 2, "2024-09-01", "2025-02-28", "2024-07-20", "2024-07-31", "2024-09-29", "2025-01-04"),
    ("2025-1", 2025, 1, "2025-03-02", "2025-08-31", "2025-01-19", "2025-01-30", "2025-03-27", "2025-07-03"),
    ("2025-2", 2025, 2, "2025-09-01", "2026-02-28", "2025-07-20", "2025-07-31", "2025-09-29", "2026-01-04"),
    ("2026-1", 2026, 1, "2026-03-03", "2026-08-31", "2026-01-19", "2026-01-30", "2026-03-27", "2026-07-03"),
    ("2026-2", 2026, 2, "2026-09-01", "2027-02-28", "2026-07-20", "2026-07-31", "2026-09-29", "2027-01-04"),
    ("2027-1", 2027, 1, "2027-03-02", "2027-08-31", "2027-01-18", "2027-01-29", "2027-03-29", "2027-07-02"),
]

# ---------------------------------------------------------------- 학생 (15, A~O)
STUDENT_COLUMNS = ("student_id", "student_no", "name", "department", "admission_term_id",
                   "admission_type", "entry_term_id", "academic_status", "registered_semesters",
                   "income_bracket", "leave_semesters_used", "consecutive_leave_semesters")
_CS, _SW, _AI = "컴퓨터공학과", "소프트웨어학과", "인공지능학과"
STUDENTS = [
    # A 성적 우수 / 이번 학기·다음 학기 휴학 시나리오
    (1, "20240101", "가상학생A", _CS, "2024-1", "NEW", "2024-1", "ENROLLED", 6, "Q8", 0, 0),
    # B 학사경고 (2026-2 예정 평점 1.40)
    (2, "20250102", "가상학생B", _SW, "2025-1", "NEW", "2025-1", "ENROLLED", 4, "Q5", 0, 0),
    # C 연속 1학기 휴학 (2026-2), 복학 시나리오
    (3, "20240203", "가상학생C", _AI, "2024-2", "NEW", "2024-2", "ON_LEAVE", 4, "Q6", 1, 1),
    # D 휴학 신청 PENDING 보유 (중복 신청 차단)
    (4, "20250104", "가상학생D", _CS, "2025-1", "NEW", "2025-1", "ENROLLED", 4, "Q7", 0, 0),
    # E 활성 좌석 보유
    (5, "20240105", "가상학생E", _SW, "2024-1", "NEW", "2024-1", "ENROLLED", 6, "Q9", 0, 0),
    # F 인공지능개론 출결
    (6, "20250106", "가상학생F", _AI, "2025-1", "NEW", "2025-1", "ENROLLED", 4, "Q4", 0, 0),
    # G 8층 창가 좌석 신청 (193번)
    (7, "20240107", "가상학생G", _CS, "2024-1", "NEW", "2024-1", "ENROLLED", 6, "Q3", 0, 0),
    # H 2026-2 신입생 (입학학기)
    (8, "20260208", "가상학생H", _SW, "2026-2", "NEW", "2026-2", "ENROLLED", 1, None, 0, 0),
    # I 군입대 휴학 문의
    (9, "20250209", "가상학생I", _CS, "2025-2", "NEW", "2025-2", "ENROLLED", 3, "Q10", 0, 0),
    # J 2026-2 편입생 (3학년 편입 인정 4학기 + 1)
    (10, "20260210", "가상학생J", _AI, "2026-2", "TRANSFER", "2026-2", "ENROLLED", 5, None, 0, 0),
    # K 연속 4학기 휴학 (2025-1 ~ 2026-2)
    (11, "20230111", "가상학생K", _CS, "2023-1", "NEW", "2023-1", "ON_LEAVE", 4, "Q6", 4, 4),
    # L 기초생활수급 (면학A, 2026-2 예정 평점 2.12)
    (12, "20240112", "가상학생L", _SW, "2024-1", "NEW", "2024-1", "ENROLLED", 6, "BASIC_LIVELIHOOD", 0, 0),
    # M 재수강 (2026-1 데이터베이스 F → 2026-2 재수강)
    (13, "20240113", "가상학생M", _CS, "2024-1", "NEW", "2024-1", "ENROLLED", 6, "Q5", 0, 0),
    # N 8학기 등록 중 (2026-2가 8학기)
    (14, "20230114", "가상학생N", _AI, "2023-1", "NEW", "2023-1", "ENROLLED", 8, "Q2", 0, 0),
    # O 9학기 이상 저학점 신청 (2026-2가 9학기, 9학점)
    (15, "20220215", "가상학생O", _SW, "2022-2", "NEW", "2022-2", "ENROLLED", 9, "Q4", 0, 0),
]

# Login-screen description per student (API_SPEC 3장 `scenario`). Display only: not a DB column, and no
# service or judgement reads it.
SCENARIOS = {
    1: "성적 우수 · 다음 학기 휴학 신청",
    2: "학사경고 예정",
    3: "휴학 중 · 복학 신청",
    4: "휴학 신청 접수 대기 중",
    5: "열람실 좌석 사용 중",
    6: "인공지능개론 출결 조회",
    7: "8층 창가 좌석 발급",
    8: "2026-2 신입생",
    9: "군입대 휴학 문의",
    10: "2026-2 편입생",
    11: "연속 4학기 휴학 중",
    12: "기초생활수급 · 면학A장학금 신청",
    13: "재수강 (데이터베이스)",
    14: "8학기 등록 중",
    15: "9학기 이상 · 저학점 등록",
}

# ---------------------------------------------------------------- 강의 (18, 전부 3학점)
COURSE_COLUMNS = ("course_id", "term_id", "course_code", "section", "course_name",
                  "professor_name", "credits", "schedule_text")
COURSES = [
    (1, "2026-1", "CS201", "01", "자료구조", "가상교수1", 3, "월 1-3교시"),
    (2, "2026-1", "CS301", "01", "데이터베이스", "가상교수2", 3, "화 1-3교시"),
    (3, "2026-1", "MA201", "01", "선형대수", "가상교수3", 3, "수 1-3교시"),
    (4, "2026-1", "MA202", "01", "확률과통계", "가상교수4", 3, "목 1-3교시"),
    (5, "2026-1", "CS202", "01", "컴퓨터구조", "가상교수5", 3, "금 1-3교시"),
    (6, "2026-1", "GE101", "01", "글쓰기와표현", "가상교수6", 3, "월 4-6교시"),
    (7, "2026-2", "AI101", "01", "인공지능개론", "가상교수7", 3, "월 1-3교시"),
    (8, "2026-2", "AI101", "02", "인공지능개론", "가상교수7", 3, "화 1-3교시"),
    (9, "2026-2", "AI102", "01", "인공지능프로그래밍", "가상교수8", 3, "수 1-3교시"),
    (10, "2026-2", "AI301", "01", "자연어처리", "가상교수9", 3, "목 1-3교시"),
    (11, "2026-2", "CS302", "01", "운영체제", "가상교수5", 3, "금 1-3교시"),
    (12, "2026-2", "CS303", "01", "컴퓨터네트워크", "가상교수10", 3, "월 4-6교시"),
    (13, "2026-2", "CS304", "01", "알고리즘", "가상교수1", 3, "화 4-6교시"),
    (14, "2026-2", "CS305", "01", "소프트웨어공학", "가상교수11", 3, "수 4-6교시"),
    (15, "2026-2", "AI201", "01", "머신러닝", "가상교수9", 3, "목 4-6교시"),
    (16, "2026-2", "CS306", "01", "웹프로그래밍", "가상교수12", 3, "금 4-6교시"),
    (17, "2026-2", "CS301", "01", "데이터베이스", "가상교수2", 3, "화 7-9교시"),
    (18, "2026-2", "GE201", "01", "대학영어", "가상교수13", 3, "수 7-9교시"),
]
# Weekday offset from Monday for each 2026-2 course (matches schedule_text).
_WEEKDAY = {7: 0, 8: 1, 9: 2, 10: 3, 11: 4, 12: 0, 13: 1, 14: 2, 15: 3, 16: 4, 17: 1, 18: 2}

# ---------------------------------------------------------------- 수강 (46)
ENROLLMENT_COLUMNS = ("enrollment_id", "student_id", "course_id", "grade_status", "grade_code",
                      "is_retake", "gpa_excluded_reason", "pending_grade_code")


def _final(student, course, grade, excluded=None):
    return (student, course, "FINALIZED", grade, 0, excluded, None)


def _ongoing(student, course, pending, retake=0):
    return (student, course, "ONGOING", None, retake, None, pending)


_ENROLLMENTS = [
    # 2026-1 (확정)
    _final(3, 1, "A0"), _final(3, 2, "B+"), _final(3, 3, "A0"), _final(3, 4, "B0"), _final(3, 5, "B+"),
    _final(13, 2, "F", "RETAKEN"), _final(13, 6, "B0"),
    _final(14, 1, "B0"), _final(14, 3, "B+"),
    # 2026-2 (진행, 예정 성적)
    _ongoing(1, 7, "A+"), _ongoing(1, 10, "A+"), _ongoing(1, 11, "A+"),
    _ongoing(1, 12, "A0"), _ongoing(1, 13, "A0"), _ongoing(1, 15, "A0"),            # A 4.25
    _ongoing(2, 8, "C0"), _ongoing(2, 9, "D+"), _ongoing(2, 11, "D+"),
    _ongoing(2, 14, "D0"), _ongoing(2, 18, "D0"),                                     # B 1.40
    _ongoing(4, 12, "B0"), _ongoing(4, 16, "B+"),                                     # D
    _ongoing(5, 13, "A0"), _ongoing(5, 18, "B+"),                                     # E
    _ongoing(6, 7, "B+"), _ongoing(6, 14, "B0"), _ongoing(6, 16, "A0"),               # F
    _ongoing(7, 10, "B+"), _ongoing(7, 15, "B0"),                                     # G
    _ongoing(8, 8, "B0"), _ongoing(8, 18, "B+"),                                      # H
    _ongoing(9, 9, "B0"), _ongoing(9, 12, "B+"),                                      # I
    _ongoing(10, 11, "B+"), _ongoing(10, 13, "B0"),                                   # J
    _ongoing(12, 9, "C+"), _ongoing(12, 14, "C0"), _ongoing(12, 16, "C0"), _ongoing(12, 18, "C0"),  # L 2.12
    _ongoing(13, 17, "B+", retake=1), _ongoing(13, 12, "B0"),                         # M
    _ongoing(14, 11, "A0"), _ongoing(14, 15, "B+"),                                   # N
    _ongoing(15, 10, "D+"), _ongoing(15, 13, "D0"), _ongoing(15, 16, "D0"),           # O 1.16 (9학점)
]
ENROLLMENTS = [(i, *row) for i, row in enumerate(_ENROLLMENTS, start=1)]

# ---------------------------------------------------------------- 출결 (152)
ATTENDANCE_COLUMNS = ("attendance_id", "enrollment_id", "session_date", "session_no", "status", "recorded_at")
_FIRST_MONDAY = date(2026, 9, 7)
_COURSE_TERM = {c[0]: c[1] for c in COURSES}
# F(6)의 인공지능개론-01(course 7): 5·6·8주차 추가 기록, 7주차 미기록, 6주차 2회차.
_F_AI_EXTRA = [(5, 1, "ABSENT"), (6, 1, "LATE"), (6, 2, "ABSENT"), (8, 1, "EXCUSED")]


def _session_date(course_id: int, week: int) -> str:
    return (_FIRST_MONDAY + timedelta(weeks=week - 1, days=_WEEKDAY[course_id])).isoformat()


def attendance_rows() -> list[tuple]:
    rows: list[tuple] = []
    for enrollment_id, student_id, course_id, *_ in ENROLLMENTS:
        if _COURSE_TERM[course_id] != "2026-2":
            continue
        f_ai = (student_id, course_id) == (6, 7)
        for week in range(1, 5):
            # Fixed sprinkling of LATE outside F's AI course (counts there must stay exact).
            status = "LATE" if not f_ai and enrollment_id % 6 == 0 and week == 2 else "PRESENT"
            rows.append((enrollment_id, _session_date(course_id, week), 1, status))
        if f_ai:
            rows += [(enrollment_id, _session_date(course_id, w), n, s) for w, n, s in _F_AI_EXTRA]
    return [(i, eid, d, n, s, f"{d} 12:00:00") for i, (eid, d, n, s) in enumerate(rows, start=1)]


# ---------------------------------------------------------------- 장학금 (16, 규칙 JSON 순서)
SCHOLARSHIP_COLUMNS = ("scholarship_id", "name", "target_term_id", "basis_term_id", "application_method",
                       "application_start", "application_end", "rule_id")
_SCH = [
    ("SCH-MERIT", "성적우수장학금", "AUTO_SELECTION", None, None),
    ("SCH-CORP", "법인장학금", "AUTO_SELECTION", None, None),
    ("SCH-WORK", "교내근로장학금", "NOTICE", None, None),
    ("SCH-MYEONHAK-A", "면학A장학금", "PORTAL", "2027-01-26", "2027-02-02"),
    ("SCH-MYEONHAK-B", "면학B장학금", "PORTAL", "2027-03-16", "2027-03-27"),
    ("SCH-BOHUN", "보훈장학금", "EMAIL", None, None),
    ("SCH-SAETEO", "새터민장학금", "EMAIL", None, None),
    ("SCH-IMPROVE", "성적향상장학금(서경CREOS)", "NOTICE", None, None),
    ("SCH-HOPEPLUS", "희망플러스장학금(서경CREOS)", "PORTAL", "2027-01-26", "2027-02-02"),
    ("SCH-STAFFCHILD", "교직원자녀장학금", "NOTICE", None, None),
    ("SCH-FAMILY", "가족사랑(형제)장학금", "NOTICE", None, None),
    ("SCH-FOREIGN", "외국인학생장학금", "NOTICE", None, None),
    ("SCH-GLOBAL", "글로벌인재장학금(서경Elite)", "NOTICE", None, None),
    ("SCH-DEPT", "학과추천장학금", "NOTICE", None, None),
    ("SCH-SPECIAL", "특별장학금", "NOTICE", None, None),
    ("SCH-LEESB", "이상복장학금", "NOTICE", None, None),
]
SCHOLARSHIPS = [(i, name, "2027-1", "2026-2", method, start, end, rule_id)
                for i, (rule_id, name, method, start, end) in enumerate(_SCH, start=1)]

# ---------------------------------------------------------------- 학사 신청 (7)
ACADEMIC_APPLICATION_COLUMNS = ("application_id", "student_id", "target_term_id", "application_type",
                                "leave_kind", "requested_semesters", "reason", "status",
                                "applied_at", "decided_at", "applied_to_status_at")
ACADEMIC_APPLICATIONS = [
    (1, 3, "2026-2", "LEAVE", "GENERAL", 1, "개인 사정", "APPROVED",
     "2026-07-22 01:00:00", "2026-07-28 02:00:00", "2026-09-01 00:00:00"),
    (2, 11, "2025-1", "LEAVE", "GENERAL", 1, "가사", "APPROVED",
     "2025-01-21 01:00:00", "2025-01-27 02:00:00", "2025-03-02 00:00:00"),
    (3, 11, "2025-2", "LEAVE", "RE_LEAVE", 1, "가사", "APPROVED",
     "2025-07-22 01:00:00", "2025-07-28 02:00:00", "2025-09-01 00:00:00"),
    (4, 11, "2026-1", "LEAVE", "RE_LEAVE", 1, "가사", "APPROVED",
     "2026-01-21 01:00:00", "2026-01-27 02:00:00", "2026-03-03 00:00:00"),
    (5, 11, "2026-2", "LEAVE", "RE_LEAVE", 1, "가사", "APPROVED",
     "2026-07-22 01:00:00", "2026-07-28 02:00:00", "2026-09-01 00:00:00"),
    (6, 4, "2026-2", "LEAVE", "GENERAL", 1, "개인 사정", "PENDING",
     "2026-11-10 03:00:00", None, None),
    (7, 9, "2026-2", "LEAVE", "GENERAL", 1, "개인 사정", "REJECTED",
     "2026-07-23 01:00:00", "2026-07-29 02:00:00", None),
]

# ---------------------------------------------------------------- 열람실·좌석·발급
STUDY_ROOM_COLUMNS = ("room_id", "name", "location", "enabled")
STUDY_ROOMS = [
    (1, "8층 제1열람실", "학술정보관 8층", 1),
    (2, "4층 제2열람실", "학술정보관 4층", 1),
]

STUDY_SEAT_COLUMNS = ("seat_id", "room_id", "seat_no", "is_window", "has_outlet", "enabled")


def _seats() -> list[tuple]:
    rows = []
    for n in range(186, 198):  # 8층: 186~197, 창가 190~197, 콘센트 짝수 + 193, 188 이용 불가
        rows.append((1, str(n), int(n >= 190), int(n % 2 == 0 or n == 193), int(n != 188)))
    for n in range(1, 13):  # 4층: A01~A12, 창가 A01~A04, 콘센트 짝수, A12 이용 불가
        rows.append((2, f"A{n:02d}", int(n <= 4), int(n % 2 == 0), int(n != 12)))
    return [(i, *row) for i, row in enumerate(rows, start=1)]


STUDY_SEATS = _seats()
_SEAT_ID = {(room, no): sid for sid, room, no, *_ in STUDY_SEATS}

SEAT_ASSIGNMENT_COLUMNS = ("assignment_id", "student_id", "seat_id", "assigned_at", "released_at")
SEAT_ASSIGNMENTS = [(1, 5, _SEAT_ID[(2, "A03")], "2026-11-16 00:30:00", None)]

# ---------------------------------------------------------------- 열람실 운영일 예외 (9)
LIBRARY_OPERATION_DAY_COLUMNS = ("op_date", "mode", "note")
LIBRARY_OPERATION_DAYS = [
    *[(f"2026-12-{d}", "OPEN_24H", "2학기 기말고사 24시간 개방") for d in range(14, 19)],
    ("2026-12-25", "CLOSED", "성탄절"),
    ("2027-01-01", "CLOSED", "신정"),
    ("2027-02-08", "CLOSED", "설 연휴"),
    ("2027-02-09", "CLOSED", "설날 대체공휴일"),
]

# ---------------------------------------------------------------- 삽입 순서 (외래키 의존)
def tables() -> list[tuple[str, tuple[str, ...], list[tuple]]]:
    """(table, columns, rows) in foreign-key order; read at call time so tests can patch lists."""
    return [
        ("academic_terms", TERM_COLUMNS, TERMS),
        ("students", STUDENT_COLUMNS, STUDENTS),
        ("courses", COURSE_COLUMNS, COURSES),
        ("enrollments", ENROLLMENT_COLUMNS, ENROLLMENTS),
        ("attendance_records", ATTENDANCE_COLUMNS, attendance_rows()),
        ("scholarships", SCHOLARSHIP_COLUMNS, SCHOLARSHIPS),
        ("academic_applications", ACADEMIC_APPLICATION_COLUMNS, ACADEMIC_APPLICATIONS),
        ("study_rooms", STUDY_ROOM_COLUMNS, STUDY_ROOMS),
        ("study_seats", STUDY_SEAT_COLUMNS, STUDY_SEATS),
        ("seat_assignments", SEAT_ASSIGNMENT_COLUMNS, SEAT_ASSIGNMENTS),
        ("library_operation_days", LIBRARY_OPERATION_DAY_COLUMNS, LIBRARY_OPERATION_DAYS),
    ]
