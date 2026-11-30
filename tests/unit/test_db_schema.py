"""US1: 13 tables, DDL drift guard, and constraint enforcement (B-01)."""
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from backend.db import schema

ROOT = Path(__file__).resolve().parents[2]

EXPECTED_TABLES = {
    "academic_terms", "students", "courses", "enrollments", "attendance_records",
    "scholarships", "scholarship_applications", "academic_applications",
    "study_rooms", "study_seats", "seat_assignments", "action_drafts",
    "library_operation_days",
}
EXPECTED_INDEXES = {
    "idx_courses_term", "idx_enrollments_student", "idx_attendance_enrollment_date",
    "idx_scholarships_target", "idx_scholarship_app_student", "idx_academic_app_student",
    "idx_seats_room", "idx_seat_assignments_student", "idx_drafts_student_status",
    "ux_academic_active_application", "ux_active_seat", "ux_active_student_seat",
    "ux_one_prepared_draft",
}


def _normalize(text):
    return "\n".join(line.rstrip() for line in text.strip().splitlines() if line.strip())


def _connect(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@pytest.fixture
def conn(db_path):
    schema.create_schema(db_path)
    c = _connect(db_path)
    c.executescript("""
        INSERT INTO academic_terms VALUES ('2026-2','2026','2','2026-09-01','2027-02-28',
            '2026-07-20','2026-07-31','2026-09-29','2027-01-04');
        INSERT INTO students (student_id, student_no, name, department, admission_term_id, entry_term_id)
            VALUES (1,'T001','가상1','컴퓨터공학과','2026-2','2026-2'),
                   (2,'T002','가상2','컴퓨터공학과','2026-2','2026-2');
        INSERT INTO courses (course_id, term_id, course_code, course_name, credits)
            VALUES (1,'2026-2','CS101','가상강의',3);
        INSERT INTO study_rooms (room_id, name) VALUES (1,'가상열람실');
        INSERT INTO study_seats (seat_id, room_id, seat_no) VALUES (1,1,'1'),(2,1,'2');
    """)
    c.commit()
    yield c
    c.close()


def test_exactly_13_tables(db_path):
    schema.create_schema(db_path)
    with closing(sqlite3.connect(db_path)) as c:
        names = {r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    assert names == EXPECTED_TABLES
    assert set(schema.TABLE_NAMES) == EXPECTED_TABLES and len(schema.TABLE_NAMES) == 13


def test_schema_sql_matches_db_spec_ddl():
    doc = (ROOT / "docs" / "DB_SPEC.md").read_text(encoding="utf-8")
    section = doc.split("## 4. 실행 가능한 SQLite DDL", 1)[1]
    block = re.search(r"```sql\n(.*?)```", section, re.S).group(1)
    assert _normalize(schema.SCHEMA_PATH.read_text(encoding="utf-8")) == _normalize(block)


def test_indexes_exist(db_path):
    schema.create_schema(db_path)
    with closing(sqlite3.connect(db_path)) as c:
        names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert EXPECTED_INDEXES <= names


def test_foreign_key_enforced(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO enrollments (student_id, course_id) VALUES (999, 1)")


def test_duplicate_enrollment_and_attendance_rejected(conn):
    conn.execute("INSERT INTO enrollments (enrollment_id, student_id, course_id) VALUES (1, 1, 1)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO enrollments (student_id, course_id) VALUES (1, 1)")
    conn.execute("INSERT INTO attendance_records (enrollment_id, session_date, status) "
                 "VALUES (1, '2026-09-07', 'PRESENT')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO attendance_records (enrollment_id, session_date, status) "
                     "VALUES (1, '2026-09-07', 'LATE')")


def test_leave_must_be_one_semester(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO academic_applications (student_id, target_term_id, application_type, "
                     "leave_kind, requested_semesters) VALUES (1, '2026-2', 'LEAVE', 'GENERAL', 2)")


def test_active_seat_uniqueness(conn):
    conn.execute("INSERT INTO seat_assignments (student_id, seat_id) VALUES (1, 1)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO seat_assignments (student_id, seat_id) VALUES (2, 1)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO seat_assignments (student_id, seat_id) VALUES (1, 2)")


def test_one_prepared_draft_and_one_active_academic_application(conn):
    draft = ("INSERT INTO action_drafts (action_id, student_id, conversation_id, call_id, action_type, "
             "payload_json, expires_at) VALUES (?, 1, 'conv', ?, 'ASSIGN_SEAT', '{}', '2026-11-16 00:05:00')")
    conn.execute(draft, ("a1", "c1"))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(draft, ("a2", "c2"))
    app = ("INSERT INTO academic_applications (student_id, target_term_id, application_type, "
           "leave_kind, requested_semesters) VALUES (1, '2026-2', 'LEAVE', 'GENERAL', 1)")
    conn.execute(app)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(app)


def test_create_schema_refuses_existing_tables(conn, db_path):
    with pytest.raises(FileExistsError):
        schema.create_schema(db_path)
    assert conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 2
