"""S-02: course list and attendance lookup on the seeded DB (API_SPEC 4.4, DB_SPEC 5.5).

Seed (backend/db/seed_data.py): attendance exists only for 2026-2 courses, weeks 1~4 from 2026-09-07.
F(6) 인공지능개론-01 (course 7): weeks 1~4 PRESENT, week 5 ABSENT, week 6 LATE + 2nd session ABSENT,
week 7 unrecorded, week 8 EXCUSED. F also takes 소프트웨어공학(14), 웹프로그래밍(16). M(13) took
데이터베이스 in 2026-1 (course 2) and retakes it in 2026-2 (course 17). C(3) is on leave with 2026-1 courses only.
"""
import inspect
from datetime import date, datetime

import pytest
from sqlalchemy import text

from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.services import attendance, courses
from backend.services.contracts import SERVICE_PROTOCOLS, ErrorCode, ServiceContext, ServiceError
from backend.services.demo_settings import KST

C, F, G, K, M = 3, 6, 7, 11, 13
AI_01, AI_02, DB_2026_1, DB_2026_2 = 7, 8, 2, 17
DEMO = date(2026, 11, 16)


def context(student_id, day=DEMO):
    return ServiceContext(student_id, day, datetime(day.year, day.month, day.day, 12, tzinfo=KST))


@pytest.fixture
def engine(db_path):
    build_database(db_path)
    engine = make_engine(db_path)
    yield engine
    engine.dispose()


@pytest.fixture
def conn(engine):
    with engine.connect() as connection:  # never committed: changes roll back on close
        yield connection


def error_of(call):
    with pytest.raises(ServiceError) as caught:
        call()
    return caught.value.error


@pytest.mark.parametrize(("module", "name"), [(courses, "get_my_courses"), (attendance, "get_attendance")])
def test_signature_matches_contract(module, name):
    protocol = SERVICE_PROTOCOLS[module.__name__.rsplit(".", 1)[1]]
    contract = list(inspect.signature(getattr(protocol, name)).parameters.values())[1:]  # no self
    assert list(inspect.signature(getattr(module, name)).parameters.values()) == contract


# ---------------------------------------------------------------- courses


def test_my_courses_in_a_term(conn):
    result = courses.get_my_courses(conn, context(F), "2026-2")
    assert result == [
        {"course_id": 14, "term_id": "2026-2", "course_code": "CS305", "course_name": "소프트웨어공학", "section": "01"},
        {"course_id": 16, "term_id": "2026-2", "course_code": "CS306", "course_name": "웹프로그래밍", "section": "01"},
        {"course_id": AI_01, "term_id": "2026-2", "course_code": "AI101", "course_name": "인공지능개론", "section": "01"},
    ]


def test_retake_is_told_apart_by_term(conn):
    # M took 데이터베이스 in 2026-1 and retakes the same course code and section in 2026-2.
    database = [c for c in courses.get_my_courses(conn, context(M)) if c["course_name"] == "데이터베이스"]
    assert [(c["course_id"], c["term_id"]) for c in database] == [(DB_2026_1, "2026-1"), (DB_2026_2, "2026-2")]


def test_all_terms_oldest_first(conn):
    ids = [course["course_id"] for course in courses.get_my_courses(conn, context(M))]
    assert ids[:2] == [6, DB_2026_1]  # 2026-1 first
    assert set(ids[2:]) == {DB_2026_2, 12}


def test_only_own_courses(conn):
    ids = {course["course_id"] for course in courses.get_my_courses(conn, context(F))}
    assert AI_02 not in ids  # 인공지능개론-02 is another student's section


def test_term_without_enrollments(conn):
    assert courses.get_my_courses(conn, context(C), "2026-2") == []
    assert courses.get_my_courses(conn, context(K)) == []


@pytest.mark.parametrize("term_id", ["2026-3", "2030-1"])
def test_unknown_term_is_invalid_parameter(conn, term_id):
    error = error_of(lambda: courses.get_my_courses(conn, context(F), term_id))
    assert error["code"] == ErrorCode.INVALID_PARAMETER and error["details"] == {"term_id": term_id}


# ---------------------------------------------------------------- attendance


def test_attendance_summary_and_records(conn):
    result = attendance.get_attendance(conn, context(F), AI_01)
    assert result["course"] == {"course_id": AI_01, "term_id": "2026-2", "course_code": "AI101",
                                "course_name": "인공지능개론", "section": "01"}
    assert result["summary"] == {"PRESENT": 4, "LATE": 1, "ABSENT": 2, "EXCUSED": 1}
    assert [(r["session_date"], r["session_no"], r["status"]) for r in result["records"][4:]] == [
        ("2026-10-05", 1, "ABSENT"), ("2026-10-12", 1, "LATE"), ("2026-10-12", 2, "ABSENT"),
        ("2026-10-26", 1, "EXCUSED"),
    ]
    assert result["note"] == "기록이 없는 수업일은 결석으로 처리하지 않습니다."


def test_unrecorded_date_is_not_an_absence(conn):
    result = attendance.get_attendance(conn, context(F), AI_01)
    assert "2026-10-19" not in {record["session_date"] for record in result["records"]}  # week 7
    assert result["summary"]["ABSENT"] == 2
    assert sum(result["summary"].values()) == len(result["records"]) == 8


def test_summary_always_has_all_statuses(conn):
    result = attendance.get_attendance(conn, context(F), 14)
    assert set(result["summary"]) == {"PRESENT", "LATE", "ABSENT", "EXCUSED"}
    assert sum(result["summary"].values()) == 4


def test_course_without_records(conn):
    result = attendance.get_attendance(conn, context(M), DB_2026_1)  # 2026-1: no attendance seeded
    assert result["records"] == [] and set(result["summary"].values()) == {0}


def test_records_after_demo_date_are_hidden(conn):
    result = attendance.get_attendance(conn, context(F, date(2026, 10, 12)), AI_01)
    assert result["records"][-1]["session_date"] == "2026-10-12"
    assert result["summary"] == {"PRESENT": 4, "LATE": 1, "ABSENT": 2, "EXCUSED": 0}


@pytest.mark.parametrize("course_id", [AI_02, 999])
def test_course_not_taken_is_not_found(conn, course_id):
    error = error_of(lambda: attendance.get_attendance(conn, context(F), course_id))
    assert error["code"] == ErrorCode.NOT_FOUND and error["details"] == {"course_id": course_id}


def test_unknown_student_is_not_found(conn):
    assert error_of(lambda: attendance.get_attendance(conn, context(999), AI_01))["code"] == ErrorCode.NOT_FOUND
    assert error_of(lambda: courses.get_my_courses(conn, context(999)))["code"] == ErrorCode.NOT_FOUND


def test_read_only(conn):
    before = conn.execute(text("SELECT * FROM attendance_records ORDER BY attendance_id")).all()
    attendance.get_attendance(conn, context(F), AI_01)
    courses.get_my_courses(conn, context(F))
    assert conn.execute(text("SELECT * FROM attendance_records ORDER BY attendance_id")).all() == before
