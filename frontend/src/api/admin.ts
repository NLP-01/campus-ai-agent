// Mock 승인 패널이 쓰는 관리 API(API_SPEC 7장). 토큰은 코드에 두지 않고 패널에서 입력받아
// sessionStorage에 둔 뒤 요청마다 X-Admin-Token 헤더로 보낸다.
// 관리 API(P-03)는 이미 있으므로 실제 API를 쓴다. USE_MOCK=true면 백엔드 없이 화면만 확인할 수 있다.
import { ApiError, apiFetch } from './client'
import type {
  AdminApplication, ApplicationStatus, DecideResponse, DemoDateResponse, LibraryDay, OperationMode, ResetResponse,
} from './types'

const USE_MOCK = false
const TOKEN_KEY = 'admin_token'

export const adminToken = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token: string) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

function adminFetch<T>(path: string, init?: RequestInit): Promise<T> {
  return apiFetch<T>(`/admin${path}`, { ...init, headers: { 'X-Admin-Token': adminToken.get() ?? '' } })
}

// ---------------------------------------------------------------- 목업 (실제 API와 같은 모양, 메모리에만 보관)

const SEED_DATE = '2026-11-16'
const seedApplications = (): AdminApplication[] => [
  { application_id: 7, student_id: 1, student_name: '홍길동', type: 'LEAVE', leave_kind: 'GENERAL',
    target_term_id: '2027-1', reason: null, status: 'PENDING', applied_at: '2026-11-16T03:10:00Z',
    decided_at: null, applied_to_status_at: null },
]
const seedDays = (): LibraryDay[] => [{ date: '2026-12-14', mode: 'OPEN_24H', note: '2학기 기말고사 24시간 개방' }]
const mockState = {
  demoDate: SEED_DATE,
  seatCheck: true,
  applications: seedApplications(),
  days: seedDays(),
}

function mocked<T>(value: T): Promise<T> {
  if (adminToken.get() === null) {
    return Promise.reject(new ApiError(403, { code: 'FORBIDDEN', message: '관리자 토큰이 없거나 올바르지 않습니다.' }))
  }
  return Promise.resolve(structuredClone(value))
}

// ---------------------------------------------------------------- API

export function listApplications(status?: ApplicationStatus): Promise<{ applications: AdminApplication[] }> {
  if (USE_MOCK) {
    return mocked({ applications: mockState.applications.filter((a) => !status || a.status === status) })
  }
  return adminFetch(`/applications${status ? `?status=${status}` : ''}`)
}

export function decideApplication(applicationId: number, decision: 'APPROVED' | 'REJECTED'): Promise<DecideResponse> {
  if (USE_MOCK) {
    const app = mockState.applications.find((a) => a.application_id === applicationId)
    if (!app || app.status !== 'PENDING') {
      return Promise.reject(new ApiError(409, { code: 'DRAFT_NOT_PENDING', message: '이미 처리된 신청입니다.' }))
    }
    app.status = decision
    app.decided_at = new Date().toISOString()
    return mocked({ application_id: applicationId, status: decision, decided_at: app.decided_at, transitions: [] })
  }
  return adminFetch(`/applications/${applicationId}/decide`, { method: 'POST', body: JSON.stringify({ decision }) })
}

export function getDemoDate(): Promise<DemoDateResponse> {
  return USE_MOCK ? mocked({ demo_date: mockState.demoDate }) : adminFetch('/demo-date')
}

export function setDemoDate(demoDate: string): Promise<DemoDateResponse> {
  if (USE_MOCK) {
    mockState.demoDate = demoDate
    const transitions = mockState.applications
      .filter((a) => a.status === 'APPROVED' && a.applied_to_status_at === null && demoDate >= '2027-03-02')
      .map((a) => {
        a.applied_to_status_at = new Date().toISOString()
        return { student_id: a.student_id, application_id: a.application_id,
          from: a.type === 'LEAVE' ? 'ENROLLED' as const : 'ON_LEAVE' as const,
          to: a.type === 'LEAVE' ? 'ON_LEAVE' as const : 'ENROLLED' as const }
      })
    return mocked({ demo_date: demoDate, transitions })
  }
  return adminFetch('/demo-date', { method: 'POST', body: JSON.stringify({ demo_date: demoDate }) })
}

export function getSeatHoursCheck(): Promise<{ enabled: boolean }> {
  return USE_MOCK ? mocked({ enabled: mockState.seatCheck }) : adminFetch('/seat-hours-check')
}

export function setSeatHoursCheck(enabled: boolean): Promise<{ enabled: boolean }> {
  if (USE_MOCK) {
    mockState.seatCheck = enabled
    return mocked({ enabled })
  }
  return adminFetch('/seat-hours-check', { method: 'POST', body: JSON.stringify({ enabled }) })
}

export function listLibraryDays(): Promise<{ days: LibraryDay[] }> {
  return USE_MOCK ? mocked({ days: [...mockState.days].sort((a, b) => a.date.localeCompare(b.date)) })
    : adminFetch('/library-days')
}

export function putLibraryDay(date: string, mode: OperationMode, note: string | null): Promise<LibraryDay> {
  if (USE_MOCK) {
    const day = { date, mode, note }
    mockState.days = [...mockState.days.filter((d) => d.date !== date), day]
    return mocked(day)
  }
  return adminFetch(`/library-days/${date}`, { method: 'PUT', body: JSON.stringify({ mode, note }) })
}

export function deleteLibraryDay(date: string): Promise<void> {
  if (USE_MOCK) {
    mockState.days = mockState.days.filter((d) => d.date !== date)
    return mocked(undefined)
  }
  return adminFetch(`/library-days/${date}`, { method: 'DELETE' })
}

export function resetDemo(): Promise<ResetResponse> {
  if (USE_MOCK) {
    Object.assign(mockState, { demoDate: SEED_DATE, seatCheck: true, applications: seedApplications(), days: seedDays() })
    return mocked({ demo_date: SEED_DATE, seat_operation_check: true })
  }
  return adminFetch('/reset', { method: 'POST' })
}
