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


def _tool(name, description, properties, required, *, approval=False, label=None):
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
    # label: 채팅창 tool_activity 표시 이름(API_SPEC 5.2). 읽기 툴만 표시된다.
    return schema, ToolDescriptor(name, approval, validate, activity_label=label)


_TOOLS = (
    _tool("get_my_grades",
          "본인의 학기별 성적·평점·이수 학점을 조회한다.",
          {"term_id": _TERM}, [], label="성적 조회"),
    _tool("list_scholarships",
          "장학금 종류와 신청 방법을 조회한다.",
          {}, [], label="장학금 목록 조회"),
    _tool("check_scholarship_eligibility",
          "장학 자격을 판정한다. scholarship_id를 생략하면 16종 전체를 판정한다.",
          {"scholarship_id": _ID}, [], label="장학금 자격 확인"),
    _tool("get_my_academic_status",
          "본인의 현재 학적을 조회한다.",
          {}, [], label="학적 조회"),
    _tool("check_academic_application_eligibility",
          "대상 학기의 일반휴학·재휴학 또는 복학 자격을 판정한다.",
          {"type": _ACADEMIC, "target_term_id": _TERM}, ["type","target_term_id"], label="휴·복학 자격 확인"),
    _tool("list_study_rooms",
          "열람실 목록과 운영 현황을 조회한다.",
          {}, [], label="열람실 조회"),
    _tool("get_available_seats",
          "선택한 열람실의 빈 좌석을 조회한다.",
          {"room_id": _ID, "want_window": _BOOL, "want_outlet": _BOOL}, ["room_id"], label="빈 좌석 조회"),
    _tool("get_my_courses",
          "본인이 수강한 강의 목록을 조회한다.",
          {"term_id": _TERM}, [], label="수강 강의 조회"),
    _tool("get_my_attendance",
          "강의명이나 별칭(course_query) 또는 확정된 course_id로 본인의 출결을 조회한다.",
          {"course_query": _TEXT, "course_id": _ID}, [], label="출결 조회"),
    _tool("search_policy",
          "관련 학칙·운영 안내와 인용할 규정 ID 및 조항을 검색한다.",
          {"query": _TEXT}, ["query"], label="학칙 검색"),
    _tool("get_my_applications",
          "본인의 신청·처리 내역과 활성 좌석을 조회한다.",
          {}, [], label="신청 내역 조회"),
    _tool("apply_scholarship",
          "포털 신청형 장학금을 접수한다.",
          {"scholarship_id": _ID}, ["scholarship_id"], approval=True),
    _tool("apply_academic_application",
          "휴학(LEAVE, 한 학기) 또는 복학(RETURN)을 신청한다. 일반휴학과 재휴학은 서버에서 구분한다.",
          {"type": _ACADEMIC, "target_term_id": _TERM, "reason": _TEXT}, ["type","target_term_id"], approval=True),
    _tool("assign_seat",
          "선택한 빈 좌석을 발급한다. 학생당 활성 좌석은 하나뿐이며, 이미 쓰는 좌석이 있으면 먼저 반납해야 한다.",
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


def service_tool_registry(engine, root, *, resolver=None, retriever=None):
    """Bind the model-facing reads to the same services used by the portal."""
    from functools import cache
    from backend import rules
    from backend.nlp.bm25 import BM25Index
    from backend.nlp.corpus import load_corpus
    from backend.nlp.embedding import EmbeddingIndex
    from backend.nlp.entity import EntityResolver
    from backend.nlp.hybrid import HybridRetriever, NoRelevantPolicyError
    from backend.nlp.tokenizer import KiwiTokenizer
    from backend.services import applications, attendance, courses, grades, scholarships, seats, students
    from backend.services.contracts import ServiceError
    from backend.services.demo_settings import PROJECT_ROOT, create_service_context

    @cache
    def course_resolver():
        return resolver if resolver is not None else EntityResolver()

    @cache
    def policy_retriever():
        if retriever is not None:
            return retriever
        chunks = load_corpus(PROJECT_ROOT / "policies" / "chunks.jsonl")
        return HybridRetriever(BM25Index(chunks, KiwiTokenizer()),
                               EmbeddingIndex(chunks, cache_dir=root / "var" / "embeddings"))

    def get_attendance(conn, ctx, course_query=None, course_id=None):
        if course_id is None:
            match = course_resolver().resolve_course(conn, ctx, course_query)
            if match.resolved is None:
                return ToolResult(match.to_dict(), match.status.value)
            course_id = match.resolved.entity_id
        return attendance.get_attendance(conn, ctx, course_id)

    def eligibility(conn, ctx, scholarship_id=None):
        if scholarship_id is None:
            return rules.check_all_scholarships(conn, ctx)
        return rules.check_scholarship(conn, ctx, scholarship_id)

    def bind(function, list_key=None, **defaults):
        async def read(owner, arguments):
            ctx = create_service_context(owner.student_id, root=root)
            try:
                with engine.connect() as conn:
                    data = function(conn, ctx, **defaults, **arguments)
            except ServiceError as exc:
                return ToolResult({"error": exc.error}, exc.error["code"])
            if isinstance(data, ToolResult):
                return data
            return ToolResult({list_key: data} if list_key else data)
        return read

    async def search(owner, arguments):
        try:
            return ToolResult({"results": policy_retriever().search_policy(**arguments)})
        except NoRelevantPolicyError as exc:
            return ToolResult({"error": {"code": exc.code, "message": "관련 학칙 근거가 없습니다."}}, exc.code)

    return ToolRegistry({
        "get_my_grades": bind(grades.get_grades),
        "list_scholarships": bind(scholarships.list, "scholarships"),
        "check_scholarship_eligibility": bind(eligibility),
        "get_my_academic_status": bind(students.get_profile),
        "check_academic_application_eligibility": bind(rules.check_academic),
        "list_study_rooms": bind(seats.list_rooms, "rooms"),
        "get_available_seats": bind(seats.list_seats, available_only=True),
        "get_my_courses": bind(courses.get_my_courses, "courses"),
        "get_my_attendance": bind(get_attendance),
        "get_my_applications": bind(applications.list_mine),
        "search_policy": search,
    })
