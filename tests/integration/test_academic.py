"""S-04: leave and return judgements, application and cancellation, term transitions on the seeded database.

Seed (backend/db/seed_data.py): A(1) enrolled since 2024-1; C(3) on leave for 2026-2 (applied, consecutive
1); D(4) has a PENDING 2026-2 leave (application 6); I(9) had a REJECTED 2026-2 leave; H(8) freshman and
J(10) transfer student entered in 2026-2; K(11) on leave for 4 consecutive terms (2025-1~2026-2).
Terms: 2026-2 starts 09-01 (apply 07-20~07-31, 1/4 line 09-29, grades 2027-01-04); 2027-1 starts 03-02
(apply 01-18~01-29, 1/4 line 03-29).
"""
import inspect
from datetime import date, datetime

import pytest
from sqlalchemy import text

from backend import rules
from backend.db.seed import build_database
from backend.rules.academic import re_leave_target
from backend.db.session import make_engine
from backend.services import applications, students
from backend.services.contracts import SERVICE_PROTOCOLS, ErrorCode, ServiceContext, ServiceError
from backend.services.demo_settings import KST

A, C, D, H, I, J, K = 1, 3, 4, 8, 9, 10, 11
DEMO, REGULAR = date(2026, 11, 16), date(2027, 1, 20)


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


def judge(conn, student_id, type="LEAVE", term="2026-2", day=DEMO):
    return rules.check_academic(conn, context(student_id, day), type, term)


def failed(result):
    return [check["rule"] for check in result["checks"] if not check["passed"]]


def student(conn, student_id):
    return conn.execute(text("SELECT academic_status, leave_semesters_used, consecutive_leave_semesters"
                             " FROM students WHERE student_id = :id"), {"id": student_id}).one()


def application(conn, application_id):
    return conn.execute(text("SELECT * FROM academic_applications WHERE application_id = :id"),
                        {"id": application_id}).one()


def approve(conn, application_id):
    conn.execute(text("UPDATE academic_applications SET status = 'APPROVED', decided_at = CURRENT_TIMESTAMP"
                      " WHERE application_id = :id"), {"id": application_id})


@pytest.mark.parametrize("module,name,function", [
    ("rules", "check_academic", rules.check_academic), ("rules", "check_cancel", rules.check_cancel),
    ("applications", "apply_academic", applications.apply_academic),
    ("applications", "cancel", applications.cancel),
    ("applications", "apply_term_transitions", applications.apply_term_transitions),
])
def test_signatures_match_contracts(module, name, function):
    contract = inspect.signature(getattr(SERVICE_PROTOCOLS[module], name))
    actual = inspect.signature(function)
    assert list(actual.parameters.values()) == [p for p in contract.parameters.values() if p.name != "self"]
    assert actual.return_annotation == contract.return_annotation


# ------------------------------------------------------------------ leave judgement

def test_enrolled_student_this_term_leave_is_general_and_eligible(conn):
    result = judge(conn, A)
    assert (result["type"], result["leave_kind"], result["target_term_id"], result["eligible"]) == (
        "LEAVE", "GENERAL", "2026-2", True)
    window = next(check for check in result["checks"] if check["rule"] == "LEAVE-APPLICATION-WINDOW")
    assert window == {"rule": "LEAVE-APPLICATION-WINDOW", "required": "2026-07-20 ~ 2026-11-29",
                      "actual": "2026-11-16", "passed": True, "source": ["SKU-LEAVE-006", "SKU-FAQ-007"]}
    assert all(check["source"] for check in result["checks"])


@pytest.mark.parametrize("day,eligible", [
    (date(2026, 7, 19), False), (date(2026, 7, 20), True), (date(2026, 11, 29), True), (date(2026, 11, 30), False)])
def test_general_leave_window_runs_to_ninety_days_after_term_start(conn, day, eligible):
    result = judge(conn, A, day=day)
    assert result["eligible"] is eligible
    assert failed(result) == ([] if eligible else ["LEAVE-APPLICATION-WINDOW"])


def test_next_term_leave_opens_with_the_regular_period(conn):
    assert failed(judge(conn, A, term="2027-1")) == ["LEAVE-APPLICATION-WINDOW"]
    assert judge(conn, A, term="2027-1", day=REGULAR)["eligible"] is True


@pytest.mark.parametrize("student_id", [H, J])
def test_no_leave_in_the_entry_term(conn, student_id):
    result = judge(conn, student_id)
    assert failed(result) == ["LEAVE-NOT-ENTRY-TERM"]
    assert error_of(lambda: applications.apply_academic(conn, context(student_id), "LEAVE", "2026-2"))[
        "code"] == ErrorCode.NOT_ELIGIBLE


def test_student_on_leave_gets_re_leave_with_its_own_window(conn):
    result = judge(conn, C, term="2027-1", day=REGULAR)
    assert (result["leave_kind"], result["eligible"]) == ("RE_LEAVE", True)
    rules_checked = [check["rule"] for check in result["checks"]]
    assert "LEAVE-RE-LEAVE-WINDOW" in rules_checked and "LEAVE-APPLICATION-WINDOW" not in rules_checked
    assert "LEAVE-NOT-ENTRY-TERM" not in rules_checked
    consecutive = next(check for check in result["checks"] if check["rule"] == "LEAVE-CONSECUTIVE-LIMIT")
    assert (consecutive["required"], consecutive["actual"]) == ("<= 4", 2)


@pytest.mark.parametrize("day,eligible", [
    (DEMO, False), (date(2027, 1, 18), True), (date(2027, 1, 29), True), (date(2027, 1, 30), False),
    (date(2027, 2, 5), False)])
def test_re_leave_only_in_the_regular_period(conn, day, eligible):
    assert judge(conn, C, term="2027-1", day=day)["eligible"] is eligible


def test_general_leave_is_still_allowed_the_day_after_the_regular_period(conn):
    assert judge(conn, A, term="2027-1", day=date(2027, 1, 30))["eligible"] is True


def test_re_leave_must_target_the_term_after_the_current_leave(conn):
    result = judge(conn, C, term="2026-2", day=date(2026, 7, 25))
    assert "LEAVE-RE-LEAVE-TARGET" in failed(result)
    error = error_of(lambda: applications.apply_academic(conn, context(C, date(2026, 7, 25)), "LEAVE", "2026-2"))
    assert (error["code"], error["details"]["rule"]) == (ErrorCode.INVALID_PARAMETER, "LEAVE-RE-LEAVE-TARGET")
    assert error["details"]["required"] == "2027-1"


def test_four_consecutive_leaves_block_re_leave(conn):
    result = judge(conn, K, term="2027-1", day=REGULAR)
    assert failed(result) == ["LEAVE-CONSECUTIVE-LIMIT"]
    error = error_of(lambda: applications.apply_academic(conn, context(K, REGULAR), "LEAVE", "2027-1"))
    assert (error["code"], error["details"]["source"]) == (ErrorCode.NOT_ELIGIBLE, ["SKU-LEAVE-009", "SKU-FAQ-002"])


def test_total_leave_limit_is_ten_semesters(conn):
    conn.execute(text("UPDATE students SET leave_semesters_used = 10 WHERE student_id = :id"), {"id": A})
    assert failed(judge(conn, A)) == ["LEAVE-TOTAL-LIMIT"]


def test_active_application_blocks_a_second_one(conn):
    result = judge(conn, D)
    assert failed(result) == ["LEAVE-NO-ACTIVE-APPLICATION"]
    assert next(c for c in result["checks"] if c["rule"] == "LEAVE-NO-ACTIVE-APPLICATION")["actual"] == "PENDING"
    assert error_of(lambda: applications.apply_academic(conn, context(D), "LEAVE", "2026-2"))[
        "code"] == ErrorCode.DUPLICATE_APPLICATION


def test_rejected_application_does_not_block(conn):
    assert judge(conn, I)["eligible"] is True


def test_graduated_student_cannot_take_leave(conn):
    conn.execute(text("UPDATE students SET academic_status = 'GRADUATED' WHERE student_id = :id"), {"id": A})
    result = judge(conn, A)
    assert "leave_kind" not in result
    assert result["eligible"] is False and [c["rule"] for c in result["checks"]] == ["LEAVE-STATUS"]


# ------------------------------------------------------------------ return judgement

def test_enrolled_student_cannot_return(conn):
    result = judge(conn, A, "RETURN", "2027-1", REGULAR)
    assert "leave_kind" not in result
    assert [c["rule"] for c in result["checks"]] == ["RETURN-STATUS"] and result["eligible"] is False


@pytest.mark.parametrize("day,eligible", [
    (date(2027, 1, 17), False), (REGULAR, True), (date(2027, 3, 29), True), (date(2027, 3, 30), False)])
def test_return_window_runs_to_the_quarter_line(conn, day, eligible):
    result = judge(conn, C, "RETURN", "2027-1", day)
    assert result["eligible"] is eligible
    assert failed(result) == ([] if eligible else ["RETURN-APPLICATION-WINDOW"])


def test_no_return_in_the_term_already_on_leave(conn):
    assert "RETURN-NO-ACTIVE-APPLICATION" in failed(judge(conn, C, "RETURN", "2026-2", date(2026, 9, 10)))


@pytest.mark.parametrize("type,term", [("MILITARY", "2026-2"), ("LEAVE", "2030-1"), ("LEAVE", "2026-3")])
def test_bad_parameters_raise(conn, type, term):
    assert error_of(lambda: judge(conn, A, type, term))["code"] == ErrorCode.INVALID_PARAMETER


def test_unknown_student_raises_not_found(conn):
    assert error_of(lambda: judge(conn, 999))["code"] == ErrorCode.NOT_FOUND


# ------------------------------------------------------------------ apply and cancel

def test_apply_leave_inserts_pending_and_keeps_the_status(conn):
    result = applications.apply_academic(conn, context(A), "LEAVE", "2026-2", "개인 사정")
    assert (result["type"], result["status"]) == ("academic_application", "PENDING")
    assert "일반휴학" in result["message"]
    row = application(conn, result["id"])
    assert (row.student_id, row.target_term_id, row.application_type, row.leave_kind, row.requested_semesters,
            row.reason, row.status, row.applied_to_status_at) == (
        A, "2026-2", "LEAVE", "GENERAL", 1, "개인 사정", "PENDING", None)
    assert student(conn, A).academic_status == "ENROLLED"
    assert error_of(lambda: applications.apply_academic(conn, context(A), "LEAVE", "2026-2"))[
        "code"] == ErrorCode.DUPLICATE_APPLICATION


def test_apply_re_leave_and_return_rows(conn):
    re_leave = applications.apply_academic(conn, context(C, REGULAR), "LEAVE", "2027-1")
    assert (application(conn, re_leave["id"]).leave_kind, "재휴학" in re_leave["message"]) == ("RE_LEAVE", True)
    conn.execute(text("DELETE FROM academic_applications WHERE application_id = :id"), {"id": re_leave["id"]})
    returned = applications.apply_academic(conn, context(C, REGULAR), "RETURN", "2027-1")
    row = application(conn, returned["id"])
    assert (row.application_type, row.leave_kind, row.requested_semesters, row.status) == (
        "RETURN", None, None, "PENDING")


def test_failed_apply_writes_nothing(conn):
    before = conn.execute(text("SELECT COUNT(*) FROM academic_applications")).scalar_one()
    error = error_of(lambda: applications.apply_academic(conn, context(A, DEMO), "LEAVE", "2027-1"))
    assert (error["code"], error["details"]["rule"]) == (ErrorCode.OUT_OF_PERIOD, "LEAVE-APPLICATION-WINDOW")
    assert conn.execute(text("SELECT COUNT(*) FROM academic_applications")).scalar_one() == before


def test_cancel_pending_application(conn):
    result = applications.cancel(conn, context(D), "ACADEMIC", 6)
    assert (result["type"], result["id"], result["status"]) == ("application_cancel", 6, "CANCELLED")
    row = application(conn, 6)
    assert row.status == "CANCELLED" and row.decided_at is not None
    assert error_of(lambda: applications.cancel(conn, context(D), "ACADEMIC", 6))["code"] == ErrorCode.NOT_CANCELLABLE
    assert judge(conn, D)["eligible"] is True  # a cancelled application no longer blocks


def test_cancel_refuses_approved_and_other_students_applications(conn):
    assert rules.check_cancel(conn, context(C), "ACADEMIC", 1)["code"] == ErrorCode.NOT_CANCELLABLE
    assert rules.check_cancel(conn, context(A), "ACADEMIC", 6)["code"] == ErrorCode.NOT_FOUND
    assert rules.check_cancel(conn, context(A), "ACADEMIC", 999)["code"] == ErrorCode.NOT_FOUND
    assert error_of(lambda: applications.cancel(conn, context(A), "ACADEMIC", 6))["code"] == ErrorCode.NOT_FOUND
    assert application(conn, 6).status == "PENDING"


# ------------------------------------------------------------------ term transitions

def test_seed_is_already_applied(conn):
    assert applications.apply_term_transitions(conn, DEMO) == []


def test_approved_leave_for_a_started_term_applies_at_once_and_only_once(conn):
    app_id = applications.apply_academic(conn, context(A), "LEAVE", "2026-2")["id"]
    assert applications.apply_term_transitions(conn, DEMO) == []  # PENDING is not applied
    approve(conn, app_id)
    assert applications.apply_term_transitions(conn, DEMO) == [
        {"student_id": A, "application_id": app_id, "from": "ENROLLED", "to": "ON_LEAVE"}]
    assert tuple(student(conn, A)) == ("ON_LEAVE", 1, 1)
    assert application(conn, app_id).applied_to_status_at is not None
    assert applications.apply_term_transitions(conn, DEMO) == []
    assert tuple(student(conn, A)) == ("ON_LEAVE", 1, 1)


def test_next_term_leave_waits_for_the_term_start(conn):
    app_id = applications.apply_academic(conn, context(A, REGULAR), "LEAVE", "2027-1")["id"]
    approve(conn, app_id)
    assert applications.apply_term_transitions(conn, REGULAR) == []
    assert student(conn, A).academic_status == "ENROLLED"
    assert applications.apply_term_transitions(conn, date(2027, 3, 1)) == []
    assert [t["to"] for t in applications.apply_term_transitions(conn, date(2027, 3, 2))] == ["ON_LEAVE"]


def test_re_leave_adds_to_the_counters(conn):
    app_id = applications.apply_academic(conn, context(C, REGULAR), "LEAVE", "2027-1")["id"]
    approve(conn, app_id)
    assert applications.apply_term_transitions(conn, date(2027, 3, 2)) == [
        {"student_id": C, "application_id": app_id, "from": "ON_LEAVE", "to": "ON_LEAVE"}]
    assert tuple(student(conn, C)) == ("ON_LEAVE", 2, 2)
    # The current leave term is now 2027-1; the seed has no later term to re-leave into.
    assert re_leave_target(conn, C) is None


def test_re_leave_target_follows_the_latest_applied_leave(conn):
    assert (re_leave_target(conn, C), re_leave_target(conn, K), re_leave_target(conn, A)) == ("2027-1", "2027-1", None)


def test_return_resets_the_consecutive_count(conn):
    app_id = applications.apply_academic(conn, context(K, REGULAR), "RETURN", "2027-1")["id"]
    approve(conn, app_id)
    assert applications.apply_term_transitions(conn, date(2027, 3, 2)) == [
        {"student_id": K, "application_id": app_id, "from": "ON_LEAVE", "to": "ENROLLED"}]
    assert tuple(student(conn, K)) == ("ENROLLED", 4, 0)


def test_rejected_and_cancelled_applications_are_never_applied(conn):
    app_id = applications.apply_academic(conn, context(A), "LEAVE", "2026-2")["id"]
    conn.execute(text("UPDATE academic_applications SET status = 'REJECTED' WHERE application_id = :id"),
                 {"id": app_id})
    applications.cancel(conn, context(D), "ACADEMIC", 6)
    assert applications.apply_term_transitions(conn, date(2027, 3, 2)) == []


def _pending_grades(conn):
    return conn.execute(text("SELECT COUNT(*) FROM enrollments AS e JOIN courses AS c ON c.course_id = e.course_id"
                             " WHERE c.term_id = '2026-2' AND e.grade_status = 'ONGOING'")).scalar_one()


def test_grades_are_finalized_on_the_release_date_once(conn):
    ongoing = _pending_grades(conn)
    assert ongoing > 0
    applications.apply_term_transitions(conn, date(2027, 1, 3))
    assert _pending_grades(conn) == ongoing
    assert applications.apply_term_transitions(conn, date(2027, 1, 4)) == []  # grades are not listed
    assert _pending_grades(conn) == 0
    mismatched = conn.execute(text("SELECT COUNT(*) FROM enrollments WHERE pending_grade_code IS NOT NULL"
                                   " AND grade_code IS NOT pending_grade_code")).scalar_one()
    assert mismatched == 0
    snapshot = conn.execute(text("SELECT enrollment_id, grade_status, grade_code FROM enrollments"
                                 " ORDER BY enrollment_id")).all()
    applications.apply_term_transitions(conn, date(2027, 1, 4))
    assert conn.execute(text("SELECT enrollment_id, grade_status, grade_code FROM enrollments"
                             " ORDER BY enrollment_id")).all() == snapshot


def test_execution_functions_do_not_commit(engine):
    with engine.connect() as connection:
        applications.apply_academic(connection, context(A), "LEAVE", "2026-2")
        applications.cancel(connection, context(D), "ACADEMIC", 6)
        applications.apply_term_transitions(connection, date(2027, 1, 4))
        connection.rollback()
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM academic_applications")).scalar_one() == 7
        assert application(connection, 6).status == "PENDING"
        assert _pending_grades(connection) > 0


# ------------------------------------------------------------------ registered semesters (DB_SPEC 3.2)

TERM_START = date(2027, 3, 2)


def registered(conn, *student_ids):
    return tuple(conn.execute(text("SELECT registered_semesters FROM students WHERE student_id = :id"),
                              {"id": student_id}).scalar_one() for student_id in student_ids)


def test_seed_semesters_are_not_counted_again(conn):
    before = registered(conn, A, C, H, J)
    applications.apply_term_transitions(conn, DEMO)
    applications.apply_term_transitions(conn, date(2027, 3, 1))
    assert registered(conn, A, C, H, J) == before == (6, 4, 1, 5)


def test_new_term_counts_enrolled_students_once(conn):
    applications.apply_term_transitions(conn, TERM_START)
    assert registered(conn, A, C, H, J, K) == (7, 4, 2, 6, 4)  # C and K stay on leave
    applications.apply_term_transitions(conn, TERM_START)
    applications.apply_term_transitions(conn, date(2027, 6, 1))
    assert registered(conn, A, C, H, J, K) == (7, 4, 2, 6, 4)
    # target_semester_no for the now current term is unchanged by the transition (B-05).
    assert students.target_semester_no(conn, context(A, TERM_START), "2027-1") == 7


def test_returning_student_is_counted_and_leaving_student_is_not(conn):
    returned = applications.apply_academic(conn, context(C, REGULAR), "RETURN", "2027-1")["id"]
    leave = applications.apply_academic(conn, context(A, REGULAR), "LEAVE", "2027-1")["id"]
    approve(conn, returned)
    approve(conn, leave)
    transitions = applications.apply_term_transitions(conn, TERM_START)
    assert {(t["student_id"], t["to"]) for t in transitions} == {(C, "ENROLLED"), (A, "ON_LEAVE")}
    assert registered(conn, A, C) == (6, 5)


def test_leave_for_an_already_counted_term_does_not_change_the_count(conn):
    app_id = applications.apply_academic(conn, context(A), "LEAVE", "2026-2")["id"]
    approve(conn, app_id)
    applications.apply_term_transitions(conn, DEMO)
    assert registered(conn, A) == (6,)


def test_term_count_marker_rolls_back_with_the_transaction(engine):
    with engine.connect() as connection:
        applications.apply_term_transitions(connection, TERM_START)
        connection.rollback()
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA user_version")).scalar_one() == 0
        assert registered(connection, A) == (6,)
        applications.apply_term_transitions(connection, TERM_START)
        connection.commit()
    with engine.connect() as connection:
        applications.apply_term_transitions(connection, TERM_START)
        assert registered(connection, A) == (7,)
