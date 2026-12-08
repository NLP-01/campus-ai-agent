// 화면이 쓰는 API 함수. 지금은 목업을 돌려주고, P-01이 끝나면 USE_MOCK을 false로 바꿔 실제 API를 쓴다.
import { apiFetch } from './client'
import * as mock from './mock'
import type { Dashboard, DemoStudentsResponse, LoginResponse, Me } from './types'

const USE_MOCK = true

function mocked<T>(value: T): Promise<T> {
  return Promise.resolve(structuredClone(value))
}

export function listDemoStudents(): Promise<DemoStudentsResponse> {
  return USE_MOCK ? mocked(mock.demoStudents) : apiFetch('/demo/students')
}

export function login(studentId: number): Promise<LoginResponse> {
  if (USE_MOCK) {
    const student = mock.demoStudents.students.find((s) => s.student_id === studentId)
    return mocked({ student: { student_id: studentId, name: student?.name ?? '' } })
  }
  return apiFetch('/demo/login', { method: 'POST', body: JSON.stringify({ student_id: studentId }) })
}

export function logout(): Promise<void> {
  return USE_MOCK ? Promise.resolve() : apiFetch('/demo/logout', { method: 'POST' })
}

export function getMe(): Promise<Me> {
  return USE_MOCK ? mocked(mock.me) : apiFetch('/me')
}

export function getDashboard(): Promise<Dashboard> {
  return USE_MOCK ? mocked(mock.dashboard) : apiFetch('/me/dashboard')
}
