"""B-05: terms and students services on the seeded demo database."""
import inspect
from datetime import date, datetime

import pytest
from sqlalchemy import text

from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.services import students, terms
from backend.services.contracts import SERVICE_PROTOCOLS, ErrorCode, ServiceContext, ServiceError
from backend.services.demo_settings import KST

DEMO_DATE = date(2026, 11, 16)
A, C, H, J, N = 1, 3, 8, 10, 14  # seed students (backend/db/seed_data.py)


def context(student_id=A, demo_date=DEMO_DATE):
    return ServiceContext(student_id, demo_date, datetime(2026, 11, 16, 12, tzinfo=KST))


@pytest.fixture
def conn(db_path):
    build_database(db_path)
    engine = make_engine(db_path)
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()


@pytest.mark.parametrize("module,name,function", [
    ("students", "get_profile", students.get_profile),
    ("terms", "list_terms", terms.list_terms),
])
def test_signatures_match_contracts(module, name, function):
    contract = inspect.signature(getattr(SERVICE_PROTOCOLS[module], name))
    expected = [p for p in contract.parameters.values() if p.name != "self"]
    actual = inspect.signature(function)
    assert list(actual.parameters.values()) == expected
    assert actual.return_annotation == contract.return_annotation


@pytest.mark.parametrize("demo_date,current,upcoming", [
    (date(2026, 8, 31), "2026-1", "2026-2"),   # last day of a term
    (date(2026, 9, 1), "2026-2", "2027-1"),    # first day of a term
    (DEMO_DATE, "2026-2", "2027-1"),
    (date(2027, 2, 28), "2026-2", "2027-1"),
    (date(2027, 3, 1), None, "2027-1"),        # gap between terms
    (date(2027, 3, 2), "2027-1", None),        # last seeded term
    (date(2027, 9, 1), None, None),            # after every term
    (date(2022, 8, 31), None, "2022-2"),       # before every term
])
def test_current_and_next_term(conn, demo_date, current, upcoming):
    assert terms.current_term_id(conn, demo_date) == current
    assert terms.next_term_id(conn, demo_date) == upcoming
    response = terms.list_terms(conn, context(demo_date=demo_date))
    assert (response["current_term_id"], response["next_term_id"]) == (current, upcoming)


def test_list_terms_returns_every_term_in_order(conn):
    response = terms.list_terms(conn, context())
    assert set(response) == {"terms", "current_term_id", "next_term_id"}
    assert [t["term_id"] for t in response["terms"]] == [
        "2022-2", "2023-1", "2023-2", "2024-1", "2024-2", "2025-1", "2025-2", "2026-1", "2026-2", "2027-1"]
    assert response["terms"][-2:] == [{"term_id": "2026-2", "label": "2026학년도 2학기"},
                                      {"term_id": "2027-1", "label": "2027학년도 1학기"}]


def test_get_profile(conn):
    assert students.get_profile(conn, context(C, date(2027, 1, 20))) == {
        "student_id": 3, "student_no": "20240203", "name": "가상학생C", "department": "인공지능학과",
        "admission_term_id": "2024-2", "academic_status": "ON_LEAVE", "leave_semesters_used": 1,
        "demo_date": "2027-01-20",
    }


def test_unknown_student_is_not_found(conn):
    for call in (lambda: students.get_profile(conn, context(999)),
                 lambda: students.target_semester_no(conn, context(999), "2027-1")):
        with pytest.raises(ServiceError) as caught:
            call()
        assert caught.value.error["code"] == ErrorCode.NOT_FOUND


@pytest.mark.parametrize("student_id,demo_date,target_term_id,expected", [
    (A, DEMO_DATE, "2026-2", 6),            # enrolled, current term
    (A, DEMO_DATE, "2027-1", 7),            # enrolled, next term
    (A, date(2027, 3, 1), "2027-1", 7),     # gap between terms: still the next term
    (N, DEMO_DATE, "2027-1", 9),            # DB_SPEC 7장 scenario 2-4
    (C, DEMO_DATE, "2027-1", 5),            # on leave, returning next term
    (C, DEMO_DATE, "2026-2", 5),            # on leave: the current term is not registered
    (H, DEMO_DATE, "2026-2", 1),            # new student
    (J, DEMO_DATE, "2027-1", 6),            # transfer student: recognized semesters are in the seed
])
def test_target_semester_no(conn, student_id, demo_date, target_term_id, expected):
    assert students.target_semester_no(conn, context(student_id, demo_date), target_term_id) == expected


def test_target_semester_no_after_term_transition(conn):
    # S-04 adds 1 to registered_semesters when an enrolled student starts a term. The number for
    # 2027-1 must stay the same before and after that. The change is rolled back on close.
    conn.execute(text("UPDATE students SET registered_semesters = registered_semesters + 1"
                      " WHERE student_id = :student_id"), {"student_id": A})
    assert students.target_semester_no(conn, context(A, date(2027, 3, 2)), "2027-1") == 7
