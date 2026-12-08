import type {
  AcademicStatus, ApplicationMethod, ApplicationStatus, AttendanceStatus, EligibilityStatus, OperationMode,
} from '../api/types'

export const STATUS_LABEL: Record<AcademicStatus, string> = {
  ENROLLED: '재학',
  ON_LEAVE: '휴학',
  GRADUATED: '졸업',
}

export const ELIGIBILITY_LABEL: Record<EligibilityStatus, string> = {
  ELIGIBLE: '자격 충족',
  NEEDS_VERIFICATION: '증빙 필요',
  PENDING_GRADES: '성적 확정 후 판정',
  NOT_ELIGIBLE: '자격 미충족',
}

export const METHOD_LABEL: Record<ApplicationMethod, string> = {
  AUTO_SELECTION: '신청 없이 선발',
  PORTAL: '포털 신청',
  EMAIL: '이메일 신청',
  NOTICE: '모집 공지 후 선발',
}

export const APPLICATION_STATUS_LABEL: Record<ApplicationStatus, string> = {
  PENDING: '처리 대기',
  APPROVED: '승인',
  REJECTED: '반려',
  CANCELLED: '취소',
}

export const ATTENDANCE_LABEL: Record<AttendanceStatus, string> = {
  PRESENT: '출석',
  LATE: '지각',
  ABSENT: '결석',
  EXCUSED: '공결',
}

export const OPERATION_LABEL: Record<OperationMode, string> = {
  CLOSED: '휴관',
  OPEN: '운영',
  OPEN_24H: '24시간 개방',
}

export const LEAVE_KIND_LABEL = { GENERAL: '일반휴학', RE_LEAVE: '재휴학' } as const

export function formatDateTime(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString('ko-KR', { dateStyle: 'medium', timeStyle: 'short' }) : '-'
}

// 판정 근거의 required/actual 값은 숫자·문자열·목록 등 여러 모양이라 글자로 바꿔 보여 준다.
export function formatValue(value: unknown): string {
  if (value === null || value === undefined) return '-'
  if (Array.isArray(value)) return value.map(formatValue).join(', ')
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
