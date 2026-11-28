"""A-02a function catalog and ToolAccess adapter for injected read fixtures."""
import re
from collections.abc import Awaitable, Callable, Mapping

from .conversation import (
    BoundaryError,
    CatalogSnapshot,
    SessionOwner,
    ToolDescriptor,
    ToolResult,
    ValidatedCall,
    ValidationFailure,
    check_owner,
)

_ID = {"type": "integer", "minimum": 1}
_TERM = {"type": "string", "pattern": "^[0-9]{4}-[12]$"}
_TEXT = {"type": "string", "pattern": r"\S"}
_BOOL = {"type": "boolean"}
_ACADEMIC = {"type": "string", "enum": ["LEAVE", "RETURN"]}
_KIND = {"type": "string", "enum": ["SCHOLARSHIP", "ACADEMIC"]}


def _valid_value(value, field):
    if field["type"] == "integer":
        return type(value) is int and value >= field["minimum"]
    if field["type"] == "boolean":
        return type(value) is bool
    if not isinstance(value, str):
        return False
    if "enum" in field:
        return value in field["enum"]
    if field is _TERM:
        return re.fullmatch(r"[0-9]{4}-[12]", value) is not None
    return re.search(field["pattern"], value) is not None


def _tool(name, description, properties, required, *, approval=False):
    parameters = {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }
    if name == "get_my_attendance":
        parameters["anyOf"] = [{"required": ["course_query"]}, {"required": ["course_id"]}]
    if approval:
        description += " 이 도구는 사용자의 버튼 승인 후에만 실행된다."

    def validate(arguments):
        return (
            isinstance(arguments, dict)
            and required_keys <= arguments.keys() <= properties.keys()
            and all(_valid_value(value, properties[key]) for key, value in arguments.items())
            and (name != "get_my_attendance" or bool(arguments))
        )

    required_keys = set(required)
    schema = {
        "type": "function",
        "name": name,
        "description": description,
        "strict": False,
        "parameters": parameters,
    }
    return schema, ToolDescriptor(name, approval, validate)


_TOOLS = (
    _tool("get_my_grades",
          "본인의 학기별 성적·평점·이수 학점을 조회한다.",
          {"term_id": _TERM}, []),
    _tool("list_scholarships",
          "장학금 종류와 신청 방법을 조회한다.",
          {}, []),
    _tool("check_scholarship_eligibility",
          "장학 자격을 판정한다. scholarship_id를 생략하면 16종 전체를 판정한다.",
          {"scholarship_id": _ID}, []),
    _tool("get_my_academic_status",
          "본인의 현재 학적을 조회한다.",
          {}, []),
    _tool("check_academic_application_eligibility",
          "대상 학기의 일반휴학·재휴학 또는 복학 자격을 판정한다.",
          {"type": _ACADEMIC, "target_term_id": _TERM}, ["type","target_term_id"]),
    _tool("list_study_rooms",
          "열람실 목록과 운영 현황을 조회한다.",
          {}, []),
    _tool("get_available_seats",
          "선택한 열람실의 빈 좌석을 조회한다.",
          {"room_id": _ID, "want_window": _BOOL, "want_outlet": _BOOL}, ["room_id"]),
    _tool("get_my_courses",
          "본인이 수강한 강의 목록을 조회한다.",
          {"term_id": _TERM}, []),
    _tool("get_my_attendance",
          "강의명이나 별칭(course_query) 또는 확정된 course_id로 본인의 출결을 조회한다.",
          {"course_query": _TEXT, "course_id": _ID}, []),
    _tool("search_policy",
          "관련 학칙·운영 안내와 인용할 규정 ID 및 조항을 검색한다.",
          {"query": _TEXT}, ["query"]),
    _tool("get_my_applications",
          "본인의 신청·처리 내역과 활성 좌석을 조회한다.",
          {}, []),
    _tool("apply_scholarship",
          "포털 신청형 장학금을 접수한다.",
          {"scholarship_id": _ID}, ["scholarship_id"], approval=True),
    _tool("apply_academic_application",
          "휴학(LEAVE, 한 학기) 또는 복학(RETURN)을 신청한다. 일반휴학과 재휴학은 서버에서 구분한다.",
          {"type": _ACADEMIC, "target_term_id": _TERM, "reason": _TEXT}, ["type","target_term_id"], approval=True),
    _tool("assign_seat",
          "선택한 빈 좌석을 발급한다.",
          {"seat_id": _ID}, ["seat_id"], approval=True),
    _tool("release_seat",
          "본인의 활성 좌석을 반납한다.",
          {}, [], approval=True),
    _tool("cancel_application",
          "본인의 접수 대기(PENDING) 장학 또는 학사 신청을 취소한다.",
          {"kind": _KIND, "application_id": _ID}, ["kind","application_id"], approval=True),
)
_CATALOG = CatalogSnapshot(*zip(*_TOOLS))
_READ_NAMES = {tool.name for tool in _CATALOG.descriptors if not tool.requires_approval}
ReadHandler = Callable[[SessionOwner, dict], Awaitable[ToolResult]]


class ToolRegistry:
    """Expose the fixed model catalog and delegate reads to server-side handlers."""

    def __init__(self, read_handlers: Mapping[str, ReadHandler]):
        self._read_handlers = dict(read_handlers)
        if self._read_handlers.keys() != _READ_NAMES:
            raise ValueError("Register one read handler for every read tool.")

    async def snapshot(self, owner: SessionOwner) -> CatalogSnapshot:
        check_owner(owner)
        return _CATALOG

    async def validate(self, descriptor: ToolDescriptor, parsed_arguments: dict,
                       owner: SessionOwner) -> ValidatedCall | ValidationFailure:
        check_owner(owner)
        if (_CATALOG.find(descriptor.namespace, descriptor.name) is not descriptor
                or not descriptor.validator(parsed_arguments)):
            return ValidationFailure()
        return ValidatedCall(descriptor, parsed_arguments)

    async def execute_read(self, validated_call: ValidatedCall, owner: SessionOwner) -> ToolResult:
        check_owner(owner)
        descriptor = validated_call.descriptor
        if (descriptor.requires_approval
                or _CATALOG.find(descriptor.namespace, descriptor.name) is not descriptor
                or not descriptor.validator(validated_call.arguments)):
            raise BoundaryError("INVALID_PARAMETER")
        return await self._read_handlers[descriptor.name](owner, dict(validated_call.arguments))
