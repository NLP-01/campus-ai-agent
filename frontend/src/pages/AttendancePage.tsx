import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { getAttendance } from '../api/portal'
import type { AttendanceStatus, CourseRef } from '../api/types'
import { useApi } from '../api/useApi'
import { ATTENDANCE_LABEL } from '../components/labels'
import PageShell, { Loading, TermSelect } from '../components/PageShell'
import { useCourseTerms } from './useCourseTerms'

const STATUSES: AttendanceStatus[] = ['PRESENT', 'LATE', 'ABSENT', 'EXCUSED']

// 출결조회(API_SPEC 4.4). 과목을 펼치면 그 과목의 출결 요약과 수업일별 기록을 불러온다.
export default function AttendancePage() {
  const { data, error } = useCourseTerms()
  const [params] = useSearchParams()
  const [picked, setPicked] = useState<string | null>(params.get('term'))
  const [open, setOpen] = useState<number | null>(Number(params.get('course')) || null)

  if (!data) return <PageShell title="출결조회"><Loading error={error} /></PageShell>
  const selected = picked ?? data.fallback
  const courses = data.courses.filter((c) => c.term_id === selected)

  return (
    <PageShell title="출결조회" controls={<TermSelect terms={data.options} value={selected} onChange={setPicked} />}>
      <section className="card">
        <h2 className="card-title">과목별 출결</h2>
        {courses.length === 0 && <p className="empty">수강한 과목이 없습니다.</p>}
        <ul className="accordion">
          {courses.map((course) => (
            <li key={course.course_id} className={open === course.course_id ? 'is-open' : ''}>
              <button type="button" className="accordion-head" aria-expanded={open === course.course_id}
                onClick={() => setOpen(open === course.course_id ? null : course.course_id)}>
                <span>{course.course_name}</span>
                <span className="accordion-meta">{course.course_code}-{course.section}</span>
              </button>
              {open === course.course_id && <AttendanceDetail course={course} />}
            </li>
          ))}
        </ul>
      </section>
    </PageShell>
  )
}

function AttendanceDetail({ course }: { course: CourseRef }) {
  const { data, error } = useApi(() => getAttendance(course.course_id), course.course_id)
  if (!data) return <div className="accordion-body"><Loading error={error} /></div>

  return (
    <div className="accordion-body">
      <div className="chips">
        {STATUSES.map((status) => (
          <span key={status} className={`chip is-${status.toLowerCase()}`}>{ATTENDANCE_LABEL[status]} {data.summary[status] ?? 0}</span>
        ))}
      </div>
      {data.records.length === 0 ? <p className="empty">출결 기록이 없습니다.</p> : (
        <table className="data-table">
          <thead><tr><th>순번</th><th>수업일</th><th>출결</th></tr></thead>
          <tbody>
            {data.records.map((record, index) => (
              <tr key={`${record.session_date}-${record.session_no}`}>
                <td>{index + 1}</td>
                <td>{record.session_date}</td>
                <td><span className={`status-text is-${record.status.toLowerCase()}`}>{ATTENDANCE_LABEL[record.status]}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="note">{data.note}</p>
    </div>
  )
}
