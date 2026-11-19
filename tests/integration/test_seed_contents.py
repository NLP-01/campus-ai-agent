"""US2: seeded demo data matches DB_SPEC section 7 and data-model section 2 (B-02)."""
import json
import math
import re
import sqlite3
from pathlib import Path

import pytest

from backend.db.seed import build_database

ROOT = Path(__file__).resolve().parents[2]
DB_SPEC = (ROOT / "docs" / "DB_SPEC.md").read_text(encoding="utf-8")
POINTS = {"A+": 4.5, "A0": 4.0, "B+": 3.5, "B0": 3.0, "C+": 2.5, "C0": 2.0, "D+": 1.5, "D0": 1.0, "F": 0.0}
TS = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("seed") / "campus.db"
    build_database(path)
    conn = sqlite3.connect(path)
    yield conn
    conn.close()


def count(db, table, where="1=1", args=()):
    return db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", args).fetchone()[0]


def test_row_counts(db):
    exact = {"academic_terms": 10, "students": 15, "courses": 18, "enrollments": 46,
             "scholarships": 16, "scholarship_applications": 0, "academic_applications": 7,
             "study_rooms": 2, "study_seats": 24, "seat_assignments": 1,
             "library_operation_days": 9, "action_drafts": 0}
    assert {t: count(db, t) for t in exact} == exact
    assert 100 <= count(db, "attendance_records") <= 200


def test_terms_match_db_spec_table(db):
    section = DB_SPEC.split("**학기 시드 값**", 1)[1].split("**장학금 시드**", 1)[0]
    rows = re.findall(r"^\| (20\d\d-[12]) \|(.+)$", section, re.M)
    expected = {}
    for term_id, rest in rows:
        cells = [c.strip().replace("*", "") for c in rest.strip().strip("|").split("|")]
        start, end, window, quarter, grade = cells
        a1, a2 = [x.strip() for x in window.split("~")]
        expected[term_id] = (start, end, a1, a2, quarter, grade)
    actual = {r[0]: r[1:] for r in db.execute(
        "SELECT term_id, start_date, end_date, leave_return_apply_start, leave_return_apply_end, "
        "quarter_line_date, grade_release_date FROM academic_terms")}
    assert len(expected) == 10 and actual == expected
    assert count(db, "courses", "term_id < '2026-1'") == 0


def test_scholarships_match_db_spec_and_rules(db):
    section = DB_SPEC.split("**장학금 시드**", 1)[1].split("시드 스크립트는", 1)[0]
    expected = {}
    for line in re.findall(r"^\| (\d+) \|(.+)$", section, re.M):
        sid, rest = line
        rule_id, name, method, window = [c.strip() for c in rest.strip().strip("|").split("|")]
        dates = re.findall(r"\d{4}-\d{2}-\d{2}", window)
        expected[int(sid)] = (rule_id, name, method.split()[0], *(dates or [None, None]))
    actual = {r[0]: r[1:] for r in db.execute(
        "SELECT scholarship_id, rule_id, name, application_method, application_start, application_end "
        "FROM scholarships")}
    assert actual == expected
    assert count(db, "scholarships", "target_term_id='2027-1' AND basis_term_id='2026-2'") == 16
    rules = json.loads((ROOT / "policies/rules/scholarship.json").read_text(encoding="utf-8"))
    assert {r["rule_id"] for r in rules["scholarships"]} == {r[0] for r in actual.values()}


STUDENTS = {  # id: (admission=entry term, type, status, registered, used, consecutive, income)
    1: ("2024-1", "NEW", "ENROLLED", 6, 0, 0, "Q8"),
    2: ("2025-1", "NEW", "ENROLLED", 4, 0, 0, "Q5"),
    3: ("2024-2", "NEW", "ON_LEAVE", 4, 1, 1, "Q6"),
    4: ("2025-1", "NEW", "ENROLLED", 4, 0, 0, "Q7"),
    5: ("2024-1", "NEW", "ENROLLED", 6, 0, 0, "Q9"),
    6: ("2025-1", "NEW", "ENROLLED", 4, 0, 0, "Q4"),
    7: ("2024-1", "NEW", "ENROLLED", 6, 0, 0, "Q3"),
    8: ("2026-2", "NEW", "ENROLLED", 1, 0, 0, None),
    9: ("2025-2", "NEW", "ENROLLED", 3, 0, 0, "Q10"),
    10: ("2026-2", "TRANSFER", "ENROLLED", 5, 0, 0, None),
    11: ("2023-1", "NEW", "ON_LEAVE", 4, 4, 4, "Q6"),
    12: ("2024-1", "NEW", "ENROLLED", 6, 0, 0, "BASIC_LIVELIHOOD"),
    13: ("2024-1", "NEW", "ENROLLED", 6, 0, 0, "Q5"),
    14: ("2023-1", "NEW", "ENROLLED", 8, 0, 0, "Q2"),
    15: ("2022-2", "NEW", "ENROLLED", 9, 0, 0, "Q4"),
}


def test_student_matrix(db):
    rows = db.execute(
        "SELECT student_id, admission_term_id, entry_term_id, admission_type, academic_status, "
        "registered_semesters, leave_semesters_used, consecutive_leave_semesters, income_bracket "
        "FROM students").fetchall()
    actual = {r[0]: (r[1], *r[3:]) for r in rows}
    assert actual == STUDENTS
    assert all(r[1] == r[2] for r in rows)


def pending_gpa(db, student_id):
    rows = db.execute(
        "SELECT c.credits, e.pending_grade_code FROM enrollments e JOIN courses c USING (course_id) "
        "WHERE e.student_id=? AND c.term_id='2026-2'", (student_id,)).fetchall()
    credits = sum(c for c, _ in rows)
    gpa = sum(c * POINTS[g] for c, g in rows) / credits
    return credits, math.floor(gpa * 100 + 1e-9) / 100


@pytest.mark.parametrize("sid,credits,gpa", [(1, 18, 4.25), (2, 15, 1.40), (12, 12, 2.12), (15, 9, 1.16)])
def test_pending_gpa(db, sid, credits, gpa):
    assert pending_gpa(db, sid) == (credits, gpa)


def test_grade_states_and_retake(db):
    assert count(db, "enrollments e JOIN courses c USING (course_id)",
                 "c.term_id='2026-1' AND e.grade_status<>'FINALIZED'") == 0
    assert count(db, "enrollments e JOIN courses c USING (course_id)",
                 "c.term_id='2026-2' AND (e.grade_status<>'ONGOING' OR e.pending_grade_code IS NULL)") == 0
    m = db.execute(
        "SELECT c.term_id, e.grade_code, e.gpa_excluded_reason, e.is_retake, e.pending_grade_code "
        "FROM enrollments e JOIN courses c USING (course_id) "
        "WHERE e.student_id=13 AND c.course_name='데이터베이스' ORDER BY c.term_id").fetchall()
    assert m == [("2026-1", "F", "RETAKEN", 0, None), ("2026-2", None, None, 1, "B+")]


def test_attendance_for_f_ai_course(db):
    names = {r[0] for r in db.execute("SELECT course_name || '-' || section FROM courses WHERE term_id='2026-2'")}
    assert {"인공지능개론-01", "인공지능개론-02", "인공지능프로그래밍-01"} <= names
    eid = db.execute(
        "SELECT e.enrollment_id FROM enrollments e JOIN courses c USING (course_id) "
        "WHERE e.student_id=6 AND c.course_name='인공지능개론' AND c.section='01'").fetchone()[0]
    statuses = dict(db.execute(
        "SELECT status, COUNT(*) FROM attendance_records WHERE enrollment_id=? GROUP BY status", (eid,)))
    assert (statuses.get("ABSENT"), statuses.get("LATE"), statuses.get("EXCUSED")) == (2, 1, 1)
    assert count(db, "attendance_records", "enrollment_id=? AND session_no=2", (eid,)) == 1
    dates = [r[0] for r in db.execute(
        "SELECT DISTINCT session_date FROM attendance_records WHERE enrollment_id=? ORDER BY 1", (eid,))]
    assert len(dates) == 7  # weeks 1-6 and 8; week 7 has no record (unrecorded date)


def test_seats(db):
    seat = lambda room, no: db.execute(
        "SELECT s.is_window, s.has_outlet, s.enabled FROM study_seats s JOIN study_rooms r USING (room_id) "
        "WHERE r.name=? AND s.seat_no=?", (room, no)).fetchone()
    assert seat("8층 제1열람실", "193") == (1, 1, 1)
    assert seat("8층 제1열람실", "188")[2] == 0
    assert seat("4층 제2열람실", "A12")[2] == 0
    active = db.execute("SELECT a.student_id, s.seat_no FROM seat_assignments a JOIN study_seats s USING (seat_id) "
                        "WHERE a.released_at IS NULL").fetchall()
    assert active == [(5, "A03")]


def test_operation_days(db):
    rows = dict(db.execute("SELECT op_date, mode FROM library_operation_days"))
    assert rows == {**{f"2026-12-{d}": "OPEN_24H" for d in range(14, 19)},
                    "2026-12-25": "CLOSED", "2027-01-01": "CLOSED",
                    "2027-02-08": "CLOSED", "2027-02-09": "CLOSED"}


def test_academic_applications(db):
    rows = db.execute(
        "SELECT student_id, target_term_id, application_type, leave_kind, status, requested_semesters, "
        "applied_to_status_at FROM academic_applications ORDER BY application_id").fetchall()
    assert rows == [
        (3, "2026-2", "LEAVE", "GENERAL", "APPROVED", 1, "2026-09-01 00:00:00"),
        (11, "2025-1", "LEAVE", "GENERAL", "APPROVED", 1, "2025-03-02 00:00:00"),
        (11, "2025-2", "LEAVE", "RE_LEAVE", "APPROVED", 1, "2025-09-01 00:00:00"),
        (11, "2026-1", "LEAVE", "RE_LEAVE", "APPROVED", 1, "2026-03-03 00:00:00"),
        (11, "2026-2", "LEAVE", "RE_LEAVE", "APPROVED", 1, "2026-09-01 00:00:00"),
        (4, "2026-2", "LEAVE", "GENERAL", "PENDING", 1, None),
        (9, "2026-2", "LEAVE", "GENERAL", "REJECTED", 1, None),
    ]


def test_record_timestamps_are_fixed_format(db):
    columns = {"academic_applications": ["applied_at", "decided_at", "applied_to_status_at"],
               "seat_assignments": ["assigned_at"], "attendance_records": ["recorded_at"]}
    for table, cols in columns.items():
        for col in cols:
            values = [r[0] for r in db.execute(f"SELECT {col} FROM {table} WHERE {col} IS NOT NULL")]
            assert values and all(TS.match(v) for v in values), (table, col)
