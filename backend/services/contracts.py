"""Service contracts for S-01~S-05 (B-04). Types and Protocols only, no implementation.

Sources (names and shapes are taken from these, nothing else):
- docs/API_SPEC.md 4장 대응표 — module-level service names (`students.get_profile`, `rules.check_*`, ...)
  and response shapes 4.1~4.7; 8장 — error/result codes.
- docs/SPEC.md 6.1 — the 16 GPT tools and their arguments.
- docs/DB_SPEC.md 5장 — read/write flows (pre-check → approval → commit with re-check).

Write operations are split into two documented names:
- pre-check  = the `rules.check_*` judgement functions (no DB writes);
- execution  = the service function named after the write tool's module entry
  (`scholarships.apply`, `applications.apply_academic`, `applications.cancel`, `seats.assign`, `seats.release`).
  The execution function re-runs the pre-check inside its own transaction (DB_SPEC 6.1, API_SPEC 6.1).

Student identity always comes from the session (API_SPEC 1.3), so every student-facing function
takes `student_id` as its first argument and never trusts a student id from GPT tool arguments.

TODO(B-04) markers flag places the documents leave open; see the B-04 completion report.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Literal, NotRequired, Protocol, TypedDict

# ====================================================================== error codes (API_SPEC 8장)


class ErrorCode(StrEnum):
    """Codes shared by GPT tool results (`status`/`code`) and REST errors (API_SPEC 8장, 24개)."""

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
    # TODO(B-04): API_SPEC 2.2 uses `FORBIDDEN` (403) but 8장 does not list it; not added.


class ErrorBody(TypedDict):
    """API_SPEC 2.2 `error` object."""

    code: ErrorCode
    message: str
    details: NotRequired[dict[str, object]]


# TODO(B-04): docs do not say whether services raise or return ErrorBody on failure; left to S-01~05.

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

# ====================================================================== S-04 (profile part): students (API_SPEC 4.1)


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
    def get_profile(self, student_id: int) -> StudentProfile:
        """`get_my_academic_status` / GET /api/me."""
        ...


# ====================================================================== terms (API_SPEC 4장 표)


class TermSummary(TypedDict):
    """Only the fields shown in API_SPEC 4.2 `current_term`."""

    term_id: TermId
    label: str


class TermsService(Protocol):
    def list_terms(self) -> list[TermSummary]:
        """GET /api/terms. No GPT tool.

        TODO(B-04): API_SPEC has no response example for /api/terms; fields beyond 4.2 `current_term`
        (start/end dates, apply window, quarter line, grade release date) are not fixed.
        """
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
    gpa: float  # truncated below the 3rd decimal (grade.json GPA-TRUNCATE)
    attempted_credits: int
    earned_credits: int
    has_ongoing: bool
    academic_warning: bool
    grade_release_date: IsoDate


class CumulativeGrades(TypedDict):
    gpa: float
    earned_credits: int


class GradesResponse(TypedDict):
    terms: list[TermGrades]
    cumulative: CumulativeGrades


class GradesService(Protocol):
    def get_grades(self, student_id: int, term_id: TermId | None = None) -> GradesResponse:
        """`get_my_grades(term_id?)` / GET /api/me/grades. `term_id=None` = all terms.

        `pending_grade_code` is never exposed (API_SPEC 4.3).
        """
        ...


# ====================================================================== S-02: courses, attendance (API_SPEC 4.4)


class CourseRef(TypedDict):
    course_id: int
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
    def get_my_courses(self, student_id: int, term_id: TermId | None = None) -> list[CourseRef]:
        """`get_my_courses(term_id?)` / GET /api/me/courses.

        TODO(B-04): no response example in API_SPEC; item fields reuse 4.4 `course`, and 4.2 dashboard
        also shows `professor_name`. Exact item shape is not fixed.
        """
        ...


class AttendanceService(Protocol):
    def get_attendance(self, student_id: int, course_id: int) -> AttendanceResponse:
        """`get_my_attendance(course_query?, course_id?)` / GET /api/me/courses/{course_id}/attendance.

        Unrecorded dates are not counted as absences. A course the student does not take is NOT_FOUND
        (API_SPEC 2.2, 404).
        TODO(B-04): resolving `course_query` (alias such as "AI개론") to `course_id` is the Entity Resolver's
        job on the chat path (N-04, API_SPEC 4.4); where that call sits (tool layer vs this service) is open.
        """
        ...


# ====================================================================== S-03: scholarships (API_SPEC 4.5, 4.5.1)


class Check(TypedDict):
    """One rule check with its source clause (API_SPEC 4.5 `checks[]`, also used by 4.5.1 academic)."""

    rule: str
    required: object
    actual: object
    passed: bool | None  # None while basis grades are not finalized
    source: list[str]


class ScholarshipBasis(TypedDict):
    target_term_id: TermId
    target_semester_no: int
    term_id: TermId  # student-specific basis term
    finalized: bool
    grade_release_date: IsoDate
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
    """`list_scholarships` item. API_SPEC 4.5 says the list includes application_method, apply_supported
    and the application window; the remaining fields are columns of the `scholarships` table (DB_SPEC 3.2).

    TODO(B-04): no list response example; whether `basis_term_id` / `rule_id` are exposed is not fixed.
    """

    scholarship_id: int
    name: str
    target_term_id: TermId
    application_method: ApplicationMethod
    apply_supported: bool
    application_start: IsoDate | None
    application_end: IsoDate | None


class ScholarshipApplicationResult(TypedDict):
    """Result of `scholarships.apply` (a `scholarship_applications` row in PENDING, DB_SPEC 5.2 step 4).

    TODO(B-04): API_SPEC 6.1 shows the action `result` shape only for seats (`type`, `id`, ...); the `type`
    value and extra fields for scholarship applications are not fixed.
    """

    type: str
    id: int  # application_id
    status: ApplicationStatus


class ScholarshipsService(Protocol):
    def list(self, target_term_id: TermId | None = None) -> list[ScholarshipSummary]:
        """`list_scholarships` / GET /api/scholarships?target_term_id=."""
        ...

    def apply(self, student_id: int, scholarship_id: int) -> ScholarshipApplicationResult:
        """Execution of `apply_scholarship(scholarship_id)`. Called only after the approval card [네].

        Contract: inside one `BEGIN IMMEDIATE` transaction it re-runs the pre-check
        `rules.check_scholarship(student_id, scholarship_id)` (eligibility, window, duplicate), then inserts
        `scholarship_applications` as PENDING. Only `application_method == PORTAL` with `apply_supported`
        is executable; others are APPLY_NOT_SUPPORTED (DB_SPEC 5.2). PENDING_GRADES never reaches here.
        """
        ...


# ====================================================================== S-03 / S-04 / S-05 judgements: rules


class AcademicEligibility(TypedDict):
    """API_SPEC 4.5.1 academic example (`GET /api/me/academic-eligibility`)."""

    type: AcademicApplicationType
    leave_kind: NotRequired[LeaveKind]  # LEAVE only; decided by the server (GENERAL / RE_LEAVE)
    target_term_id: TermId
    eligible: bool
    checks: list[Check]


class RulesService(Protocol):
    """Judgement (pre-check) functions. No DB writes.

    Boundary: the scholarship and academic judgements are implemented by S-03 (scholarship) and S-04
    (leave/return); the seat judgements by S-05 and `check_cancel` by whoever owns cancellation.
    TODO(B-04): docs do not say how `demo_date` and the DB session reach these functions
    (argument, context object or module state).
    """

    def check_scholarship(self, student_id: int, scholarship_id: int) -> ScholarshipEligibility:
        """`check_scholarship_eligibility(scholarship_id)` / GET /api/scholarships/{id}/eligibility. S-03."""
        ...

    def check_all_scholarships(self, student_id: int) -> AllScholarshipEligibility:
        """`check_scholarship_eligibility()` without arguments / GET /api/me/scholarship-eligibility. S-03."""
        ...

    def check_academic(self, student_id: int, type: AcademicApplicationType,
                       target_term_id: TermId) -> AcademicEligibility:
        """`check_academic_application_eligibility(type, target_term_id)`. S-04. Rules: leave.json, return.json."""
        ...

    def check_seat_assign(self, student_id: int, seat_id: int) -> ErrorBody | None:
        """Pre-check for `seats.assign`. None = can assign. S-05.

        Checks (seat.json, DB_SPEC 5.4 step 0·4): user eligible (ENROLLED/ON_LEAVE), operation day/hours
        (OUT_OF_PERIOD), seat enabled (SEAT_DISABLED), seat free (SEAT_TAKEN), student has no active seat
        (STUDENT_HAS_SEAT).
        TODO(B-04): name added by B-04 decision, not in API_SPEC 4장 — needs a docs update.
        TODO(B-04): return shape (ErrorBody | None) is not documented.
        """
        ...

    def check_seat_release(self, student_id: int) -> ErrorBody | None:
        """Pre-check for `seats.release`. None = has an active seat (else NO_ACTIVE_SEAT). Always allowed on
        closed days (DB_SPEC 5.4 반납). S-05.

        TODO(B-04): name added by B-04 decision, not in API_SPEC 4장 — needs a docs update.
        """
        ...

    def check_cancel(self, student_id: int, kind: CancelKind, application_id: int) -> ErrorBody | None:
        """Pre-check for `applications.cancel`. None = own application in PENDING; not own → NOT_FOUND,
        not PENDING → NOT_CANCELLABLE (DB_SPEC 5.2·5.3, API_SPEC 8장).

        TODO(B-04): name added by B-04 decision, not in API_SPEC 4장 — needs a docs update.
        """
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


class AcademicApplicationResult(TypedDict):
    """Result of `applications.apply_academic` (an `academic_applications` row in PENDING).

    TODO(B-04): `type` value and extra fields of the action result are not fixed (API_SPEC 6.1 shows seats only).
    """

    type: str
    id: int  # application_id
    status: ApplicationStatus
    leave_kind: NotRequired[LeaveKind]


class CancelResult(TypedDict):
    """Result of `applications.cancel` (status becomes CANCELLED).

    TODO(B-04): `type` value and extra fields of the action result are not fixed.
    """

    type: str
    id: int  # application_id
    status: ApplicationStatus


class ApplicationsService(Protocol):
    def list_mine(self, student_id: int) -> MyApplications:
        """`get_my_applications` / GET /api/me/applications. Includes the active seat."""
        ...

    def apply_academic(self, student_id: int, type: AcademicApplicationType, target_term_id: TermId,
                       reason: str | None = None) -> AcademicApplicationResult:
        """Execution of `apply_academic_application(type, target_term_id, reason?)` (SPEC 6.1).

        Contract: inside one `BEGIN IMMEDIATE` transaction it re-runs the pre-check
        `rules.check_academic(student_id, type, target_term_id)`, decides `leave_kind` on the server
        (ENROLLED → GENERAL, ON_LEAVE → RE_LEAVE), and inserts `academic_applications` as PENDING with
        `requested_semesters = 1` (fixed; there is no semesters argument). The student's academic status
        does not change here (DB_SPEC 3.2).
        """
        ...

    def cancel(self, student_id: int, kind: CancelKind, application_id: int) -> CancelResult:
        """Execution of `cancel_application(kind, application_id)`.

        Contract: inside one `BEGIN IMMEDIATE` transaction it re-runs the pre-check
        `rules.check_cancel(student_id, kind, application_id)`, then sets the application to CANCELLED.
        Only PENDING is cancellable; APPROVED → NOT_CANCELLABLE (DB_SPEC 8장).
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


class SeatAssignmentResult(TypedDict):
    """API_SPEC 6.1 action `result` for ASSIGN_SEAT."""

    type: Literal["seat_assignment"]
    id: int  # assignment_id
    room_name: str
    seat_no: str


class SeatReleaseResult(TypedDict):
    """Result of `seats.release` (`released_at` set).

    TODO(B-04): API_SPEC 6.1 shows only the ASSIGN_SEAT result; the RELEASE_SEAT `type` value is not fixed.
    """

    type: str
    id: int  # assignment_id
    room_name: str
    seat_no: str


class SeatsService(Protocol):
    def list_rooms(self) -> list[RoomRef]:
        """`list_study_rooms` / GET /api/study-rooms.

        TODO(B-04): no response example; SPEC 6.1 says "열람실 목록·현황" but status fields are not fixed.
        """
        ...

    def list_seats(self, student_id: int, room_id: int, want_window: bool = False, want_outlet: bool = False,
                   available_only: bool = False) -> RoomSeats:
        """`get_available_seats(room_id, want_window?, want_outlet?)` /
        GET /api/study-rooms/{room_id}/seats?window=&outlet=&available_only=.

        `student_id` is needed for the `MINE` seat state (API_SPEC 4.7).
        TODO(B-04): REST uses `window`/`outlet`, the tool uses `want_window`/`want_outlet`; the tool names are used.
        """
        ...

    def get_active(self, student_id: int) -> ActiveSeat | None:
        """GET /api/me/seat (also part of `get_my_applications`)."""
        ...

    def assign(self, student_id: int, seat_id: int) -> SeatAssignmentResult:
        """Execution of `assign_seat(seat_id)`.

        Contract: inside one `BEGIN IMMEDIATE` transaction it re-runs the pre-check
        `rules.check_seat_assign(student_id, seat_id)` (disabled / taken / student already has a seat /
        operation day and hours), then inserts `seat_assignments`. A unique-index violation is SEAT_TAKEN
        (DB_SPEC 5.4 step 5·6).
        """
        ...

    def release(self, student_id: int) -> SeatReleaseResult:
        """Execution of `release_seat()`.

        Contract: inside one `BEGIN IMMEDIATE` transaction it re-runs the pre-check
        `rules.check_seat_release(student_id)` (NO_ACTIVE_SEAT), then sets `released_at`. Allowed on closed days.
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

# Write tool → (pre-check, execution) using documented names only.
WRITE_OPERATIONS: dict[str, tuple[str, str]] = {
    "apply_scholarship": ("rules.check_scholarship", "scholarships.apply"),
    "apply_academic_application": ("rules.check_academic", "applications.apply_academic"),
    "assign_seat": ("rules.check_seat_assign", "seats.assign"),
    "release_seat": ("rules.check_seat_release", "seats.release"),
    "cancel_application": ("rules.check_cancel", "applications.cancel"),
}
