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
