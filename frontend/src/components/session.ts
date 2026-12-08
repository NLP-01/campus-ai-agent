import { createContext, useContext } from 'react'

export interface SessionStudent {
  student_id: number
  name: string
}

export interface Session {
  student: SessionStudent | null
  signIn: (studentId: number) => Promise<void>
  signOut: () => Promise<void>
}

export const SessionContext = createContext<Session | null>(null)

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('useSession must be used inside SessionProvider')
  return session
}
