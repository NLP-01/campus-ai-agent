import { useEffect, useState, type ReactNode } from 'react'
import { setUnauthenticatedHandler } from '../api/client'
import { login, logout } from '../api/portal'
import { SessionContext, type SessionStudent } from './session'

// 로그인한 학생을 화면 표시용으로 기억한다. 실제 인증은 서버 세션 쿠키(API_SPEC 2.1)가 맡는다.
const KEY = 'demo_student'

function stored(): SessionStudent | null {
  const raw = sessionStorage.getItem(KEY)
  return raw ? (JSON.parse(raw) as SessionStudent) : null
}

export default function SessionProvider({ children }: { children: ReactNode }) {
  const [student, setStudent] = useState<SessionStudent | null>(stored)

  useEffect(() => {
    setUnauthenticatedHandler(() => {
      sessionStorage.removeItem(KEY)
      setStudent(null)
    })
    return () => setUnauthenticatedHandler(null)
  }, [])

  async function signIn(studentId: number) {
    const { student: signedIn } = await login(studentId)
    sessionStorage.setItem(KEY, JSON.stringify(signedIn))
    setStudent(signedIn)
  }

  async function signOut() {
    await logout()
    sessionStorage.removeItem(KEY)
    setStudent(null)
  }

  return <SessionContext.Provider value={{ student, signIn, signOut }}>{children}</SessionContext.Provider>
}
