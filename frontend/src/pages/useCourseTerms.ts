import { getCourses, getTerms } from '../api/portal'
import type { CourseRef, TermSummary } from '../api/types'
import { useApi } from '../api/useApi'

// 내 강의·출결조회 화면 공통: 수강한 과목 전체와, 수강 기록이 있는 학기만 고른 학기 목록(최근 학기 먼저).
export function useCourseTerms() {
  const state = useApi(() => Promise.all([getCourses(), getTerms()]))
  if (!state.data) return { ...state, data: null }
  const [{ courses }, terms] = state.data
  const taken = new Set(courses.map((c) => c.term_id))
  const options: TermSummary[] = terms.terms.filter((t) => taken.has(t.term_id)).reverse()
  const fallback = terms.current_term_id && taken.has(terms.current_term_id)
    ? terms.current_term_id : (options[0]?.term_id ?? '')
  return { ...state, data: { courses, options, fallback } as { courses: CourseRef[]; options: TermSummary[]; fallback: string } }
}
