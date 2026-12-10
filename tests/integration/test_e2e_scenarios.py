"""T-02: DB_SPEC 7장 예시 시나리오를 공개 API로 끝까지 실행한다.

실제 앱 전체(FastAPI → 에이전트 엔진 → 툴 레지스트리 → 승인 게이트 → 서비스·규칙 → SQLite 시드)를 띄우고,
GPT 자리에만 미리 정한 툴 호출을 넣는다. 시나리오마다 다음을 확인한다.

- 요청 → 툴 호출 순서 (채팅 응답의 tool_activity와 GPT에 돌아간 툴 결과)
- 승인 카드 내용 (제목·항목·경고) 또는 카드가 생기지 않음
- [네]/[아니요] 이후 GPT에 돌아간 결과와 최종 DB 상태

GPT가 올바른 툴을 고르는지는 이 파일이 아니라 실제 GPT 점검(test_live_gpt_questions.py)이 확인한다.
규정 검색은 임베딩 모델 없이 돌도록, 임베딩 자리에 BM25 순위를 그대로 쓰는 대역을 넣는다
(검색 품질은 NLP 테스트의 범위).
"""
import json
from dataclasses import dataclass
from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from agent_fakes import FakeModel, call, message, result
from backend import main
from backend.db.seed import build_database
from backend.nlp.bm25 import BM25Index
from backend.nlp.corpus import load_corpus
from backend.nlp.entity import EntityResolver
from backend.nlp.hybrid import HybridRetriever
from backend.nlp.tokenizer import KiwiTokenizer
from backend.services.demo_settings import PROJECT_ROOT, update_settings

TOKEN = "e2e-admin-token"
A, B, C, D, E, F, G, H, I, J, K, L, M, N = range(1, 15)
SEAT_193, SEAT_195, SEAT_A03 = 8, 10, 15
DEMO = date(2026, 11, 16)


# ---------------------------------------------------------------- offline NLP stand-ins

@dataclass(frozen=True)
class _Ranked:
    chunk: object
    rank: int
    score: float


class LexicalStandIn:
    """임베딩 자리: BM25 순위를 그대로 돌려주고 관련도 검사는 통과시킨다."""

    def __init__(self, bm25):
        self.bm25 = bm25

    def search(self, query, top_k=5, category=None):
        return [_Ranked(r.chunk, r.rank, 1.0) for r in self.bm25.search(query, top_k=top_k, category=category)]


class FlatEncoder:
    """강의 별칭 매칭이 의미 검색 단계까지 가도 모델을 내려받지 않게 하는 고정 벡터."""
    model_name = model_revision = "fake"
    dimension = 2
    max_seq_length = 128
    tokenizer = None

    def encode_documents(self, texts):
        return np.tile(np.array([[1.0, 0.0]], dtype=np.float32), (len(texts), 1))

    def encode_query(self, text):
        return np.array([1.0, 0.0], dtype=np.float32)


@pytest.fixture(scope="module")
def offline_nlp():
    bm25 = BM25Index(load_corpus(PROJECT_ROOT / "policies" / "chunks.jsonl"), KiwiTokenizer())
    return EntityResolver(encoder=FlatEncoder()), HybridRetriever(bm25, LexicalStandIn(bm25))


# ---------------------------------------------------------------- demo driver

class Demo:
    def __init__(self, app, client, model):
        self.app, self.client, self.model = app, client, model
        self.conversation = None

    # 학생 측
    def login(self, student_id):
        assert self.client.post("/api/demo/login", json={"student_id": student_id}).is_success
        self.conversation = None

    def chat(self, text_, *replies):
        """학생 메시지 하나와, 그 턴에서 GPT가 차례로 돌려줄 응답들."""
        self.model.replies.extend(replies)
        sent = len(self.model.requests)
        body = {"message": text_}
        if self.conversation:
            body["conversation_id"] = self.conversation
        response = self.client.post("/api/chat", json=body)
        assert response.status_code == 200, response.text
        turn = response.json()
        self.conversation = turn["conversation_id"]
        assert not self.model.replies, "준비한 GPT 응답이 남았습니다(툴 루프가 예상보다 일찍 멈춤)"
        turn["requests"] = len(self.model.requests) - sent
        return turn

    def press(self, card, button, *replies):
        self.model.replies.extend(replies)
        response = self.client.post(f"/api/actions/{card['action_id']}/{button}")
        assert response.status_code == 200, response.text
        assert not self.model.replies
        return response.json()

    def output(self, call_id):
        """GPT에 마지막으로 돌려준 call_id의 툴 결과."""
        for request in reversed(self.model.requests):
            for item in request.input_items:
                if item.get("type") == "function_call_output" and item.get("call_id") == call_id:
                    return json.loads(item["output"])
        raise AssertionError(f"툴 결과 없음: {call_id}")

    # 관리자(Mock 승인 패널) 측
    def admin(self, method, path, **kwargs):
        response = self.client.request(method, "/api/admin" + path, headers={"X-Admin-Token": TOKEN}, **kwargs)
        assert response.is_success, response.text
        return response.json() if response.content else None

    def set_date(self, day):
        return self.admin("POST", "/demo-date", json={"demo_date": day.isoformat()})

    def decide_application(self, application_id, decision="APPROVED"):
        return self.admin("POST", f"/applications/{application_id}/decide", json={"decision": decision})

    # DB
    def one(self, sql, **params):
        with self.app.state.engine.connect() as conn:
            return conn.execute(text(sql), params).one_or_none()

    def scalar(self, sql, **params):
        with self.app.state.engine.connect() as conn:
            return conn.execute(text(sql), params).scalar()


@pytest.fixture
def demo(tmp_path, db_path, monkeypatch, offline_nlp):
    resolver, retriever = offline_nlp
    real = main.create_service_agent
    monkeypatch.setattr(main, "create_service_agent",
                        lambda model, engine, root: real(model, engine, root, resolver=resolver, retriever=retriever))
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    build_database(db_path)
    # 좌석 운영시간 검사는 실제 시각을 쓰므로 끄고, 휴관일 시나리오에서만 켠다.
    update_settings(root=tmp_path, demo_date=DEMO, seat_operation_check=False)
    model = FakeModel()
    app = main.create_app(db_path=db_path, root=tmp_path, model=model)
    with TestClient(app) as client:
        yield Demo(app, client, model)


def tools(*calls):
    return result(*calls)


def ask(call_id, name, **arguments):
    return call(call_id, name, json.dumps(arguments, ensure_ascii=False))


def activity(turn):
    return [m["tool"] for m in turn["messages"] if m["type"] == "tool_activity"]


def cards(turn):
    return [m["card"] for m in turn["messages"] if m["type"] == "approval_card"]


def fields(card):
    return {f["label"]: f["value"] for f in card["fields"]}


def failed_rules(check):
    return [c["rule"] for c in check["checks"] if c["passed"] is False]


def sources(check, rule):
    return next(c["source"] for c in check["checks"] if c["rule"] == rule)


def drafts(demo, student_id):
    return demo.scalar("SELECT count(*) FROM action_drafts WHERE student_id=:s", s=student_id)


# ---------------------------------------------------------------- 1. 장학: 성적 확정 전

def test_1_scholarship_check_before_grade_release(demo):
    demo.login(A)
    turn = demo.chat("나 장학금 받을 수 있어?",
                     tools(ask("c1", "check_scholarship_eligibility")), result(message("판정 결과입니다.")))
    assert activity(turn) == ["check_scholarship_eligibility"]
    assert not cards(turn)
    out = demo.output("c1")
    assert out["basis"]["finalized"] is False and out["basis"]["grade_release_date"] == "2027-01-04"
    status = {r["scholarship_id"]: r["status"] for r in out["results"]}
    assert status[1] == "PENDING_GRADES"   # 성적우수: 성적 확정 전
    assert status[4] == "NOT_ELIGIBLE"     # 면학A: 소득구간 미해당
    assert not out["apply_candidates"]
    assert all(s in {"PENDING_GRADES", "NOT_ELIGIBLE"} for s in status.values())


# ---------------------------------------------------------------- 1-1. 성적 확정 후: 선발형·증빙형

def test_1_1_after_release_merit_is_selected_and_bohun_needs_proof(demo):
    demo.set_date(date(2027, 1, 5))
    demo.login(A)
    demo.chat("다시 확인해 줘", tools(ask("c1", "check_scholarship_eligibility")), result(message()))
    status = {r["scholarship_id"]: r for r in demo.output("c1")["results"]}
    merit, bohun = status[1], status[6]
    assert merit["status"] == "ELIGIBLE" and merit["apply_supported"] is False
    assert merit["application_method"] == "AUTO_SELECTION" and "SKU-FAQ-016" in merit["source"]
    assert bohun["status"] == "NEEDS_VERIFICATION" and bohun["application_method"] == "EMAIL"


# ---------------------------------------------------------------- 2. 면학A 신청 → [네] → PENDING

def test_2_myeonhak_a_application_is_approved_by_button(demo):
    demo.set_date(date(2027, 1, 27))
    demo.login(L)
    turn = demo.chat("면학A장학금 신청해 줘",
                     tools(ask("c1", "check_scholarship_eligibility", scholarship_id=4)),
                     tools(ask("c2", "apply_scholarship", scholarship_id=4)))
    assert activity(turn) == ["check_scholarship_eligibility"]
    assert demo.output("c1")["status"] == "ELIGIBLE"
    card, = cards(turn)
    assert card["action_type"] == "APPLY_SCHOLARSHIP" and card["status"] == "PREPARED"
    assert fields(card) == {"장학금": "면학A장학금", "대상 학기": "2027-1"}
    assert demo.scalar("SELECT count(*) FROM scholarship_applications WHERE student_id=:s", s=L) == 0

    decided = demo.press(card, "confirm", result(message("접수되었습니다.")))
    assert decided["action"]["status"] == "CONFIRMED"
    assert demo.output("c2")["status"] == "SUCCESS"
    row = demo.one("SELECT scholarship_id, status FROM scholarship_applications WHERE student_id=:s", s=L)
    assert tuple(row) == (4, "PENDING")


# ---------------------------------------------------------------- 2-1. 평점 1.6 미만

def test_2_1_low_gpa_is_excluded(demo):
    demo.set_date(date(2027, 1, 5))
    demo.login(B)
    demo.chat("장학금 받을 수 있어?", tools(ask("c1", "check_scholarship_eligibility")), result(message()))
    out = demo.output("c1")
    assert out["basis"]["finalized"] is True
    assert not out["apply_candidates"]
    assert all(r["status"] != "ELIGIBLE" for r in out["results"])
    assert "SKU-SCHOLAR-011" in json.dumps(out, ensure_ascii=False)


# ---------------------------------------------------------------- 2-2. 선발형 장학 신청 시도: 카드 없음

def test_2_2_auto_selection_scholarship_cannot_be_applied(demo):
    demo.login(A)
    turn = demo.chat("성적우수장학금 신청해 줘",
                     tools(ask("c1", "apply_scholarship", scholarship_id=1)), result(message("선발형입니다.")))
    assert not cards(turn)
    assert demo.output("c1")["error"]["code"] == "APPLY_NOT_SUPPORTED"
    assert drafts(demo, A) == 0


# ---------------------------------------------------------------- 2-3. 재수강 성적

def test_2_3_retake_hides_old_grade_and_counts_new_one(demo):
    demo.login(M)
    demo.chat("성적 보여줘", tools(ask("c1", "get_my_grades")), result(message()))
    terms = {t["term_id"]: t for t in demo.output("c1")["terms"]}
    old = next(c for c in terms["2026-1"]["courses"] if c["course_name"] == "데이터베이스")
    assert (old["grade_code"], old["gpa_excluded_reason"]) == ("N/A", "RETAKEN")
    assert terms["2026-1"]["gpa"] == 3.0 and terms["2026-1"]["earned_credits"] == 3  # F 과목 제외
    retake = next(c for c in terms["2026-2"]["courses"] if c["course_name"] == "데이터베이스")
    assert retake["is_retake"] is True and retake["grade_status"] == "ONGOING"

    demo.set_date(date(2027, 1, 5))
    demo.chat("확정됐어?", tools(ask("c2", "get_my_grades", term_id="2026-2")), result(message()))
    term = demo.output("c2")["terms"][0]
    retake = next(c for c in term["courses"] if c["course_name"] == "데이터베이스")
    assert retake["grade_status"] == "FINALIZED" and retake["is_retake"] is True
    assert term["gpa"] is not None and not term["has_ongoing"]


# ---------------------------------------------------------------- 2-4. 정규학기 초과

def test_2_4_ninth_semester_target_is_not_eligible(demo):
    demo.login(N)
    demo.chat("장학금 확인해 줘", tools(ask("c1", "check_scholarship_eligibility")), result(message()))
    out = demo.output("c1")
    assert out["basis"]["target_semester_no"] == 9
    assert {r["status"] for r in out["results"]} == {"NOT_ELIGIBLE"}
    assert "SKU-SCHOLAR-016" in json.dumps(out, ensure_ascii=False)


# ---------------------------------------------------------------- 2-5. 복학 신청 후 장학 판정

def test_2_5_returning_student_is_judged_on_pre_leave_term(demo):
    demo.set_date(date(2027, 1, 20))
    demo.login(C)
    turn = demo.chat("복학 신청해 줘", tools(ask("c1", "apply_academic_application", type="RETURN",
                                               target_term_id="2027-1")))
    demo.press(cards(turn)[0], "confirm", result(message()))
    demo.chat("장학금은?", tools(ask("c2", "check_scholarship_eligibility")), result(message()))
    basis = demo.output("c2")["basis"]
    assert basis["target_term_status"] != "ON_LEAVE"
    assert basis["term_id"] == "2026-1"  # 휴학(2026-2) 직전 학기


# ---------------------------------------------------------------- 3. 휴학생의 휴학 요청 = 재휴학, 기간

@pytest.mark.parametrize(("day", "open_"), [(DEMO, False), (date(2027, 1, 20), True), (date(2027, 2, 5), False)])
def test_3_re_leave_window(demo, day, open_):
    demo.set_date(day)
    demo.login(C)
    turn = demo.chat("다음 학기도 휴학할래",
                     tools(ask("c1", "check_academic_application_eligibility", type="LEAVE", target_term_id="2027-1")),
                     result(message()))
    out = demo.output("c1")
    assert out["leave_kind"] == "RE_LEAVE"
    assert out["eligible"] is open_
    assert failed_rules(out) == ([] if open_ else ["LEAVE-RE-LEAVE-WINDOW"])
    assert not cards(turn)


# ---------------------------------------------------------------- 4. 중복 휴학 신청

def test_4_duplicate_leave_application_is_blocked_without_card(demo):
    demo.login(D)
    turn = demo.chat("휴학 신청해 줘", tools(ask("c1", "apply_academic_application", type="LEAVE",
                                               target_term_id="2026-2")), result(message()))
    assert not cards(turn)
    error = demo.output("c1")["error"]
    assert error["code"] == "DUPLICATE_APPLICATION"
    assert error["details"]["rule"] == "LEAVE-NO-ACTIVE-APPLICATION"
    assert demo.scalar("SELECT count(*) FROM academic_applications WHERE student_id=:s", s=D) == 1
    assert drafts(demo, D) == 0


# ---------------------------------------------------------------- 5. 좌석 두 번째 발급 거부 → 반납

def test_5_second_seat_is_refused_then_release_by_button(demo):
    demo.login(E)
    turn = demo.chat("193번 자리 줘", tools(ask("c1", "assign_seat", seat_id=SEAT_193)), result(message()))
    assert not cards(turn)
    assert demo.output("c1")["error"]["code"] == "STUDENT_HAS_SEAT"

    turn = demo.chat("자리 반납해 줘", tools(ask("c2", "release_seat")))
    card, = cards(turn)
    assert card["action_type"] == "RELEASE_SEAT"
    assert fields(card) == {"열람실": "4층 제2열람실", "좌석": "A03번"}
    decided = demo.press(card, "confirm", result(message("반납했습니다.")))
    assert decided["invalidate"]
    assert demo.scalar("SELECT count(*) FROM seat_assignments WHERE student_id=:s AND released_at IS NULL", s=E) == 0
    assert demo.scalar("SELECT released_at FROM seat_assignments WHERE seat_id=:seat", seat=SEAT_A03) is not None


# ---------------------------------------------------------------- 6. 강의 별칭 → 출결

def test_6_alias_resolves_to_enrolled_course_attendance(demo):
    demo.login(F)
    turn = demo.chat("AI개론 결석 몇 번 했어?", tools(ask("c1", "get_my_attendance", course_query="AI개론")),
                     result(message()))
    assert activity(turn) == ["get_my_attendance"]
    out = demo.output("c1")
    assert out["course"]["course_name"] == "인공지능개론"
    assert out["summary"]["ABSENT"] == 2 and out["summary"]["LATE"] == 1
    assert "결석으로 처리하지 않" in out["note"]


# ---------------------------------------------------------------- 7. [아니요] → 다른 좌석 → [네]

def test_7_decline_then_other_window_seat_is_assigned(demo):
    demo.login(G)
    turn = demo.chat("8층 도서관 창가 자리 신청해 줘",
                     tools(ask("c1", "list_study_rooms")),
                     tools(ask("c2", "get_available_seats", room_id=1, want_window=True)),
                     tools(ask("c3", "assign_seat", seat_id=SEAT_193)))
    assert activity(turn) == ["list_study_rooms", "get_available_seats"]
    window = [s["seat_no"] for s in demo.output("c2")["seats"]]
    assert "193" in window and "195" in window
    first, = cards(turn)
    assert fields(first) == {"열람실": "8층 제1열람실", "좌석": "193번 (창가, 콘센트)"}

    declined = demo.press(first, "decline", tools(ask("c4", "assign_seat", seat_id=SEAT_195)))
    assert declined["action"]["status"] == "CANCELLED"
    assert demo.output("c3")["error"]["code"] == "USER_DECLINED"
    assert demo.scalar("SELECT count(*) FROM seat_assignments WHERE student_id=:s", s=G) == 0
    second, = cards(declined)
    assert fields(second)["좌석"] == "195번 (창가)"

    confirmed = demo.press(second, "confirm", result(message("195번이 발급되었습니다.")))
    assert confirmed["action"]["status"] == "CONFIRMED"
    assert demo.scalar("SELECT seat_id FROM seat_assignments WHERE student_id=:s AND released_at IS NULL",
                       s=G) == SEAT_195


# ---------------------------------------------------------------- 8. 이번 학기 휴학 → Mock 승인 → 즉시 반영

def test_8_current_term_leave_is_applied_on_mock_approval(demo):
    demo.login(A)
    turn = demo.chat("이번 학기 휴학하고 싶어",
                     tools(ask("c1", "check_academic_application_eligibility", type="LEAVE", target_term_id="2026-2")),
                     tools(ask("c2", "apply_academic_application", type="LEAVE", target_term_id="2026-2")))
    assert demo.output("c1")["eligible"] is True
    card, = cards(turn)
    assert card["action_type"] == "APPLY_LEAVE"
    assert fields(card) == {"대상 학기": "2026-2", "신청 구분": "일반휴학"}
    assert "학과(부)장 면담" in card["warning"] and "번복할 수 없습니다" in card["warning"]

    demo.press(card, "confirm", result(message()))
    app_id, status = demo.one("SELECT application_id, status FROM academic_applications WHERE student_id=:s", s=A)
    assert status == "PENDING"
    assert demo.scalar("SELECT academic_status FROM students WHERE student_id=:s", s=A) == "ENROLLED"

    demo.decide_application(app_id)
    assert demo.scalar("SELECT academic_status FROM students WHERE student_id=:s", s=A) == "ON_LEAVE"


# ---------------------------------------------------------------- 9. 입학학기 휴학 불가

@pytest.mark.parametrize("student_id", [H, J])
def test_9_entry_term_leave_is_refused_with_policy(demo, student_id):
    demo.login(student_id)
    turn = demo.chat("이번 학기 휴학할래",
                     tools(ask("c1", "check_academic_application_eligibility", type="LEAVE", target_term_id="2026-2")),
                     tools(ask("c2", "apply_academic_application", type="LEAVE", target_term_id="2026-2")),
                     result(message()))
    out = demo.output("c1")
    assert failed_rules(out) == ["LEAVE-NOT-ENTRY-TERM"]
    assert "SKU-LEAVE-006" in sources(out, "LEAVE-NOT-ENTRY-TERM")
    assert not cards(turn)
    assert drafts(demo, student_id) == 0


# ---------------------------------------------------------------- 10. 다음 학기 휴학: 기간 외 → 기간 내 → 학기 개시 반영

def test_10_next_term_leave_follows_the_calendar(demo):
    demo.login(A)
    demo.chat("다음 학기 휴학할래",
              tools(ask("c1", "check_academic_application_eligibility", type="LEAVE", target_term_id="2027-1")),
              result(message()))
    assert failed_rules(demo.output("c1")) == ["LEAVE-APPLICATION-WINDOW"]

    demo.set_date(date(2027, 1, 20))
    turn = demo.chat("지금은 돼?", tools(ask("c2", "apply_academic_application", type="LEAVE",
                                            target_term_id="2027-1")))
    demo.press(cards(turn)[0], "confirm", result(message()))
    app_id = demo.scalar("SELECT application_id FROM academic_applications WHERE student_id=:s", s=A)
    demo.decide_application(app_id)
    assert demo.scalar("SELECT academic_status FROM students WHERE student_id=:s", s=A) == "ENROLLED"

    moved = demo.set_date(date(2027, 3, 2))
    assert {"student_id": A, "application_id": app_id, "from": "ENROLLED", "to": "ON_LEAVE"} in moved["transitions"]
    assert demo.scalar("SELECT academic_status FROM students WHERE student_id=:s", s=A) == "ON_LEAVE"


# ---------------------------------------------------------------- 11. 군입대 휴학: 신청 대신 안내

def test_11_military_leave_is_explained_from_policy(demo):
    demo.login(I)
    turn = demo.chat("군대 가는데 휴학 신청해 줘",
                     tools(ask("c1", "search_policy", query="군입대 휴학 신청 방법 서류")),
                     result(message("교무과에 직접 제출해야 합니다.")))
    assert activity(turn) == ["search_policy"]
    assert not cards(turn)
    ids = [r["policy_id"] for r in demo.output("c1")["results"]]
    assert {"SKU-LEAVE-004", "SKU-FAQ-004"} & set(ids)
    assert drafts(demo, I) == 0


# ---------------------------------------------------------------- 12. 연속 4학기 휴학생의 재휴학

def test_12_fifth_consecutive_leave_is_refused(demo):
    demo.set_date(date(2027, 1, 20))
    demo.login(K)
    turn = demo.chat("휴학 연장할래",
                     tools(ask("c1", "check_academic_application_eligibility", type="LEAVE", target_term_id="2027-1")),
                     tools(ask("c2", "apply_academic_application", type="LEAVE", target_term_id="2027-1")),
                     result(message()))
    out = demo.output("c1")
    assert "LEAVE-CONSECUTIVE-LIMIT" in failed_rules(out)
    assert "SKU-LEAVE-009" in sources(out, "LEAVE-CONSECUTIVE-LIMIT")
    assert not cards(turn) and drafts(demo, K) == 0


# ---------------------------------------------------------------- 13. 복학 → 승인 → 학기 개시에 재학

def test_13_return_is_applied_at_term_start(demo):
    demo.set_date(date(2027, 1, 20))
    demo.login(C)
    turn = demo.chat("복학 신청해 줘", tools(ask("c1", "apply_academic_application", type="RETURN",
                                               target_term_id="2027-1")))
    card, = cards(turn)
    assert card["action_type"] == "APPLY_RETURN"
    assert "등록금 납부와 수강신청" in card["warning"]
    demo.press(card, "confirm", result(message()))
    app_id = demo.scalar("SELECT application_id FROM academic_applications WHERE student_id=:s AND status='PENDING'",
                         s=C)
    demo.decide_application(app_id)
    demo.set_date(date(2027, 3, 2))
    status, consecutive = demo.one(
        "SELECT academic_status, consecutive_leave_semesters FROM students WHERE student_id=:s", s=C)
    assert (status, consecutive) == ("ENROLLED", 0)


# ---------------------------------------------------------------- 14. 휴관일 좌석 신청

def test_14_closed_day_seat_request_gets_no_card(demo):
    demo.admin("POST", "/seat-hours-check", json={"enabled": True})
    demo.set_date(date(2026, 11, 21))  # 토요일
    demo.login(G)
    turn = demo.chat("자리 신청해 줘", tools(ask("c1", "assign_seat", seat_id=SEAT_193)), result(message()))
    assert not cards(turn)
    error = demo.output("c1")["error"]
    assert error["code"] == "OUT_OF_PERIOD" and "SKU-LIB-018" in error["details"]["source"]
    assert demo.scalar("SELECT count(*) FROM seat_assignments WHERE student_id=:s", s=G) == 0


# ---------------------------------------------------------------- 승인 게이트: 채팅 문장은 승인이 아니다 (DB_SPEC 8장)

def test_chat_text_yes_does_not_execute_pending_write(demo):
    demo.login(G)
    turn = demo.chat("193번 자리 신청해 줘", tools(ask("c1", "assign_seat", seat_id=SEAT_193)))
    card, = cards(turn)
    follow = demo.chat("응 신청해", result(message("카드의 버튼으로 승인해 주세요.")))
    assert not cards(follow)
    assert demo.client.get("/api/actions/" + card["action_id"]).json()["status"] == "SUPERSEDED"
    assert demo.output("c1")["error"]["code"] == "USER_SUPERSEDED"
    assert demo.scalar("SELECT count(*) FROM seat_assignments WHERE student_id=:s", s=G) == 0
    assert demo.client.post(f"/api/actions/{card['action_id']}/confirm").status_code == 409


def test_expired_draft_cannot_be_confirmed_and_changes_nothing(demo):
    demo.login(G)
    card, = cards(demo.chat("193번 자리 신청해 줘", tools(ask("c1", "assign_seat", seat_id=SEAT_193))))
    with demo.app.state.engine.begin() as conn:
        conn.execute(text("UPDATE action_drafts SET expires_at='2000-01-01 00:00:00'"))
    assert demo.client.post(f"/api/actions/{card['action_id']}/confirm").status_code == 410
    assert demo.client.get("/api/actions/" + card["action_id"]).json()["status"] == "EXPIRED"
    assert demo.scalar("SELECT count(*) FROM seat_assignments WHERE student_id=:s", s=G) == 0
