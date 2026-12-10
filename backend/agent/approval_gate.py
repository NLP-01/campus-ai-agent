"""Prepare validated write requests without executing the underlying operation."""
import json
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend import rules
from backend.rules.academic import first_failure
from backend.rules.scholarship import apply_failure
from backend.services import applications, scholarships, seats
from backend.services.contracts import ServiceError
from backend.services.demo_settings import create_service_context
from .conversation import BoundaryError, Held, Rejected, ToolResult, TrustedDecision, check_owner, nonempty
from .tool_registry import _CATALOG


# Execution bindings for the trusted confirmation path. Preparation invokes only the checks.
WRITE_SERVICES = {
    "apply_scholarship": scholarships.apply,
    "apply_academic_application": applications.apply_academic,
    "assign_seat": seats.assign,
    "release_seat": seats.release,
    "cancel_application": applications.cancel,
}


def _require_eligible(error):
    if error is not None:
        raise ServiceError(error)


def _preview(conn, ctx, name, args):
    """Capture the server-verified target and warnings in the same transaction as the draft."""
    warning = None
    if name == "apply_scholarship":
        eligibility = rules.check_scholarship(conn, ctx, **args)
        _require_eligible(apply_failure(eligibility))
        action, title = "APPLY_SCHOLARSHIP", "장학금 신청"
        fields = {"장학금": eligibility["name"], "대상 학기": eligibility["basis"]["target_term_id"]}
    elif name == "apply_academic_application":
        result = rules.check_academic(conn, ctx, args["type"], args["target_term_id"])
        _require_eligible(first_failure(result))
        label = applications.TYPE_LABEL[(args["type"], result.get("leave_kind"))]
        action, title = "APPLY_" + args["type"], label + " 신청"
        fields = {"대상 학기": result["target_term_id"], "신청 구분": label}
        if "reason" in args:
            fields["사유"] = args["reason"]
        if args["type"] == "LEAVE":
            warning = "휴학 신청 전 학과(부)장 면담(또는 유선상담)이 필요합니다. 승인 후 같은 학기 안에서 휴학·복학을 번복할 수 없습니다."
            if conn.execute(text("SELECT 1 FROM scholarship_applications WHERE student_id=:id LIMIT 1"),
                            {"id": ctx.student_id}).scalar():
                warning += " 장학 대상자는 등록 후 휴학해야 합니다."
        else:
            warning = "복학 후 지정된 등록 기간에 등록금 납부와 수강신청을 해야 합니다."
    elif name == "assign_seat":
        _require_eligible(rules.check_seat_assign(conn, ctx, **args))
        row = conn.execute(text("SELECT r.name, s.seat_no, s.is_window, s.has_outlet FROM study_seats s"
                                " JOIN study_rooms r ON r.room_id=s.room_id WHERE s.seat_id=:seat_id"), args).one()
        features = ", ".join(label for enabled, label in ((row.is_window, "창가"), (row.has_outlet, "콘센트")) if enabled)
        action, title = "ASSIGN_SEAT", "열람실 좌석 발급"
        fields = {"열람실": row.name, "좌석": f"{row.seat_no}번" + (f" ({features})" if features else "")}
    elif name == "release_seat":
        _require_eligible(rules.check_seat_release(conn, ctx))
        active = seats.get_active(conn, ctx)
        action, title = "RELEASE_SEAT", "열람실 좌석 반납"
        fields = {"열람실": active["room_name"], "좌석": f"{active['seat_no']}번"}
    else:
        _require_eligible(rules.check_cancel(conn, ctx, **args))
        mine = applications.list_mine(conn, ctx)
        group = args["kind"]
        item = next(row for row in mine[group.lower() + "_applications"] if row["application_id"] == args["application_id"])
        action = "CANCEL_" + group + "_APPLICATION"
        if group == "SCHOLARSHIP":
            title = "장학 신청 취소"
            fields = {"장학금": item["scholarship_name"]}
            warning = "취소 후에는 같은 장학금에 다시 신청할 수 없습니다."
        else:
            title = "학사 신청 취소"
            fields = {"대상 학기": item["target_term_id"], "신청 구분": applications.TYPE_LABEL[(item["type"], item.get("leave_kind"))]}
        fields["신청 번호"] = str(args["application_id"])
    return action, {"title": title, "question": f"{title} 요청을 진행할까요?",
                    "fields": [{"label": k, "value": v} for k, v in fields.items()], "warning": warning}


def _card(row):
    return {**json.loads(row.payload_json)["preview"], "action_type": row.action_type,
            "action_id": row.action_id, "status": row.status, "expires_at": row.expires_at.replace(" ", "T") + "Z"}


class ApprovalGate:
    def __init__(self, engine, root):
        self.engine = engine
        self.root = root

    async def prepare(self, owner, conversation_id, turn_id, call, validated_call):
        check_owner(owner)
        descriptor, args = validated_call.descriptor, validated_call.arguments
        name = descriptor.name
        if (not all(map(nonempty, (conversation_id, turn_id, call.get("call_id"))))
                or call.get("name") != name or name not in WRITE_SERVICES
                or _CATALOG.find(descriptor.namespace, name) is not descriptor or not descriptor.validator(args)):
            raise BoundaryError("INVALID_PARAMETER")
        ctx = create_service_context(owner.student_id, root=self.root)
        params = {"student_id": owner.student_id, "cid": conversation_id, "call_id": call["call_id"]}
        try:
            with self.engine.begin() as conn:
                _expire(conn, owner.student_id)
                existing = conn.execute(text("SELECT * FROM action_drafts WHERE conversation_id=:cid"
                                             " AND call_id=:call_id"), params).one_or_none()
                if existing is not None:
                    saved = json.loads(existing.payload_json)
                    if (existing.student_id != owner.student_id or existing.status != "PREPARED"
                            or saved.get("tool") != name or saved.get("arguments") != args):
                        raise BoundaryError("INVALID_PARAMETER")
                    row = existing
                else:
                    if conn.execute(text("SELECT 1 FROM action_drafts WHERE student_id=:student_id"
                                         " AND status='PREPARED'"), params).scalar():
                        return Rejected(ToolResult({"error": {"code": "ONE_APPROVAL_AT_A_TIME",
                                                  "message": "먼저 대기 중인 승인을 처리해 주세요."}}, "ONE_APPROVAL_AT_A_TIME"))
                    action, preview = _preview(conn, ctx, name, args)
                    saved = {"tool": name, "arguments": args, "preview": preview, "turn_id": turn_id}
                    if name == "release_seat":
                        saved["assignment_id"] = _active_assignment(conn, owner.student_id)
                    payload = json.dumps(saved, ensure_ascii=False)
                    row = conn.execute(text("INSERT INTO action_drafts (action_id,student_id,conversation_id,call_id,"
                                            "action_type,payload_json,expires_at) VALUES (:id,:student_id,:cid,:call_id,"
                                            ":action,:payload,datetime('now','+5 minutes')) RETURNING *"),
                                       {**params, "id": "a_" + uuid4().hex, "action": action, "payload": payload}).one()
                return Held(owner, conversation_id, turn_id, call["call_id"], row.action_id, _card(row))
        except ServiceError as exc:
            return Rejected(ToolResult({"error": exc.error}, exc.error["code"]))

    async def presentation(self, owner, conversation_id, action_id):
        check_owner(owner)
        with self.engine.begin() as conn:
            _expire(conn, owner.student_id)
            row = conn.execute(text("SELECT * FROM action_drafts WHERE action_id=:id AND student_id=:student"
                                    " AND conversation_id=:cid"),
                               {"id": action_id, "student": owner.student_id, "cid": conversation_id}).one_or_none()
            if row is None:
                raise BoundaryError("NOT_FOUND")
            return _card(row)


    def lookup(self, owner, action_id):
        check_owner(owner)
        with self.engine.begin() as conn:
            _expire(conn, owner.student_id)
            return _owned(conn, owner, action_id)

    async def supersede(self, owner, conversation_id, call_id, action_id=None):
        check_owner(owner)
        with self.engine.begin() as conn:
            _expire(conn, owner.student_id)
            row = conn.execute(text("SELECT * FROM action_drafts WHERE student_id=:sid AND conversation_id=:cid"
                                    " AND call_id=:call"), {"sid": owner.student_id, "cid": conversation_id,
                                                           "call": call_id}).one_or_none()
            if row is None or (action_id is not None and row.action_id != action_id):
                raise BoundaryError("NOT_FOUND")
            if row.status == "PREPARED":
                _finish_draft(conn, row.action_id, "SUPERSEDED")
                row = _owned(conn, owner, row.action_id)
            return _decision(owner, row)

    async def resolve(self, owner, conversation_id, action_id):
        row = self.lookup(owner, action_id)
        if row.conversation_id != conversation_id:
            raise BoundaryError("NOT_FOUND")
        if row.status == "PREPARED":
            turn = json.loads(row.payload_json)["turn_id"]
            return Held(owner, conversation_id, turn, row.call_id, action_id, _card(row))
        return _decision(owner, row)

    async def decide(self, owner, conversation_id, action_id, *, confirm):
        check_owner(owner)
        executed = False
        try:
            with self.engine.begin() as conn:
                _expire(conn, owner.student_id)
                row = _owned(conn, owner, action_id)
                if row.conversation_id != conversation_id:
                    raise BoundaryError("NOT_FOUND")
                if row.status == "PREPARED":
                    if confirm:
                        self._execute(conn, owner, row)
                        executed = True
                    else:
                        _finish_draft(conn, action_id, "CANCELLED")
        except (ServiceError, IntegrityError) as exc:
            # The failed business transaction has rolled back before this transaction starts.
            error = exc.error if isinstance(exc, ServiceError) else {"code": "VERIFY_FAILED"}
            with self.engine.begin() as conn:
                _finish_draft(conn, action_id, "FAILED", error=error["code"])

        with self.engine.begin() as conn:
            row = _owned(conn, owner, action_id)
            if executed and not _verified_record(conn, row, json.loads(row.payload_json)["result"]):
                conn.execute(text("UPDATE action_drafts SET status='FAILED',error_code='VERIFY_FAILED'"
                                  " WHERE action_id=:id AND status='CONFIRMED'"), {"id": action_id})
                row = _owned(conn, owner, action_id)
            return _decision(owner, row)

    def _execute(self, conn, owner, row):
        saved = json.loads(row.payload_json)
        tool, args = saved["tool"], saved["arguments"]
        ctx = create_service_context(owner.student_id, root=self.root)
        action, preview = _preview(conn, ctx, tool, args)
        if (action != row.action_type or preview != saved["preview"]
                or tool == "release_seat" and _active_assignment(conn, owner.student_id) != saved.get("assignment_id")):
            raise ServiceError({"code": "DRAFT_NOT_PENDING", "message": "승인 대상이 변경되었습니다."})
        result = WRITE_SERVICES[tool](conn, ctx, **args)
        record = _verified_record(conn, row, result)
        if record is None:
            raise ServiceError({"code": "VERIFY_FAILED", "message": "처리 결과를 확인할 수 없습니다."})
        saved["result"] = result
        saved["verified_record"] = record
        conn.execute(text("UPDATE action_drafts SET status='CONFIRMED', decided_at=CURRENT_TIMESTAMP,"
                          " result_entity_id=:entity, payload_json=:payload WHERE action_id=:id"),
                     {"entity": result["id"], "payload": json.dumps(saved, ensure_ascii=False), "id": row.action_id})


def _active_assignment(conn, student_id):
    return conn.execute(text("SELECT assignment_id FROM seat_assignments WHERE student_id=:id AND released_at IS NULL"),
                        {"id": student_id}).scalar_one_or_none()


def _expire(conn, student_id):
    conn.execute(text("UPDATE action_drafts SET status='EXPIRED',decided_at=CURRENT_TIMESTAMP"
                      " WHERE student_id=:id AND status='PREPARED' AND datetime(expires_at)<=CURRENT_TIMESTAMP"),
                 {"id": student_id})


def _owned(conn, owner, action_id):
    row = conn.execute(text("SELECT * FROM action_drafts WHERE action_id=:id AND student_id=:student"),
                       {"id": action_id, "student": owner.student_id}).one_or_none()
    if row is None:
        raise BoundaryError("NOT_FOUND")
    return row


def _finish_draft(conn, action_id, status, error=None):
    conn.execute(text("UPDATE action_drafts SET status=:status,decided_at=CURRENT_TIMESTAMP,error_code=:error"
                      " WHERE action_id=:id AND status='PREPARED'"), {"id": action_id, "status": status, "error": error})


def _verified_record(conn, row, result):
    params = {"sid": row.student_id, "id": result["id"]}
    if row.action_type in ("ASSIGN_SEAT", "RELEASE_SEAT"):
        current = conn.execute(text("SELECT assignment_id,seat_id,assigned_at,released_at FROM seat_assignments"
                                    " WHERE student_id=:sid AND assignment_id=:id"), params).one_or_none()
        if current is None:
            return None
        if row.action_type == "RELEASE_SEAT":
            valid = current.released_at is not None
        else:
            valid = current.seat_id == json.loads(row.payload_json)["arguments"]["seat_id"] and current.released_at is None
        return dict(current._mapping) if valid else None
    table = "scholarship_applications" if "SCHOLARSHIP" in row.action_type else "academic_applications"
    status = conn.execute(text(f"SELECT status FROM {table} WHERE student_id=:sid AND application_id=:id"),
                          params).scalar_one_or_none()
    return {"application_id": result["id"], "status": status} if status == result["status"] else None


def _decision(owner, row):
    saved = json.loads(row.payload_json)
    action = {"action_id": row.action_id, "status": row.status}
    if row.status == "CONFIRMED":
        action["result"] = saved["result"]
        output = ToolResult({"status": "SUCCESS", "result": saved["result"], "record": saved["verified_record"]})
    else:
        code = {"CANCELLED": "USER_DECLINED", "SUPERSEDED": "USER_SUPERSEDED",
                "EXPIRED": "DRAFT_EXPIRED", "FAILED": row.error_code}[row.status]
        if row.status == "FAILED":
            action["error_code"] = code
        output = ToolResult({"status": row.status, "error": {"code": code}}, code)
    return TrustedDecision(owner, row.conversation_id, saved["turn_id"], row.call_id, row.action_id,
                           row.status, output, action)
