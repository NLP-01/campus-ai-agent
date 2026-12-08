"""Service contracts for S-01~S-05 (B-04). Types and Protocols only, no implementation.

The reference for the rules below is docs/API_SPEC.md 4.0 (서비스 계약). If this file and 4.0 disagree,
4.0 is updated first. Other sources:
- docs/API_SPEC.md 4장 대응표 — module-level service names (`students.get_profile`, `rules.check_*`, ...)
  and response shapes 4.1~4.7, 6.1; 8장 — error/result codes.
- docs/SPEC.md 6.1 — the 16 GPT tools and their arguments.
- docs/DB_SPEC.md 5장·6.1 — read/write flows (pre-check → approval → commit with re-check).

Common rules (API_SPEC 4.0):
- Every service and judgement function takes `(conn, ctx, ...args)`: `conn` is a `sqlalchemy.Connection`
  (Core, no ORM), `ctx` is a `ServiceContext`. Functions never read the current date or global state;
  everything time- or setting-dependent comes from `ctx`.
- Judgement functions (`rules.check_*`) return `ErrorBody | None` (or a judgement result); "not eligible"
  is a normal result. Read and execution functions raise `ServiceError(ErrorBody)` on failure. The REST
  layer turns the exception into the API_SPEC 2.2 error, the tool layer into `function_call_output` JSON.
- Writes are split into a pre-check (`rules.check_*`) and an execution function named in API_SPEC 4.0.
  The execution function runs inside the caller's transaction: the caller (approval gate) has already
  issued `BEGIN IMMEDIATE` on `conn`, and the execution function never begins, commits or rolls back.
  It re-runs the pre-check on the same `conn`, then changes rows, and raises `ServiceError` on failure.
  Rollback, recording the draft as FAILED and the post-commit re-read (Verify) belong to the caller
  (API_SPEC 4.0·6.1, DB_SPEC 6.1).
- Response types contain only fields shown in the docs. Adding a field starts with a docs update.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Literal, NotRequired, Protocol, TypedDict

from sqlalchemy import Connection

# ====================================================================== errors (API_SPEC 2.2, 8장)


class ErrorCode(StrEnum):
    """Codes shared by GPT tool results (`status`/`code`) and REST errors (API_SPEC 8장, 25개)."""

    UNAUTHENTICATED = "UNAUTHENTICATED"
    NOT_FOUND = "NOT_FOUND"
    INVALID_PARAMETER = "INVALID_PARAMETER"
    INVALID_TOOL_CALL = "INVALID_TOOL_CALL"
    APPLY_NOT_SUPPORTED = "APPLY_NOT_SUPPORTED"
    AMBIGUOUS_ENTITY = "AMBIGUOUS_ENTITY"
    NO_RELEVANT_POLICY = "NO_RELEVANT_POLICY"
    NOT_ELIGIBLE = "NOT_ELIGIBLE"
    OUT_OF_PERIOD = "OUT_OF_PERIOD"
    DUPLICATE_APPLICATION = "DUPLICATE_APPLICATION"
    NOT_CANCELLABLE = "NOT_CANCELLABLE"
    SEAT_TAKEN = "SEAT_TAKEN"
    STUDENT_HAS_SEAT = "STUDENT_HAS_SEAT"
    SEAT_DISABLED = "SEAT_DISABLED"
    NO_ACTIVE_SEAT = "NO_ACTIVE_SEAT"
    ONE_APPROVAL_AT_A_TIME = "ONE_APPROVAL_AT_A_TIME"
    USER_DECLINED = "USER_DECLINED"
    USER_SUPERSEDED = "USER_SUPERSEDED"
    DRAFT_NOT_PENDING = "DRAFT_NOT_PENDING"
    DRAFT_EXPIRED = "DRAFT_EXPIRED"
    VERIFY_FAILED = "VERIFY_FAILED"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_USAGE_LIMIT = "LLM_USAGE_LIMIT"
    TOOL_LOOP_LIMIT = "TOOL_LOOP_LIMIT"
    FORBIDDEN = "FORBIDDEN"


class ErrorBody(TypedDict):
    """API_SPEC 2.2 `error` object."""

    code: ErrorCode
    message: str
    details: NotRequired[dict[str, object]]


class ServiceError(Exception):
    """Raised by read and execution functions on failure (API_SPEC 4.0 오류 처리)."""

    def __init__(self, error: ErrorBody) -> None:
        super().__init__(f"{error['code']}: {error['message']}")
        self.error = error


# ====================================================================== context (API_SPEC 4.0 공통 인자)


@dataclass(frozen=True)
class ServiceContext:
    """Per-request context built by the calling layer (REST or tool), never by a service.

    - `student_id`: from the login session only (API_SPEC 1.3); never from paths, bodies or tool arguments.
    - `demo_date`: the server-injected business date for periods, target terms and grade release
      (constitution V).
    - `now_kst`: server KST time, used only for the reading-room operating-hours check; record timestamps
      stay UTC and do not use it.
    - `seat_operation_check`: the admin setting that turns the closed-day and operating-hours checks on or
      off (API_SPEC 7장 `seat-hours-check`). The caller reads it for every request.
    """

    student_id: int
    demo_date: date
    now_kst: datetime
    seat_operation_check: bool = True


# ====================================================================== shared value types (DB_SPEC 4장 CHECK)

TermId = str  # "YYYY-N", N = 1 | 2 (API_SPEC 2.1)
IsoDate = str  # "YYYY-MM-DD", KST business date
IsoDateTime = str  # ISO 8601 UTC

AcademicStatus = Literal["ENROLLED", "ON_LEAVE", "GRADUATED"]
ApplicationStatus = Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"]
AcademicApplicationType = Literal["LEAVE", "RETURN"]
LeaveKind = Literal["GENERAL", "RE_LEAVE"]
CancelKind = Literal["SCHOLARSHIP", "ACADEMIC"]  # DB_SPEC 5.2·5.3 cancel_application(kind=...)
ApplicationMethod = Literal["AUTO_SELECTION", "PORTAL", "EMAIL", "NOTICE"]
EligibilityStatus = Literal["ELIGIBLE", "NEEDS_VERIFICATION", "PENDING_GRADES", "NOT_ELIGIBLE"]
GradeStatus = Literal["ONGOING", "FINALIZED"]
GradeCode = Literal["A+", "A0", "B+", "B0", "C+", "C0", "D+", "D0", "F", "N/A"]  # "N/A": RETAKEN display (API_SPEC 4.3)
GpaExcludedReason = Literal["RETAKEN", "FORFEITED"]
AttendanceStatus = Literal["PRESENT", "LATE", "ABSENT", "EXCUSED"]
SeatState = Literal["AVAILABLE", "IN_USE", "DISABLED", "MINE"]
OperationMode = Literal["CLOSED", "OPEN", "OPEN_24H"]

# ====================================================================== write results (API_SPEC 4.0, 6.1)

WriteType = Literal["scholarship_application", "academic_application", "application_cancel",
                    "seat_assignment", "seat_release"]
# Applications use their row status; seats use their own values. The draft status (CONFIRMED etc.)
# belongs to the approval gate and is never used here.
WriteStatus = Literal["PENDING", "CANCELLED", "ASSIGNED", "RELEASED"]


class WriteResult(TypedDict):
    """Common result of every execution function (API_SPEC 4.0).

    `id` is the changed row: `application_id` for applications and cancellation, `assignment_id` for seats.
    """

    type: WriteType
    id: int
    status: WriteStatus
    message: str


class SeatAssignmentResult(WriteResult):
    """`seat_assignment` is the only result with extra fields (API_SPEC 4.7·6.1)."""

    room_name: str
    seat_no: str


# ====================================================================== students (API_SPEC 4.1)


class StudentProfile(TypedDict):
    student_id: int
    student_no: str
    name: str
    department: str
    admission_term_id: TermId
    academic_status: AcademicStatus
    leave_semesters_used: int
    demo_date: IsoDate


class StudentsService(Protocol):
    def get_profile(self, conn: Connection, ctx: ServiceContext) -> StudentProfile:
        """`get_my_academic_status` / GET /api/me."""
        ...


# ====================================================================== terms (API_SPEC 4장 표)


class TermSummary(TypedDict):
    """Only the fields shown in API_SPEC 4.2 `current_term`."""

    term_id: TermId
    label: str


class TermsResponse(TypedDict):
    """GET /api/terms (API_SPEC 4장 목록 응답). Current and next term are computed from `ctx.demo_date` (B-05);
    `None` when no such term exists."""

    terms: list[TermSummary]
    current_term_id: TermId | None
    next_term_id: TermId | None


class TermsService(Protocol):
    def list_terms(self, conn: Connection, ctx: ServiceContext) -> TermsResponse:
        """GET /api/terms. No GPT tool. Items use the documented fields (API_SPEC 4.2 `current_term`)."""
        ...


# ====================================================================== S-01: grades (API_SPEC 4.3)


class GradeCourse(TypedDict):
    course_id: int
    course_name: str
    credits: int
    grade_status: GradeStatus
    grade_code: GradeCode | None  # None while ONGOING
    is_retake: bool
    gpa_excluded_reason: GpaExcludedReason | None


class TermGrades(TypedDict):
    term_id: TermId
    courses: list[GradeCourse]
    gpa: float | None  # truncated below the 3rd decimal (grade.json GPA-TRUNCATE); None with no finalized credits
    attempted_credits: int
    earned_credits: int
    has_ongoing: bool
    academic_warning: bool
    grade_release_date: IsoDate


class CumulativeGrades(TypedDict):
    gpa: float | None  # None with no finalized credits
    earned_credits: int


class GradesResponse(TypedDict):
    terms: list[TermGrades]
    cumulative: CumulativeGrades


class GradesService(Protocol):
    def get_grades(self, conn: Connection, ctx: ServiceContext, term_id: TermId | None = None) -> GradesResponse:
        """`get_my_grades(term_id?)` / GET /api/me/grades. `term_id=None` = all terms.

        `pending_grade_code` is never exposed (API_SPEC 4.3).
        """
        ...


# ====================================================================== S-02: courses, attendance (API_SPEC 4.4)


class CourseRef(TypedDict):
    course_id: int
    term_id: TermId  # tells apart the same course taken in different terms (retake)
    course_code: str
    course_name: str
    section: str


class AttendanceRecord(TypedDict):
    session_date: IsoDate
    session_no: int
    status: AttendanceStatus


class AttendanceResponse(TypedDict):
    course: CourseRef
    summary: dict[AttendanceStatus, int]
    records: list[AttendanceRecord]
    note: str  # "기록이 없는 수업일은 결석으로 처리하지 않습니다."


class CoursesService(Protocol):
    def get_my_courses(self, conn: Connection, ctx: ServiceContext,
                       term_id: TermId | None = None) -> list[CourseRef]:
        """`get_my_courses(term_id?)` / GET /api/me/courses. Items use the documented API_SPEC 4.4 `course` fields."""
        ...


class AttendanceService(Protocol):
    def get_attendance(self, conn: Connection, ctx: ServiceContext, course_id: int) -> AttendanceResponse:
        """`get_my_attendance` / GET /api/me/courses/{course_id}/attendance.

        Takes `course_id` only. Resolving a `course_query` alias is the tool layer's job (Entity Resolver,
        API_SPEC 4.0 계층 경계), so services do not depend on the search track. Unrecorded dates are not
        counted as absences. A course the student does not take raises NOT_FOUND (API_SPEC 2.2, 404).
        """
        ...


# ====================================================================== S-03: scholarships (API_SPEC 4.5, 4.5.1)


class Check(TypedDict):
    """One rule check with its source clause (API_SPEC 4.5 `checks[]`, also used by the academic judgement)."""

    rule: str
    required: object
    actual: object
    passed: bool | None  # None while basis grades are not finalized
    source: list[str]


class ScholarshipBasis(TypedDict):
    target_term_id: TermId
    target_semester_no: int
    term_id: TermId | None  # student-specific basis term; None with no basis term (first term after entry)
    finalized: bool
    grade_release_date: IsoDate | None  # None with no basis term
    # present only in the bulk response (4.5.1)
    gpa: NotRequired[float]
    earned_credits: NotRequired[int]
    target_term_status: NotRequired[AcademicStatus]
    income_bracket: NotRequired[str | None]


class ScholarshipEligibility(TypedDict):
    """Single scholarship judgement (API_SPEC 4.5)."""

    scholarship_id: int
    name: str
    rule_id: str
    application_method: ApplicationMethod
    apply_supported: bool
    status: EligibilityStatus
    basis: ScholarshipBasis
    checks: list[Check]
    extra_requirements: list[str]
    notes: list[str]
    selection: NotRequired[list[str]]


class ScholarshipResultItem(TypedDict):
    """One entry of the bulk judgement `results[]` (API_SPEC 4.5.1). No `checks[]` here."""

    scholarship_id: int
    rule_id: str
    name: str
    status: EligibilityStatus
    application_method: ApplicationMethod
    apply_supported: bool
    source: list[str]
    summary: NotRequired[str]
    selection: NotRequired[list[str]]
    extra_requirements: NotRequired[list[str]]
    failed: NotRequired[list[str]]


class AllScholarshipEligibility(TypedDict):
    """Bulk judgement (API_SPEC 4.5.1). `results` sorted ELIGIBLE → NEEDS_VERIFICATION → PENDING_GRADES →
    NOT_ELIGIBLE, `hide_in_summary` scholarships omitted."""

    basis: ScholarshipBasis
    results: list[ScholarshipResultItem]
    apply_candidates: list[int]  # PORTAL + ELIGIBLE scholarship_ids


class ScholarshipSummary(TypedDict):
    """`list_scholarships` item. API_SPEC 4.5: the list includes application_method, apply_supported and the
    application window; identifiers and target term are `scholarships` columns (DB_SPEC 3.2)."""

    scholarship_id: int
    name: str
    target_term_id: TermId
    application_method: ApplicationMethod
    apply_supported: bool
    application_start: IsoDate | None
    application_end: IsoDate | None


class ScholarshipsService(Protocol):
    def list(self, conn: Connection, ctx: ServiceContext,
             target_term_id: TermId | None = None) -> list[ScholarshipSummary]:
        """`list_scholarships` / GET /api/scholarships?target_term_id=."""
        ...

    def apply(self, conn: Connection, ctx: ServiceContext, scholarship_id: int) -> WriteResult:
        """Execution of `apply_scholarship(scholarship_id)`, run only after the approval card [네]. S-03.

        Contract: within the caller's transaction (`conn` is already in `BEGIN IMMEDIATE`; it never begins,
        commits or rolls back) it re-runs the pre-check
        `rules.check_scholarship` (eligibility, application window, duplicate) and raises `ServiceError`
        if it fails; then it inserts `scholarship_applications` as PENDING. Only `application_method ==
        PORTAL` with `apply_supported` is executable; others raise APPLY_NOT_SUPPORTED (DB_SPEC 5.2).
        Returns `type="scholarship_application"`, `status="PENDING"`, `id=application_id`.
        """
        ...


# ====================================================================== judgements: rules (API_SPEC 4.0, 4.5.1)


class AcademicEligibility(TypedDict):
    """API_SPEC 4.5.1 academic example (`GET /api/me/academic-eligibility`)."""

    type: AcademicApplicationType
    leave_kind: NotRequired[LeaveKind]  # LEAVE only; decided by the server (GENERAL / RE_LEAVE)
    target_term_id: TermId
    eligible: bool
    checks: list[Check]


class RulesService(Protocol):
    """Judgement (pre-check) functions. No DB writes. "Not eligible" is a normal result, never an exception.

    Owners (API_SPEC 4.0): scholarship judgements S-03, academic judgements S-04, seat judgements S-05,
    `check_cancel` S-03 for kind=SCHOLARSHIP and S-04 for kind=ACADEMIC.
    """

    def check_scholarship(self, conn: Connection, ctx: ServiceContext,
                          scholarship_id: int) -> ScholarshipEligibility:
        """`check_scholarship_eligibility(scholarship_id)` / GET /api/scholarships/{id}/eligibility. S-03."""
        ...

    def check_all_scholarships(self, conn: Connection, ctx: ServiceContext) -> AllScholarshipEligibility:
        """`check_scholarship_eligibility()` without arguments / GET /api/me/scholarship-eligibility. S-03."""
        ...

    def check_academic(self, conn: Connection, ctx: ServiceContext, type: AcademicApplicationType,
                       target_term_id: TermId) -> AcademicEligibility:
        """`check_academic_application_eligibility(type, target_term_id)`. S-04. Rules: leave.json, return.json."""
        ...

    def check_seat_assign(self, conn: Connection, ctx: ServiceContext, seat_id: int) -> ErrorBody | None:
        """Pre-check for `seats.assign`. None = can assign. S-05.

        Checks (seat.json, DB_SPEC 5.4 step 0·4): user eligible (ENROLLED / ON_LEAVE), and when
        `ctx.seat_operation_check` is on, closed day and operating hours by `ctx.demo_date` /
        `ctx.now_kst` (OUT_OF_PERIOD); seat enabled (SEAT_DISABLED), seat free (SEAT_TAKEN), student has
        no active seat (STUDENT_HAS_SEAT).
        """
        ...

    def check_seat_release(self, conn: Connection, ctx: ServiceContext) -> ErrorBody | None:
        """Pre-check for `seats.release`. None = the student has an active seat, else NO_ACTIVE_SEAT.
        Release is allowed on closed days and outside operating hours (DB_SPEC 5.4 반납). S-05."""
        ...

    def check_cancel(self, conn: Connection, ctx: ServiceContext, kind: CancelKind,
                     application_id: int) -> ErrorBody | None:
        """Pre-check for `applications.cancel`. None = the student's own application in PENDING; not own →
        NOT_FOUND, not PENDING → NOT_CANCELLABLE (DB_SPEC 5.2·5.3, API_SPEC 8장).
        kind=SCHOLARSHIP is implemented by S-03, kind=ACADEMIC by S-04."""
        ...


# ====================================================================== S-04: applications (API_SPEC 4.6)


class ScholarshipApplicationItem(TypedDict):
    application_id: int
    scholarship_name: str
    status: ApplicationStatus
    applied_at: IsoDateTime
    cancellable: bool


class AcademicApplicationItem(TypedDict):
    application_id: int
    type: AcademicApplicationType
    target_term_id: TermId
    leave_kind: LeaveKind | None
    requested_semesters: int
    status: ApplicationStatus
    applied_to_status_at: IsoDateTime | None
    cancellable: bool


class ActiveSeat(TypedDict):
    """Fields shown in API_SPEC 4.2 `active_seat`."""

    room_name: str
    seat_no: str
    assigned_at: IsoDateTime


class MyApplications(TypedDict):
    scholarship_applications: list[ScholarshipApplicationItem]
    academic_applications: list[AcademicApplicationItem]
    active_seat: ActiveSeat | None


# `from` is a Python keyword, so the functional TypedDict syntax keeps the key exactly as the JSON field
# in API_SPEC 7장 `transitions[]` (`{"from": ..., "to": ...}`); read it as `item["from"]`.
TermTransition = TypedDict("TermTransition", {
    "student_id": int,
    "application_id": int,
    "from": AcademicStatus,
    "to": AcademicStatus,
})
"""One applied academic-status change, as in API_SPEC 7장 `transitions[]`. Grade finalization is not listed."""


class ApplicationsService(Protocol):
    def list_mine(self, conn: Connection, ctx: ServiceContext) -> MyApplications:
        """`get_my_applications` / GET /api/me/applications. Includes the active seat."""
        ...

    def apply_academic(self, conn: Connection, ctx: ServiceContext, type: AcademicApplicationType,
                       target_term_id: TermId, reason: str | None = None) -> WriteResult:
        """Execution of `apply_academic_application(type, target_term_id, reason?)` (SPEC 6.1). S-04.

        Contract: within the caller's transaction (`conn` is already in `BEGIN IMMEDIATE`; it never begins,
        commits or rolls back) it re-runs the pre-check
        `rules.check_academic`
        and raises `ServiceError` if it fails; it decides `leave_kind` on the server (ENROLLED → GENERAL,
        ON_LEAVE → RE_LEAVE) and inserts `academic_applications` as PENDING with `requested_semesters = 1`
        (fixed, no argument). The student's academic status does not change here (DB_SPEC 3.2).
        Returns `type="academic_application"`, `status="PENDING"`, `id=application_id`.
        """
        ...

    def cancel(self, conn: Connection, ctx: ServiceContext, kind: CancelKind, application_id: int) -> WriteResult:
        """Execution of `cancel_application(kind, application_id)`. kind=SCHOLARSHIP S-03, kind=ACADEMIC S-04.

        Contract: within the caller's transaction (`conn` is already in `BEGIN IMMEDIATE`; it never begins,
        commits or rolls back) it re-runs the pre-check
        `rules.check_cancel`
        and raises `ServiceError` if it fails; then it sets the application to CANCELLED. Only PENDING is
        cancellable (APPROVED → NOT_CANCELLABLE, DB_SPEC 8장).
        Returns `type="application_cancel"`, `status="CANCELLED"`, `id=application_id`.
        """
        ...

    def apply_term_transitions(self, conn: Connection, demo_date: date) -> list[TermTransition]:
        """Internal function, not a GPT tool or REST endpoint (API_SPEC 4.0 내부 함수). S-04; called by P-03
        when `demo_date` changes (POST /api/admin/demo-date) and right after a Mock approval.

        Applies APPROVED academic applications whose target term has started (status change and leave
        counters) and finalizes grades of terms whose grade release date has passed (DB_SPEC 3.2).
        Idempotent: already-applied applications and finalized grades are skipped.
        It covers every student, so it takes no `ctx` (exception to the `(conn, ctx)` rule). It runs within
        the caller's transaction and never begins, commits or rolls back.
        Returns only the academic-status changes as `TermTransition` (API_SPEC 7장 `transitions[]`).
        """
        ...


# ====================================================================== S-05: seats (API_SPEC 4.7, 6.1)


class RoomRef(TypedDict):
    room_id: int
    name: str
    location: str


class SeatItem(TypedDict):
    seat_id: int
    seat_no: str
    is_window: bool
    has_outlet: bool
    state: SeatState


class SeatCounts(TypedDict):
    total: int
    available: int
    in_use: int
    disabled: int


class OperationStatus(TypedDict):
    date: IsoDate
    mode: OperationMode
    hours: str
    open_now: bool


class RoomSeats(TypedDict):
    room: RoomRef
    seats: list[SeatItem]
    counts: SeatCounts
    operation: OperationStatus


class SeatsService(Protocol):
    def list_rooms(self, conn: Connection, ctx: ServiceContext) -> list[RoomRef]:
        """`list_study_rooms` / GET /api/study-rooms. Items use the documented API_SPEC 4.7 `room` fields."""
        ...

    def list_seats(self, conn: Connection, ctx: ServiceContext, room_id: int, want_window: bool = False,
                   want_outlet: bool = False, available_only: bool = False) -> RoomSeats:
        """`get_available_seats(room_id, want_window?, want_outlet?)` / GET /api/study-rooms/{room_id}/seats.

        The REST layer maps its `window` / `outlet` query parameters to `want_window` / `want_outlet`
        (API_SPEC 4.0 계층 경계). `ctx.student_id` marks the `MINE` state; `operation` uses `ctx.demo_date`
        and `ctx.now_kst` (API_SPEC 4.7).
        """
        ...

    def get_active(self, conn: Connection, ctx: ServiceContext) -> ActiveSeat | None:
        """GET /api/me/seat (also part of `get_my_applications`)."""
        ...

    def assign(self, conn: Connection, ctx: ServiceContext, seat_id: int) -> SeatAssignmentResult:
        """Execution of `assign_seat(seat_id)`. S-05.

        Contract: within the caller's transaction (`conn` is already in `BEGIN IMMEDIATE`; it never begins,
        commits or rolls back) it re-runs the pre-check
        `rules.check_seat_assign` and raises `ServiceError` if it fails; then it inserts `seat_assignments`.
        A partial-unique-index violation (`IntegrityError`) is converted here into `ServiceError(SEAT_TAKEN)`;
        the rollback is still the caller's (DB_SPEC 5.4 step 5·6).
        Returns `type="seat_assignment"`, `status="ASSIGNED"`, `id=assignment_id`, `room_name`, `seat_no`.
        """
        ...

    def release(self, conn: Connection, ctx: ServiceContext) -> WriteResult:
        """Execution of `release_seat()`. S-05.

        Contract: within the caller's transaction (`conn` is already in `BEGIN IMMEDIATE`; it never begins,
        commits or rolls back) it re-runs the pre-check
        `rules.check_seat_release`
        and raises `ServiceError` if it fails; then it sets `released_at`. Allowed on closed days.
        Returns `type="seat_release"`, `status="RELEASED"`, `id=assignment_id`.
        """
        ...


# ====================================================================== index

SERVICE_PROTOCOLS: dict[str, type] = {
    "students": StudentsService,
    "terms": TermsService,
    "grades": GradesService,
    "courses": CoursesService,
    "attendance": AttendanceService,
    "scholarships": ScholarshipsService,
    "rules": RulesService,
    "applications": ApplicationsService,
    "seats": SeatsService,
}
"""Module name (API_SPEC 4장 `<module>.<function>`) → Protocol."""

# Write tool → (pre-check, execution), API_SPEC 4.0 쓰기 함수와 사전 검사 표.
WRITE_OPERATIONS: dict[str, tuple[str, str]] = {
    "apply_scholarship": ("rules.check_scholarship", "scholarships.apply"),
    "apply_academic_application": ("rules.check_academic", "applications.apply_academic"),
    "assign_seat": ("rules.check_seat_assign", "seats.assign"),
    "release_seat": ("rules.check_seat_release", "seats.release"),
    "cancel_application": ("rules.check_cancel", "applications.cancel"),
}
