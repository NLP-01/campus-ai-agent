"""S-03: scholarship judgements (single and bulk), list, PORTAL application and cancellation on the seeded DB.

Seed (backend/db/seed_data.py): 16 scholarships, all target 2027-1 / basis 2026-2; only 면학A(4) and
면학B(5) are PORTAL with agent applications (면학A window 2027-01-26~02-02, 면학B 03-16~03-27), 희망플러스(9)
is PORTAL without. 2026-2 grades are released 2027-01-04 and finalized by `apply_term_transitions`.
A(1) 6 semesters, Q8, 2026-2 pending 4.25 (18 credits); B(2) pending 1.40; C(3) on leave for 2026-2 with
2026-1 grades; H(8) 2026-2 freshman; L(12) BASIC_LIVELIHOOD, pending 2.12 (12 credits); M(13) retake of a
2026-1 F; N(14) 8 semesters registered.
"""
import inspect
import json
from datetime import date, datetime

import pytest
from sqlalchemy import text

from backend import rules
from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.rules.scholarship import EXPRESSIONS, scholarship_rules, term_grades
from backend.rules.validators import RULES_DIR
from backend.services import applications, scholarships
from backend.services.contracts import SERVICE_PROTOCOLS, ErrorCode, ServiceContext, ServiceError
from backend.services.demo_settings import KST

A, B, C, H, L, M, N = 1, 2, 3, 8, 12, 13, 14
MERIT, CORP, WORK, MYEONHAK_A, MYEONHAK_B, BOHUN, IMPROVE, HOPEPLUS, SPECIAL = 1, 2, 3, 4, 5, 6, 8, 9, 15
DEMO, RELEASED, WINDOW = date(2026, 11, 16), date(2027, 1, 5), date(2027, 1, 27)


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


def released(conn, day):
    """Moves the demo date: grades whose release date passed are finalized (P-03 does this)."""
    applications.apply_term_transitions(conn, day)
    return day


def error_of(call):
    with pytest.raises(ServiceError) as caught:
        call()
    return caught.value.error


def check_of(result, rule):
    return next(check for check in result["checks"] if check["rule"] == rule)


def statuses(bulk):
    return {item["scholarship_id"]: item["status"] for item in bulk["results"]}


@pytest.mark.parametrize("module,name,function", [
    ("rules", "check_scholarship", rules.check_scholarship),
    ("rules", "check_all_scholarships", rules.check_all_scholarships),
    ("scholarships", "list", scholarships.list), ("scholarships", "apply", scholarships.apply),
])
def test_signatures_match_contracts(module, name, function):
    contract = inspect.signature(getattr(SERVICE_PROTOCOLS[module], name))
    actual = inspect.signature(function)
    assert list(actual.parameters.values()) == [p for p in contract.parameters.values() if p.name != "self"]
    assert actual.return_annotation == contract.return_annotation


def test_every_rule_check_expression_is_supported():
    data = json.loads((RULES_DIR / "scholarship.json").read_text(encoding="utf-8"))
    used = {check["check"] for rule in data["scholarships"] for check in rule["checks"]}
    assert used <= set(EXPRESSIONS)
    names = [[EXPRESSIONS[c["check"]][0] for c in rule["checks"]] for rule in data["scholarships"]]
    assert all(len(set(n)) == len(n) for n in names)  # `<rule_id>.<name>` stays unique per scholarship


# ------------------------------------------------------------------ list


def test_list_has_16_scholarships_with_method_and_window(conn):
    items = scholarships.list(conn, context(A))
    assert [item["scholarship_id"] for item in items] == list(range(1, 17))
    assert [i["scholarship_id"] for i in items if i["apply_supported"]] == [MYEONHAK_A, MYEONHAK_B]
    assert items[MYEONHAK_A - 1] == {
        "scholarship_id": 4, "name": "면학A장학금", "target_term_id": "2027-1", "application_method": "PORTAL",
        "apply_supported": True, "application_start": "2027-01-26", "application_end": "2027-02-02"}
    assert items[HOPEPLUS - 1]["application_method"] == "PORTAL" and not items[HOPEPLUS - 1]["apply_supported"]
    assert len(scholarships.list(conn, context(A), "2027-1")) == 16
    assert scholarships.list(conn, context(A), "2026-2") == []


def test_seeded_rule_ids_match_rule_json(conn):
    seeded = set(conn.execute(text("SELECT rule_id FROM scholarships")).scalars())
    assert seeded == set(scholarship_rules()) and len(seeded) == 16


# ------------------------------------------------------------------ grades


def test_basis_gpa_is_truncated_and_needs_finalized_grades(conn):
    assert not term_grades(conn, context(L), "2026-2").finalized  # before the release date
    released(conn, WINDOW)
    grades = term_grades(conn, context(L, WINDOW), "2026-2")
    assert (grades.finalized, grades.gpa, grades.earned_credits) == (True, 2.12, 12)  # 2.125 → 2.12


def test_released_date_without_finalized_records_is_still_pending(conn):
    # demo_date passed the release date but the transition has not finalized the ONGOING records yet.
    result = rules.check_scholarship(conn, context(A, RELEASED), MERIT)
    assert result["status"] == "PENDING_GRADES" and result["basis"]["finalized"] is False


# ------------------------------------------------------------------ bulk judgement


def test_bulk_before_grade_release(conn):
    bulk = rules.check_all_scholarships(conn, context(A))
    assert bulk["basis"] == {"target_term_id": "2027-1", "target_semester_no": 7, "term_id": "2026-2",
                             "finalized": False, "grade_release_date": "2027-01-04",
                             "target_term_status": "ENROLLED", "income_bracket": "Q8"}
    found = statuses(bulk)
    assert SPECIAL not in found and len(found) == 15  # hide_in_summary
    assert found[MERIT] == "PENDING_GRADES" and found[MYEONHAK_A] == "NOT_ELIGIBLE"
    merit = next(item for item in bulk["results"] if item["scholarship_id"] == MERIT)
    assert merit["summary"] == "2026-2 성적 확정(2027-01-04) 후 판정" and "checks" not in merit
    myeonhak = next(item for item in bulk["results"] if item["scholarship_id"] == MYEONHAK_A)
    assert "국가장학금 소득구간이 기초생활수급으로 확인되어야 합니다." in myeonhak["failed"]
    assert bulk["apply_candidates"] == []


def test_bulk_after_grade_release(conn):
    bulk = rules.check_all_scholarships(conn, context(A, released(conn, RELEASED)))
    assert (bulk["basis"]["finalized"], bulk["basis"]["gpa"], bulk["basis"]["earned_credits"]) == (True, 4.25, 18)
    found = statuses(bulk)
    assert found[MERIT] == "ELIGIBLE" and found[BOHUN] == "NEEDS_VERIFICATION" and found[CORP] == "NEEDS_VERIFICATION"
    assert found[IMPROVE] == "NOT_ELIGIBLE"  # no 2026-1 record to compare
    order = ["ELIGIBLE", "NEEDS_VERIFICATION", "PENDING_GRADES", "NOT_ELIGIBLE"]
    assert [order.index(item["status"]) for item in bulk["results"]] == sorted(
        order.index(item["status"]) for item in bulk["results"])
    merit = next(item for item in bulk["results"] if item["scholarship_id"] == MERIT)
    assert merit["application_method"] == "AUTO_SELECTION" and merit["apply_supported"] is False
    assert merit["selection"] == ["학과(부)별 성적 70% + 토익 30% 순위 선발"]
    assert merit["summary"] == "기준 충족. 신청 없이 학교가 선발합니다"
    bohun = next(item for item in bulk["results"] if item["scholarship_id"] == BOHUN)
    assert bohun["extra_requirements"] == ["국가유공자 등 (손)자녀 증빙(대학수업료등면제대상자 증명서, 가족관계증명서)"]
    assert all("scholarship_id" in item for item in bulk["results"])


def test_apply_candidates_lists_eligible_portal_scholarships(conn):
    bulk = rules.check_all_scholarships(conn, context(L, released(conn, WINDOW)))
    assert bulk["apply_candidates"] == [MYEONHAK_A]
    assert statuses(bulk)[MYEONHAK_B] == "NOT_ELIGIBLE"  # outside its own window


def test_academic_warning_excludes_every_scholarship(conn):
    bulk = rules.check_all_scholarships(conn, context(B, released(conn, RELEASED)))
    assert bulk["basis"]["gpa"] == 1.4
    assert set(statuses(bulk).values()) == {"NOT_ELIGIBLE"}
    single = rules.check_scholarship(conn, context(B, RELEASED), MERIT)
    assert check_of(single, "SCH-NOT-ACADEMIC-WARNING") == {
        "rule": "SCH-NOT-ACADEMIC-WARNING", "required": ">= 1.6", "actual": 1.4, "passed": False,
        "source": ["SKU-SCHOLAR-010", "SKU-SCHOLAR-011", "SKU-WARN-002"]}


def test_ninth_semester_is_beyond_the_regular_term(conn):
    bulk = rules.check_all_scholarships(conn, context(N, released(conn, RELEASED)))
    assert bulk["basis"]["target_semester_no"] == 9
    assert set(statuses(bulk).values()) == {"NOT_ELIGIBLE"}
    single = rules.check_scholarship(conn, context(N, RELEASED), WORK)
    assert check_of(single, "SCH-REGULAR-TERM")["passed"] is False
    assert any("정규학기 초과" in note for note in single["notes"])


def test_eighth_semester_merit_needs_12_credits(conn):
    conn.execute(text("UPDATE students SET registered_semesters = 7 WHERE student_id = :id"), {"id": A})
    result = rules.check_scholarship(conn, context(A, released(conn, RELEASED)), MERIT)
    assert result["basis"]["target_semester_no"] == 8
    assert check_of(result, "SCH-MERIT.earned_credits")["required"] == ">= 12"
    assert rules.check_scholarship(conn, context(L, RELEASED), MERIT)["basis"]["target_semester_no"] == 7
    assert check_of(rules.check_scholarship(conn, context(L, RELEASED), MERIT),
                    "SCH-MERIT.earned_credits")["required"] == ">= 15"


def test_improvement_compares_with_the_prior_registered_term(conn):
    # M: 2026-1 F (retaken, excluded) + B0 → 3.0; 2026-2 B+ + B0 → 3.25; +0.25 is not enough.
    result = rules.check_scholarship(conn, context(M, released(conn, RELEASED)), IMPROVE)
    assert check_of(result, "SCH-IMPROVE.prior_gpa")["actual"] == 3.0
    assert check_of(result, "SCH-IMPROVE.gpa_improvement") | {"source": None} == {
        "rule": "SCH-IMPROVE.gpa_improvement", "required": ">= 0.5", "actual": 0.25, "passed": False, "source": None}
    assert result["status"] == "NOT_ELIGIBLE"


# ------------------------------------------------------------------ target term status and basis term


def test_on_leave_student_without_return_is_not_enrolled_in_target(conn):
    result = rules.check_scholarship(conn, context(C), WORK)
    assert check_of(result, "SCH-STATUS")["actual"] == "ON_LEAVE" and result["status"] == "NOT_ELIGIBLE"


def test_pending_return_counts_as_enrolled_and_uses_term_before_leave(conn):
    conn.execute(text("INSERT INTO academic_applications (student_id, target_term_id, application_type)"
                      " VALUES (:id, '2027-1', 'RETURN')"), {"id": C})
    result = rules.check_scholarship(conn, context(C), WORK)
    assert check_of(result, "SCH-STATUS")["passed"] is True
    assert result["basis"] == {"target_term_id": "2027-1", "target_semester_no": 5, "term_id": "2026-1",
                               "finalized": True, "grade_release_date": "2026-07-03"}
    assert result["status"] == "ELIGIBLE"
    assert "복학 신청이 승인된다는 전제로 한 판정입니다." in result["notes"]


def test_enrolled_student_with_leave_for_target_is_on_leave(conn):
    conn.execute(text("INSERT INTO academic_applications (student_id, target_term_id, application_type, leave_kind,"
                      " requested_semesters) VALUES (:id, '2027-1', 'LEAVE', 'GENERAL', 1)"), {"id": A})
    assert check_of(rules.check_scholarship(conn, context(A), WORK), "SCH-STATUS")["actual"] == "ON_LEAVE"


def test_no_basis_term_waives_grades_only_for_hopeplus(conn):
    conn.execute(text("DELETE FROM attendance_records WHERE enrollment_id IN"
                      " (SELECT enrollment_id FROM enrollments WHERE student_id = :id)"), {"id": H})
    conn.execute(text("DELETE FROM enrollments WHERE student_id = :id"), {"id": H})
    day = WINDOW
    hope = rules.check_scholarship(conn, context(H, day), HOPEPLUS)
    assert hope["basis"]["term_id"] is None
    assert not any(check["rule"] in ("SCH-NOT-ACADEMIC-WARNING", "SCH-HOPEPLUS.gpa") for check in hope["checks"])
    assert hope["status"] == "NEEDS_VERIFICATION"
    work = rules.check_scholarship(conn, context(H, day), WORK)
    assert work["status"] == "NOT_ELIGIBLE" and any("입학 첫 학기" in note for note in work["notes"])
    bulk = rules.check_all_scholarships(conn, context(H, day))
    item = next(item for item in bulk["results"] if item["scholarship_id"] == WORK)
    assert item["failed"] == ["입학 첫 학기는 직전학기 성적이 없어 대상이 아닙니다. 신입생 장학은 입학 성적으로 별도 선발합니다."]
    assert error_of(lambda: scholarships.apply(conn, context(H, day), MYEONHAK_A))["code"] == ErrorCode.NOT_ELIGIBLE


# ------------------------------------------------------------------ single judgement


def test_single_judgement_shape_for_myeonhak_a(conn):
    result = rules.check_scholarship(conn, context(L, released(conn, WINDOW)), MYEONHAK_A)
    assert (result["status"], result["application_method"], result["apply_supported"]) == ("ELIGIBLE", "PORTAL", True)
    assert [check["rule"] for check in result["checks"]] == [
        "SCH-NOT-ACADEMIC-WARNING", "SCH-STATUS", "SCH-REGULAR-TERM", "SCH-APPLICATION-WINDOW", "SCH-NO-DUPLICATE",
        "SCH-MYEONHAK-A.income_bracket", "SCH-MYEONHAK-A.earned_credits", "SCH-MYEONHAK-A.gpa"]
    assert check_of(result, "SCH-APPLICATION-WINDOW")["required"] == "2027-01-26~2027-02-02"
    assert all(check["source"] for check in result["checks"])
    assert result["notes"] == ["등록금 전액 장학이므로 다른 장학금과 이중수혜할 수 없습니다(생활비성 장학 제외)."]


def test_pending_grades_checks_are_null(conn):
    result = rules.check_scholarship(conn, context(L), MYEONHAK_A)
    grade = check_of(result, "SCH-MYEONHAK-A.gpa")
    assert (grade["actual"], grade["passed"]) == (None, None)
    assert result["status"] == "NOT_ELIGIBLE"  # 2026-11-16 is outside the window: non-grade failure first


def test_myeonhak_b_gpa_threshold_depends_on_income_bracket(conn):
    day = released(conn, RELEASED)
    assert check_of(rules.check_scholarship(conn, context(A, day), MYEONHAK_B), "SCH-MYEONHAK-B.gpa")["required"] == ">= 2.0"
    assert check_of(rules.check_scholarship(conn, context(L, day), MYEONHAK_B), "SCH-MYEONHAK-B.gpa")["required"] == ">= 1.6"


def test_unknown_scholarship_is_not_found(conn):
    assert error_of(lambda: rules.check_scholarship(conn, context(A), 99))["code"] == ErrorCode.NOT_FOUND


# ------------------------------------------------------------------ apply


def application_rows(conn, student_id):
    return conn.execute(text("SELECT scholarship_id, status FROM scholarship_applications WHERE student_id = :id"),
                        {"id": student_id}).all()


def test_apply_myeonhak_a_creates_pending_application(conn):
    day = released(conn, WINDOW)
    result = scholarships.apply(conn, context(L, day), MYEONHAK_A)
    assert (result["type"], result["status"]) == ("scholarship_application", "PENDING")
    assert result["message"].startswith("면학A장학금 신청이 접수되었습니다.")
    assert [tuple(row) for row in application_rows(conn, L)] == [(MYEONHAK_A, "PENDING")]
    again = rules.check_scholarship(conn, context(L, day), MYEONHAK_A)
    assert check_of(again, "SCH-NO-DUPLICATE")["actual"] == "PENDING" and again["status"] == "NOT_ELIGIBLE"
    error = error_of(lambda: scholarships.apply(conn, context(L, day), MYEONHAK_A))
    assert error["code"] == ErrorCode.DUPLICATE_APPLICATION and error["details"]["rule"] == "SCH-NO-DUPLICATE"


@pytest.mark.parametrize("scholarship_id,method", [
    (MERIT, "AUTO_SELECTION"), (BOHUN, "EMAIL"), (WORK, "NOTICE"), (HOPEPLUS, "PORTAL")])
def test_apply_not_supported(conn, scholarship_id, method):
    error = error_of(lambda: scholarships.apply(conn, context(A, released(conn, WINDOW)), scholarship_id))
    assert error["code"] == ErrorCode.APPLY_NOT_SUPPORTED
    assert error["details"]["application_method"] == method and error["details"]["source"] == ["SKU-FAQ-016"]
    assert application_rows(conn, A) == []


def test_apply_outside_window_is_out_of_period(conn):
    error = error_of(lambda: scholarships.apply(conn, context(L), MYEONHAK_A))
    assert error["code"] == ErrorCode.OUT_OF_PERIOD and error["details"]["rule"] == "SCH-APPLICATION-WINDOW"


def test_apply_without_income_bracket_is_not_eligible(conn):
    error = error_of(lambda: scholarships.apply(conn, context(A, released(conn, WINDOW)), MYEONHAK_A))
    assert error["code"] == ErrorCode.NOT_ELIGIBLE and error["details"]["rule"] == "SCH-MYEONHAK-A.income_bracket"


def test_apply_before_grades_are_finalized_is_refused(conn):
    error = error_of(lambda: scholarships.apply(conn, context(L, WINDOW), MYEONHAK_A))  # transition not run
    assert error["code"] == ErrorCode.NOT_ELIGIBLE and error["details"]["status"] == "PENDING_GRADES"
    assert application_rows(conn, L) == []


# ------------------------------------------------------------------ cancel


def test_cancel_scholarship_application(conn):
    day = released(conn, WINDOW)
    application_id = scholarships.apply(conn, context(L, day), MYEONHAK_A)["id"]
    assert rules.check_cancel(conn, context(A, day), "SCHOLARSHIP", application_id)["code"] == ErrorCode.NOT_FOUND
    assert rules.check_cancel(conn, context(L, day), "SCHOLARSHIP", application_id) is None
    result = applications.cancel(conn, context(L, day), "SCHOLARSHIP", application_id)
    assert result == {"type": "application_cancel", "id": application_id, "status": "CANCELLED",
                      "message": "면학A장학금 신청을 취소했습니다. 취소 후에는 같은 장학금에 다시 신청할 수 없습니다."}
    assert [tuple(row) for row in application_rows(conn, L)] == [(MYEONHAK_A, "CANCELLED")]
    error = error_of(lambda: applications.cancel(conn, context(L, day), "SCHOLARSHIP", application_id))
    assert error["code"] == ErrorCode.NOT_CANCELLABLE
    error = error_of(lambda: scholarships.apply(conn, context(L, day), MYEONHAK_A))
    assert error["code"] == ErrorCode.DUPLICATE_APPLICATION  # no re-application after cancelling


def test_approved_scholarship_application_is_not_cancellable(conn):
    day = released(conn, WINDOW)
    application_id = scholarships.apply(conn, context(L, day), MYEONHAK_A)["id"]
    conn.execute(text("UPDATE scholarship_applications SET status = 'APPROVED' WHERE application_id = :id"),
                 {"id": application_id})
    assert rules.check_cancel(conn, context(L, day), "SCHOLARSHIP", application_id)["code"] == ErrorCode.NOT_CANCELLABLE
