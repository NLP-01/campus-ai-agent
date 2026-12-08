// 학생 화면이 쓰는 API 함수(API_SPEC 3·4장). 모두 세션 쿠키로 학생을 정하고, 학생 ID를 따로 보내지 않는다.
import { apiFetch } from './client'
import type {
  AcademicEligibility, AllScholarshipEligibility, AttendanceResponse, CourseRef, Dashboard, DemoStudentsResponse,
  GradesResponse, LoginResponse, Me, MyApplications, RoomRef, RoomSeats, ScholarshipEligibility, ScholarshipSummary,
  TermsResponse,
} from './types'

function query(params: Record<string, string | boolean | undefined>): string {
  const entries = Object.entries(params).filter(([, v]) => v !== undefined && v !== false)
  return entries.length ? `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)]))}` : ''
}

// 3장 데모 인증
export const listDemoStudents = () => apiFetch<DemoStudentsResponse>('/demo/students')
export const login = (studentId: number) =>
  apiFetch<LoginResponse>('/demo/login', { method: 'POST', body: JSON.stringify({ student_id: studentId }) })
export const logout = () => apiFetch<void>('/demo/logout', { method: 'POST' })

// 4장 조회
export const getMe = () => apiFetch<Me>('/me')
export const getTerms = () => apiFetch<TermsResponse>('/terms')
export const getDashboard = () => apiFetch<Dashboard>('/me/dashboard')
export const getGrades = (termId?: string) => apiFetch<GradesResponse>(`/me/grades${query({ term_id: termId })}`)
export const getCourses = (termId?: string) =>
  apiFetch<{ courses: CourseRef[] }>(`/me/courses${query({ term_id: termId })}`)
export const getAttendance = (courseId: number) => apiFetch<AttendanceResponse>(`/me/courses/${courseId}/attendance`)
export const listScholarships = (targetTermId?: string) =>
  apiFetch<{ scholarships: ScholarshipSummary[] }>(`/scholarships${query({ target_term_id: targetTermId })}`)
export const checkScholarship = (scholarshipId: number) =>
  apiFetch<ScholarshipEligibility>(`/scholarships/${scholarshipId}/eligibility`)
export const checkAllScholarships = () => apiFetch<AllScholarshipEligibility>('/me/scholarship-eligibility')
export const checkAcademic = (type: 'LEAVE' | 'RETURN', targetTermId: string) =>
  apiFetch<AcademicEligibility>(`/me/academic-eligibility${query({ type, target_term_id: targetTermId })}`)
export const getMyApplications = () => apiFetch<MyApplications>('/me/applications')
export const listRooms = () => apiFetch<{ rooms: RoomRef[] }>('/study-rooms')
export const getRoomSeats = (roomId: number) => apiFetch<RoomSeats>(`/study-rooms/${roomId}/seats`)
