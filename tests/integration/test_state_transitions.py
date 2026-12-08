"""T-01 보강: 신청 상태 전이(취소 가능 여부)와 장학금 신청 거절 분기 중 기존 테스트가 닿지 않던 경우.

Seed (backend/db/seed_data.py): D(4)의 휴학 신청 6이 PENDING. L(12)만 소득분위가 있어 면학A(4) 대상,
B(2)는 2026-2 평점 1.40(학사경고). 마지막 학기는 2027-1(03-02 시작)이라 그 뒤에는 "다음 학기"가 없다.
"""
import copy
from datetime import date, datetime

import pytest
from sqlalchemy import text

from backend import rules
from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.rules.scholarship import FIRST_TERM_MESSAGE, apply_failure
from backend.services import applications, scholarships
from backend.services.contracts import ErrorCode, ServiceContext, ServiceError
from backend.services.demo_settings import KST

B, D, L = 2, 4, 12
MYEONHAK_A = 4
DEMO, WINDOW = date(2026, 11, 16), date(2027, 1, 27)
STATUSES = ["PENDING", "APPROVED", "REJECTED", "CANCELLED"]
TABLES = {"ACADEMIC": "academic_applications", "SCHOLARSHIP": "scholarship_applications"}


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


def status_of(conn, kind, application_id):
    return conn.execute(text(f"SELECT status FROM {TABLES[kind]} WHERE application_id = :id"),
                        {"id": application_id}).scalar_one()


def set_status(conn, kind, application_id, status):
    conn.execute(text(f"UPDATE {TABLES[kind]} SET status = :status WHERE application_id = :id"),
                 {"status": status, "id": application_id})


def own_application(conn, kind):
    """(student, day, application_id) of a PENDING application in each table."""
    if kind == "ACADEMIC":
        return D, DEMO, 6
    applications.apply_term_transitions(conn, WINDOW)
    return L, WINDOW, scholarships.apply(conn, context(L, WINDOW), MYEONHAK_A)["id"]


# ------------------------------------------------------------------ cancel: status matrix (DB_SPEC 5.2·5.3)

@pytest.mark.parametrize("kind", ["ACADEMIC", "SCHOLARSHIP"])
@pytest.mark.parametrize("status", STATUSES)
def test_only_pending_applications_are_cancellable(conn, kind, status):
    student_id, day, application_id = own_application(conn, kind)
    set_status(conn, kind, application_id, status)
    ctx = context(student_id, day)
    failure = rules.check_cancel(conn, ctx, kind, application_id)
    if status == "PENDING":
        assert failure is None
        assert applications.cancel(conn, ctx, kind, application_id)["status"] == "CANCELLED"
        assert status_of(conn, kind, application_id) == "CANCELLED"
    else:
        assert failure["code"] == ErrorCode.NOT_CANCELLABLE and failure["details"] == {"status": status}
        error = error_of(lambda: applications.cancel(conn, ctx, kind, application_id))
        assert error["code"] == ErrorCode.NOT_CANCELLABLE
        assert status_of(conn, kind, application_id) == status  # refused cancel changes nothing


@pytest.mark.parametrize("kind", ["ACADEMIC", "SCHOLARSHIP"])
def test_another_students_application_looks_missing(conn, kind):
    student_id, day, application_id = own_application(conn, kind)
    other = context(B, day)
    assert rules.check_cancel(conn, other, kind, application_id)["code"] == ErrorCode.NOT_FOUND
    assert error_of(lambda: applications.cancel(conn, other, kind, application_id))["code"] == ErrorCode.NOT_FOUND
    assert status_of(conn, kind, application_id) == "PENDING"


@pytest.mark.parametrize("kind", ["ACADEMIC", "SCHOLARSHIP"])
def test_application_ids_are_not_shared_between_kinds(conn, kind):
    """The same id in the other table is never cancelled by mistake."""
    student_id, day, application_id = own_application(conn, kind)
    other_kind = "SCHOLARSHIP" if kind == "ACADEMIC" else "ACADEMIC"
    exists = conn.execute(text(f"SELECT COUNT(*) FROM {TABLES[other_kind]} WHERE application_id = :id"
                               " AND student_id = :student"),
                          {"id": application_id, "student": student_id}).scalar_one()
    assert exists == 0
    failure = rules.check_cancel(conn, context(student_id, day), other_kind, application_id)
    assert failure["code"] == ErrorCode.NOT_FOUND
    assert status_of(conn, kind, application_id) == "PENDING"


def test_unknown_cancel_kind_is_invalid_parameter(conn):
    failure = rules.check_cancel(conn, context(D), "SEAT", 6)
    assert failure["code"] == ErrorCode.INVALID_PARAMETER and failure["details"] == {"kind": "SEAT"}
    assert status_of(conn, "ACADEMIC", 6) == "PENDING"


# ------------------------------------------------------------------ scholarship apply: refusal branches

def test_finalized_grade_failure_is_reported_with_its_rule(conn):
    """Every non-grade check passes and grades are final, so the first failed grade check is the reason."""
    applications.apply_term_transitions(conn, WINDOW)
    conn.execute(text("UPDATE students SET income_bracket = 'BASIC_LIVELIHOOD' WHERE student_id = :id"), {"id": B})
    eligibility = rules.check_scholarship(conn, context(B, WINDOW), MYEONHAK_A)
    failed = [check["rule"] for check in eligibility["checks"] if check["passed"] is False]
    assert eligibility["status"] == "NOT_ELIGIBLE" and "SCH-MYEONHAK-A.income_bracket" not in failed
    error = error_of(lambda: scholarships.apply(conn, context(B, WINDOW), MYEONHAK_A))
    assert error["code"] == ErrorCode.NOT_ELIGIBLE and error["details"]["rule"] == failed[0]
    assert set(error["details"]) == {"rule", "source", "required", "actual"}
    assert conn.execute(text("SELECT COUNT(*) FROM scholarship_applications WHERE student_id = :id"),
                        {"id": B}).scalar_one() == 0


def test_first_term_student_gets_the_first_term_message(conn):
    """No basis term (entry term) and only grade checks failing → FIRST_TERM_MESSAGE, not a grade rule."""
    applications.apply_term_transitions(conn, WINDOW)
    eligibility = copy.deepcopy(rules.check_scholarship(conn, context(L, WINDOW), MYEONHAK_A))
    eligibility["status"] = "NOT_ELIGIBLE"
    eligibility["basis"] = {**eligibility["basis"], "term_id": None, "grade_release_date": None}
    next(check for check in eligibility["checks"] if check["rule"] == "SCH-MYEONHAK-A.gpa")["passed"] = False
    assert apply_failure(eligibility) == {"code": ErrorCode.NOT_ELIGIBLE, "message": FIRST_TERM_MESSAGE,
                                          "details": {"status": "NOT_ELIGIBLE"}}


def test_bulk_judgement_without_a_next_term_is_not_found(conn):
    error = error_of(lambda: rules.check_all_scholarships(conn, context(L, date(2027, 4, 1))))
    assert error["code"] == ErrorCode.NOT_FOUND


def test_unknown_student_judgement_is_not_found(conn):
    error = error_of(lambda: rules.check_scholarship(conn, context(999), MYEONHAK_A))
    assert error["code"] == ErrorCode.NOT_FOUND
