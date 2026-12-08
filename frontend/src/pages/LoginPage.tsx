import { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { listDemoStudents } from '../api/portal'
import type { DemoStudent } from '../api/types'
import Brand from '../components/Brand'
import { STATUS_LABEL } from '../components/labels'
import { useSession } from '../components/session'

// 데모 학생 선택 화면. 아이디·비밀번호 대신 가상 학생을 골라 로그인한다(API_SPEC 3장).
export default function LoginPage() {
  const { student, signIn } = useSession()
  const navigate = useNavigate()
  const [students, setStudents] = useState<DemoStudent[] | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    listDemoStudents().then((r) => setStudents(r.students), () => setFailed(true))
  }, [])

  if (student) return <Navigate to="/" replace />

  async function choose(studentId: number) {
    await signIn(studentId)
    navigate('/', { replace: true })
  }

  return (
    <div className="login-page">
      <div className="login-center">
        <Brand large />
        <section className="login-card" aria-label="데모 학생 선택">
          <h1 className="login-title">데모 학생 선택</h1>
          <p className="login-help">시연할 가상 학생을 선택하세요.</p>
          {failed && <p className="login-error">학생 목록을 불러오지 못했습니다.</p>}
          {students === null && !failed && <p className="login-help">불러오는 중…</p>}
          <ul className="student-list">
            {students?.map((s) => (
              <li key={s.student_id}>
                <button type="button" className="student-option" onClick={() => choose(s.student_id)}>
                  <span className="student-main">
                    <strong>{s.name}</strong>
                    <span>{s.department} · {STATUS_LABEL[s.academic_status]}</span>
                  </span>
                  <span className="student-scenario">{s.scenario}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      </div>
      <Link to="/admin" className="admin-link">admin</Link>
      <footer className="login-footer">© 가상대학교 학사 행정 AI 에이전트 데모</footer>
    </div>
  )
}
