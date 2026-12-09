"""Prepare validated write requests without executing the underlying operation."""
import json
from uuid import uuid4

from sqlalchemy import text

from backend import rules
from backend.rules.academic import first_failure
from backend.rules.scholarship import apply_failure
from backend.services import applications, scholarships, seats
from backend.services.contracts import ServiceError
from backend.services.demo_settings import create_service_context
from .conversation import BoundaryError, Held, Rejected, ToolResult, check_owner, nonempty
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
                    payload = json.dumps({"tool": name, "arguments": args, "preview": preview}, ensure_ascii=False)
                    row = conn.execute(text("INSERT INTO action_drafts (action_id,student_id,conversation_id,call_id,"
                                            "action_type,payload_json,expires_at) VALUES (:id,:student_id,:cid,:call_id,"
                                            ":action,:payload,datetime('now','+5 minutes')) RETURNING *"),
                                       {**params, "id": "a_" + uuid4().hex, "action": action, "payload": payload}).one()
                return Held(owner, conversation_id, turn_id, call["call_id"], row.action_id, _card(row))
        except ServiceError as exc:
            return Rejected(ToolResult({"error": exc.error}, exc.error["code"]))

    async def presentation(self, owner, conversation_id, action_id):
        check_owner(owner)
        with self.engine.connect() as conn:
            row = conn.execute(text("SELECT * FROM action_drafts WHERE action_id=:id AND student_id=:student"
                                    " AND conversation_id=:cid"),
                               {"id": action_id, "student": owner.student_id, "cid": conversation_id}).one_or_none()
            if row is None:
                raise BoundaryError("NOT_FOUND")
            return _card(row)
