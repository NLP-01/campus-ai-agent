import { useState } from 'react'
import { Link } from 'react-router-dom'
import PageShell, { Loading, TermSelect } from '../components/PageShell'
import { useCourseTerms } from './useCourseTerms'

// 내 강의 조회(API_SPEC 4장 GET /api/me/courses). 교수명·학점은 표시하지 않는다.
export default function CoursesPage() {
  const { data, error } = useCourseTerms()
  const [picked, setPicked] = useState<string | null>(null)

  if (!data) return <PageShell title="내 강의 조회"><Loading error={error} /></PageShell>
  const selected = picked ?? data.fallback
  const courses = data.courses.filter((c) => c.term_id === selected)

  return (
    <PageShell title="내 강의 조회" controls={<TermSelect terms={data.options} value={selected} onChange={setPicked} />}>
      <section className="card">
        <h2 className="card-title">수강 과목 <span className="card-sub">· 총 {courses.length}과목</span></h2>
        {courses.length === 0 ? <p className="empty">수강한 과목이 없습니다.</p> : (
          <table className="data-table">
            <thead><tr><th>교과목명</th><th>학수번호</th><th>분반</th><th>출결</th></tr></thead>
            <tbody>
              {courses.map((course) => (
                <tr key={course.course_id}>
                  <td>{course.course_name}</td>
                  <td>{course.course_code}</td>
                  <td>{course.section}</td>
                  <td><Link className="text-link" to={`/attendance?term=${course.term_id}&course=${course.course_id}`}>출결조회</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </PageShell>
  )
}
