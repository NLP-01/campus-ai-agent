// API_SPEC 응답 타입. 필드 이름과 모양은 문서와 같게 유지한다(목업도 이 타입을 따른다).

export type AcademicStatus = 'ENROLLED' | 'ON_LEAVE' | 'GRADUATED'

// API_SPEC 3장 GET /api/demo/students
export interface DemoStudent {
  student_id: number
  name: string
  department: string
  academic_status: AcademicStatus
  scenario: string
}

export interface DemoStudentsResponse {
  students: DemoStudent[]
}

// API_SPEC 3장 POST /api/demo/login
export interface LoginResponse {
  student: { student_id: number; name: string }
}

// API_SPEC 4.1 GET /api/me
export interface Me {
  student_id: number
  student_no: string
  name: string
  department: string
  admission_term_id: string
  academic_status: AcademicStatus
  leave_semesters_used: number
  demo_date: string
}

// API_SPEC 4.2 GET /api/me/dashboard
export interface Dashboard {
  student: { name: string; department: string; academic_status: AcademicStatus }
  current_term: { term_id: string; label: string } | null
  courses: { course_id: number; course_name: string; professor_name: string }[]
  last_term_gpa: { term_id: string; gpa: number | null; earned_credits: number } | null
  active_seat: { room_name: string; seat_no: string; assigned_at: string } | null
  pending_applications: number
}

// API_SPEC 7장 Mock 승인·관리 API
export type ApplicationStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED'
export type OperationMode = 'CLOSED' | 'OPEN' | 'OPEN_24H'

export interface AdminApplication {
  application_id: number
  student_id: number
  student_name: string
  type: 'LEAVE' | 'RETURN'
  leave_kind: 'GENERAL' | 'RE_LEAVE' | null
  target_term_id: string
  reason: string | null
  status: ApplicationStatus
  applied_at: string
  decided_at: string | null
  applied_to_status_at: string | null
}

export interface TermTransition {
  student_id: number
  application_id: number
  from: AcademicStatus
  to: AcademicStatus
}

export interface DecideResponse {
  application_id: number
  status: ApplicationStatus
  decided_at: string
  transitions: TermTransition[]
}

export interface DemoDateResponse {
  demo_date: string
  transitions?: TermTransition[]
}

export interface LibraryDay {
  date: string
  mode: OperationMode
  note: string | null
}

export interface ResetResponse {
  demo_date: string
  seat_operation_check: boolean
}

// ---------------------------------------------------------------- API_SPEC 4장 메뉴 조회 (F-02)

export type EligibilityStatus = 'ELIGIBLE' | 'NEEDS_VERIFICATION' | 'PENDING_GRADES' | 'NOT_ELIGIBLE'
export type ApplicationMethod = 'AUTO_SELECTION' | 'PORTAL' | 'EMAIL' | 'NOTICE'
export type AttendanceStatus = 'PRESENT' | 'LATE' | 'ABSENT' | 'EXCUSED'
export type SeatState = 'AVAILABLE' | 'IN_USE' | 'DISABLED' | 'MINE'

export interface TermSummary {
  term_id: string
  label: string
}

export interface TermsResponse {
  terms: TermSummary[]
  current_term_id: string | null
  next_term_id: string | null
}

export interface GradeCourse {
  course_id: number
  course_name: string
  credits: number
  grade_status: 'ONGOING' | 'FINALIZED'
  grade_code: string | null
  is_retake: boolean
  gpa_excluded_reason: 'RETAKEN' | 'FORFEITED' | null
}

export interface TermGrades {
  term_id: string
  courses: GradeCourse[]
  gpa: number | null
  attempted_credits: number
  earned_credits: number
  has_ongoing: boolean
  academic_warning: boolean
  grade_release_date: string
}

export interface GradesResponse {
  terms: TermGrades[]
  cumulative: { gpa: number | null; earned_credits: number }
}

export interface CourseRef {
  course_id: number
  term_id: string
  course_code: string
  course_name: string
  section: string
}

export interface AttendanceResponse {
  course: CourseRef
  summary: Record<AttendanceStatus, number>
  records: { session_date: string; session_no: number; status: AttendanceStatus }[]
  note: string
}

export interface Check {
  rule: string
  required: unknown
  actual: unknown
  passed: boolean | null
  source: string[]
}

export interface ScholarshipBasis {
  target_term_id: string
  target_semester_no: number
  term_id: string | null
  finalized: boolean
  grade_release_date: string | null
  gpa?: number
  earned_credits?: number
  target_term_status?: AcademicStatus
  income_bracket?: string | null
}

export interface ScholarshipEligibility {
  scholarship_id: number
  name: string
  rule_id: string
  application_method: ApplicationMethod
  apply_supported: boolean
  status: EligibilityStatus
  basis: ScholarshipBasis
  checks: Check[]
  extra_requirements: string[]
  notes: string[]
  selection?: string[]
}

export interface ScholarshipResultItem {
  scholarship_id: number
  rule_id: string
  name: string
  status: EligibilityStatus
  application_method: ApplicationMethod
  apply_supported: boolean
  source: string[]
  summary?: string
  selection?: string[]
  extra_requirements?: string[]
  failed?: string[]
}

export interface AllScholarshipEligibility {
  basis: ScholarshipBasis
  results: ScholarshipResultItem[]
  apply_candidates: number[]
}

export interface ScholarshipSummary {
  scholarship_id: number
  name: string
  target_term_id: string
  application_method: ApplicationMethod
  apply_supported: boolean
  application_start: string | null
  application_end: string | null
}

export interface AcademicEligibility {
  type: 'LEAVE' | 'RETURN'
  leave_kind?: 'GENERAL' | 'RE_LEAVE'
  target_term_id: string
  eligible: boolean
  checks: Check[]
}

export interface ActiveSeat {
  room_name: string
  seat_no: string
  assigned_at: string
}

export interface MyApplications {
  scholarship_applications: {
    application_id: number
    scholarship_name: string
    status: ApplicationStatus
    applied_at: string
    cancellable: boolean
  }[]
  academic_applications: {
    application_id: number
    type: 'LEAVE' | 'RETURN'
    target_term_id: string
    leave_kind: 'GENERAL' | 'RE_LEAVE' | null
    requested_semesters: number | null
    status: ApplicationStatus
    applied_to_status_at: string | null
    cancellable: boolean
  }[]
  active_seat: ActiveSeat | null
}

// ---------------------------------------------------------------- API_SPEC 5~6장 채팅·승인 카드 (F-03)

export type DraftStatus = 'PREPARED' | 'CONFIRMED' | 'CANCELLED' | 'EXPIRED' | 'FAILED' | 'SUPERSEDED'

export interface ApprovalCard {
  action_id: string
  action_type: string
  title: string
  question: string
  fields: { label: string; value: string }[]
  warning: string | null
  status: DraftStatus
  expires_at: string
}

export type ChatMessage =
  | { type: 'user'; role: 'user'; text: string }
  | { type: 'text'; role: 'assistant'; text: string }
  | { type: 'tool_activity'; tool: string; label: string }
  | { type: 'approval_card'; card: ApprovalCard }
  | { type: 'notice'; text: string }

export interface ChatResponse {
  conversation_id: string
  messages: ChatMessage[]
  awaiting_approval: boolean
}

export interface ActionResult {
  action_id: string
  status: DraftStatus
  result?: Record<string, unknown> & { message?: string }
  error_code?: string
}

// 6.1 confirm/decline: 채팅 응답 + 처리한 초안 + 다시 불러올 화면 데이터
export interface DecisionResponse extends ChatResponse {
  action: ActionResult
  invalidate: string[]
}

export interface RoomRef {
  room_id: number
  name: string
  location: string
}

export interface RoomSeats {
  room: RoomRef
  seats: { seat_id: number; seat_no: string; is_window: boolean; has_outlet: boolean; state: SeatState }[]
  counts: { total: number; available: number; in_use: number; disabled: number }
  operation: { date: string; mode: OperationMode; hours: string; open_now: boolean }
}
