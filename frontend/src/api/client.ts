// API_SPEC 2.2 에러 형식: { "error": { "code", "message", "details" } }
export interface ApiErrorBody {
  code: string
  message: string
  details?: Record<string, unknown>
}

export class ApiError extends Error {
  readonly status: number
  readonly body: ApiErrorBody

  constructor(status: number, body: ApiErrorBody) {
    super(body.message)
    this.status = status
    this.body = body
  }
}

// 서버 세션이 끝났을 때(401, 서버 재시작 등) 화면의 로그인 상태도 지우도록 SessionProvider가 등록한다.
let onUnauthenticated: (() => void) | null = null
export function setUnauthenticatedHandler(handler: (() => void) | null) {
  onUnauthenticated = handler
}

// 개발 중에는 Vite가 /api를 FastAPI(localhost:8000)로 프록시한다(API_SPEC 10장).
export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    credentials: 'same-origin',
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (response.status === 204) return undefined as T
  const data = await response.json()
  if (response.status === 401 && !path.startsWith('/admin')) onUnauthenticated?.()
  if (!response.ok) throw new ApiError(response.status, data.error)
  return data as T
}
