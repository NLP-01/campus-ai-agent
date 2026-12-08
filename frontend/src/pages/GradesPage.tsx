import { useState } from 'react'
import { getGrades, getTerms } from '../api/portal'
import type { GradeCourse, TermGrades } from '../api/types'
import { useApi } from '../api/useApi'
import PageShell, { Loading, TermSelect } from '../components/PageShell'

// 학기별 성적 조회(API_SPEC 4.3). 전체 학기를 한 번 받아 학기 선택으로 걸러 보여 준다.
export default function GradesPage() {
  const grades = useApi(() => Promise.all([getGrades(), getTerms()]))
  const [picked, setPicked] = useState<string | null>(null)

  if (!grades.data) return <PageShell title="학기별 성적 조회"><Loading error={grades.error} /></PageShell>
  const [{ terms, cumulative }, termList] = grades.data
  const labelOf = (termId: string) => termList.terms.find((t) => t.term_id === termId)?.label ?? termId
  const options = terms.map((t) => ({ term_id: t.term_id, label: labelOf(t.term_id) })).reverse()
  const fallback = terms.some((t) => t.term_id === termList.current_term_id)
    ? termList.current_term_id! : (terms.at(-1)?.term_id ?? '')
  const selected = picked ?? fallback
  const shown = (selected ? terms.filter((t) => t.term_id === selected) : [...terms].reverse())

  return (
    <PageShell title="학기별 성적 조회"
      controls={<TermSelect terms={options} value={selected} onChange={setPicked} allLabel="전체 학기" />}>
      <section className="card summary-card">
        <h2 className="card-title">누적 성적</h2>
        <dl className="summary-list">
          <div><dt>누적 평점</dt><dd>{gpaText(cumulative.gpa)}</dd></div>
          <div><dt>누적 취득학점</dt><dd>{cumulative.earned_credits}</dd></div>
        </dl>
      </section>
      {terms.length === 0 && <section className="card"><p className="empty">성적 기록이 없습니다.</p></section>}
      {shown.map((term) => <TermCard key={term.term_id} term={term} label={labelOf(term.term_id)} />)}
    </PageShell>
  )
}

function gpaText(gpa: number | null): string {
  return gpa === null ? '-' : gpa.toFixed(2)
}

function TermCard({ term, label }: { term: TermGrades; label: string }) {
  return (
    <section className="card">
      <h2 className="card-title">
        {label}
        {term.academic_warning && <span className="badge is-danger">학사경고</span>}
        {term.has_ongoing && <span className="badge">성적 미확정</span>}
      </h2>
      <dl className="summary-list">
        <div><dt>신청학점</dt><dd>{term.attempted_credits}</dd></div>
        <div><dt>취득학점</dt><dd>{term.earned_credits}</dd></div>
        <div><dt>평점</dt><dd>{gpaText(term.gpa)}</dd></div>
        <div><dt>성적 발표일</dt><dd>{term.grade_release_date}</dd></div>
      </dl>
      <table className="data-table">
        <thead><tr><th>교과목명</th><th>학점</th><th>성적</th><th>비고</th></tr></thead>
        <tbody>
          {term.courses.map((course) => (
            <tr key={course.course_id}>
              <td>{course.course_name}</td>
              <td>{course.credits}</td>
              <td>{course.grade_code ?? '-'}</td>
              <td>{remark(course)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

function remark(course: GradeCourse): string {
  const notes = []
  if (course.grade_status === 'ONGOING') notes.push('진행 중')
  if (course.is_retake) notes.push('재수강')
  if (course.gpa_excluded_reason === 'RETAKEN') notes.push('재수강으로 평점 제외')
  if (course.gpa_excluded_reason === 'FORFEITED') notes.push('평점 제외')
  return notes.join(', ') || '-'
}
