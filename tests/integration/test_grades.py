"""S-01: grade lookup and GPA calculation on the seeded DB (API_SPEC 4.3, DB_SPEC 3.1·5.1, grade.json).

Seed (backend/db/seed_data.py): 2026-1 is finalized (release 2026-07-03), 2026-2 is ONGOING with
`pending_grade_code` until `apply_term_transitions` on/after 2027-01-04. A(1) 2026-2 pending 4.25 (18 credits);
B(2) pending 1.40 (15 credits, 4 semesters); C(3) on leave for 2026-2 with five 2026-1 grades (3.60);
K(11) no records; L(12) pending 2.125 → 2.12; M(13) 2026-1 데이터베이스 F RETAKEN + 글쓰기와표현 B0, 2026-2
retake 데이터베이스 B+ and 컴퓨터네트워크 B0; O(15) 9 semesters, pending 1.16 on 9 credits.
"""
import inspect
from datetime import date, datetime
from fractions import Fraction
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.rules import grade
from backend.rules.scholarship import term_grades
from backend.services import applications, grades
from backend.services.contracts import SERVICE_PROTOCOLS, ErrorCode, ServiceContext, ServiceError
from backend.services.demo_settings import KST

A, B, C, K, L, M, O = 1, 2, 3, 11, 12, 13, 15
DEMO, RELEASED = date(2026, 11, 16), date(2027, 1, 5)
COURSE_KEYS = {"course_id", "course_name", "credits", "grade_status", "grade_code", "is_retake",
               "gpa_excluded_reason"}
TERM_KEYS = {"term_id", "courses", "gpa", "attempted_credits", "earned_credits", "has_ongoing",
             "academic_warning", "grade_release_date"}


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


def release(conn):
    applications.apply_term_transitions(conn, RELEASED)


def term(conn, student_id, term_id, day=DEMO):
    terms = grades.get_grades(conn, context(student_id, day), term_id)["terms"]
    assert [t["term_id"] for t in terms] == [term_id]
    return terms[0]


def record(credits, code, status="FINALIZED", excluded=None):
    return SimpleNamespace(credits=credits, grade_code=code, grade_status=status, gpa_excluded_reason=excluded)


# ---------------------------------------------------------------- rules/grade.py


def test_rule_values_come_from_grade_json():
    rules = grade.grade_rules()
    assert rules["grade_points"]["A+"] == 4.5 and rules["grade_points"]["F"] == 0.0
    assert grade.rule("ACADEMIC-WARNING")["check"] == grade.WARNING_CHECK
    assert grade.rule("ACADEMIC-WARNING")["value"] == 1.6


def test_truncate_does_not_round():
    assert grade.truncate(Fraction(4236, 1000)) == 4.23  # grade.json GPA-TRUNCATE example
    assert grade.truncate(Fraction(2999, 1000)) == 2.99
    assert grade.truncate(Fraction(17, 8)) == 2.12  # 2.125


def test_f_counts_in_attempted_not_earned():
    summary = grade.summarize([record(3, "A+"), record(3, "F")])
    assert (summary.gpa, summary.attempted_credits, summary.earned_credits) == (2.25, 6, 3)


def test_excluded_and_ongoing_records_are_skipped():
    summary = grade.summarize([record(3, "B0"), record(3, "F", excluded="RETAKEN"),
                               record(3, "D0", excluded="FORFEITED"), record(3, None, status="ONGOING")])
    assert (summary.gpa, summary.attempted_credits, summary.earned_credits) == (3.0, 3, 3)


def test_no_counted_credits_has_no_gpa():
    summary = grade.summarize([record(3, None, status="ONGOING")])
    assert (summary.gpa, summary.attempted_credits, summary.earned_credits) == (None, 0, 0)


@pytest.mark.parametrize(("gpa", "credits", "semesters", "warned"), [
    (1.59, 15, 4, True),
    (1.6, 15, 4, False),
    (1.16, 9, 9, False),   # 9th semester, under 10 credits
    (1.16, 10, 9, True),   # 10 credits: no exception
    (1.16, 9, 8, True),    # 8th semester: no exception
    (None, 0, 4, False),
])
def test_academic_warning(gpa, credits, semesters, warned):
    assert grade.academic_warning(gpa, credits, semesters) is warned


# ---------------------------------------------------------------- get_grades


def test_signature_matches_contract():
    contract = list(inspect.signature(SERVICE_PROTOCOLS["grades"].get_grades).parameters.values())[1:]  # no self
    assert list(inspect.signature(grades.get_grades).parameters.values()) == contract


def test_ongoing_term_before_release(conn):
    result = term(conn, A, "2026-2")
    assert set(result) == TERM_KEYS and len(result["courses"]) == 6
    assert all(set(course) == COURSE_KEYS for course in result["courses"])  # pending_grade_code never exposed
    assert all(course["grade_status"] == "ONGOING" and course["grade_code"] is None for course in result["courses"])
    assert result["gpa"] is None and result["attempted_credits"] == 0 and result["earned_credits"] == 0
    assert result["has_ongoing"] and not result["academic_warning"]
    assert result["grade_release_date"] == "2027-01-04"


def test_finalized_term_after_release(conn):
    release(conn)
    result = term(conn, A, "2026-2", RELEASED)
    assert (result["gpa"], result["attempted_credits"], result["earned_credits"]) == (4.25, 18, 18)
    assert not result["has_ongoing"] and not result["academic_warning"]
    assert sorted(course["grade_code"] for course in result["courses"]) == ["A+"] * 3 + ["A0"] * 3


def test_gpa_is_truncated(conn):
    release(conn)
    assert term(conn, L, "2026-2", RELEASED)["gpa"] == 2.12  # 2.125


def test_academic_warning_after_release_only(conn):
    assert not term(conn, B, "2026-2")["academic_warning"]
    release(conn)
    result = term(conn, B, "2026-2", RELEASED)
    assert result["gpa"] == 1.4 and result["academic_warning"]


def test_ninth_semester_low_credit_exception(conn):
    release(conn)
    result = term(conn, O, "2026-2", RELEASED)
    assert (result["gpa"], result["attempted_credits"]) == (1.16, 9)
    assert not result["academic_warning"]


def test_retaken_record_shows_na_and_is_excluded(conn):
    result = term(conn, M, "2026-1")
    by_name = {course["course_name"]: course for course in result["courses"]}
    assert by_name["데이터베이스"]["grade_code"] == "N/A"
    assert by_name["데이터베이스"]["gpa_excluded_reason"] == "RETAKEN"
    assert (result["gpa"], result["attempted_credits"], result["earned_credits"]) == (3.0, 3, 3)
    retake = next(c for c in term(conn, M, "2026-2")["courses"] if c["course_name"] == "데이터베이스")
    assert retake["is_retake"] and retake["grade_status"] == "ONGOING"


def test_original_grade_stays_in_db(conn):
    stored = conn.execute(text("SELECT grade_code FROM enrollments WHERE student_id = :s AND course_id = 2"),
                          {"s": M}).scalar_one()
    assert stored == "F"


def test_forfeited_record_keeps_its_grade_but_is_excluded(conn):
    conn.execute(text("UPDATE enrollments SET gpa_excluded_reason = 'FORFEITED'"
                      " WHERE student_id = :s AND course_id = 4"), {"s": C})  # 확률과통계 B0
    result = term(conn, C, "2026-1")
    forfeited = next(c for c in result["courses"] if c["course_id"] == 4)
    assert forfeited["grade_code"] == "B0" and forfeited["gpa_excluded_reason"] == "FORFEITED"
    assert (result["gpa"], result["attempted_credits"], result["earned_credits"]) == (3.75, 12, 12)


def test_all_terms_oldest_first_and_courses_by_name(conn):
    result = grades.get_grades(conn, context(M))
    assert [t["term_id"] for t in result["terms"]] == ["2026-1", "2026-2"]
    for t in result["terms"]:
        names = [course["course_name"] for course in t["courses"]]
        assert names == sorted(names)


def test_cumulative_over_finalized_records(conn):
    assert grades.get_grades(conn, context(M))["cumulative"] == {"gpa": 3.0, "earned_credits": 3}
    release(conn)
    # 2026-1 B0 + 2026-2 B+, B0 = (9 + 10.5 + 9) / 9 = 3.166…
    assert grades.get_grades(conn, context(M, RELEASED))["cumulative"] == {"gpa": 3.16, "earned_credits": 9}


def test_cumulative_ignores_term_filter(conn):
    result = grades.get_grades(conn, context(C), "2026-2")
    assert result["terms"] == []  # on leave in 2026-2
    assert result["cumulative"] == {"gpa": 3.6, "earned_credits": 15}


def test_student_without_records(conn):
    assert grades.get_grades(conn, context(K)) == {"terms": [], "cumulative": {"gpa": None, "earned_credits": 0}}


@pytest.mark.parametrize("term_id", ["2026-3", "2030-1", "abc"])
def test_unknown_term_is_invalid_parameter(conn, term_id):
    with pytest.raises(ServiceError) as caught:
        grades.get_grades(conn, context(A), term_id)
    assert caught.value.error["code"] == ErrorCode.INVALID_PARAMETER
    assert caught.value.error["details"] == {"term_id": term_id}


def test_unknown_student_is_not_found(conn):
    with pytest.raises(ServiceError) as caught:
        grades.get_grades(conn, context(999))
    assert caught.value.error["code"] == ErrorCode.NOT_FOUND


def test_scholarship_basis_uses_the_same_gpa(conn):
    release(conn)
    for student in (A, B, L, O):
        basis = term_grades(conn, context(student, RELEASED), "2026-2")
        shown = term(conn, student, "2026-2", RELEASED)
        assert (basis.gpa, basis.earned_credits) == (shown["gpa"], shown["earned_credits"])


def test_read_only(conn):
    before = conn.execute(text("SELECT * FROM enrollments ORDER BY enrollment_id")).all()
    grades.get_grades(conn, context(A))
    assert conn.execute(text("SELECT * FROM enrollments ORDER BY enrollment_id")).all() == before
