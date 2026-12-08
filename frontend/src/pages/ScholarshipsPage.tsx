import { Fragment, useState } from 'react'
import { checkAllScholarships, checkScholarship } from '../api/portal'
import type { ScholarshipBasis, ScholarshipResultItem } from '../api/types'
import { useApi } from '../api/useApi'
import CheckTable from '../components/CheckTable'
import { ELIGIBILITY_LABEL, METHOD_LABEL } from '../components/labels'
import PageShell, { Loading } from '../components/PageShell'

// 장학조회: 다음 대상 학기 장학금에 대한 내 자격 판정(API_SPEC 4.5.1). 행을 펼치면 단건 판정(4.5)의
// 검사 항목과 근거 조항을 보여 준다. 에이전트의 장학 답변을 화면에서 확인하는 용도다.
export default function ScholarshipsPage() {
  const { data, error } = useApi(checkAllScholarships)
  const [open, setOpen] = useState<number | null>(null)

  if (!data) return <PageShell title="장학조회"><Loading error={error} /></PageShell>

  return (
    <PageShell title="장학조회">
      <BasisCard basis={data.basis} />
      <section className="card">
        <h2 className="card-title">장학금 자격 판정 <span className="card-sub">· {data.basis.target_term_id} 대상</span></h2>
        <p className="help">행을 누르면 검사 항목과 근거 조항을 볼 수 있습니다. 장학 신청은 AI 도우미에서 할 수 있습니다.</p>
        <table className="data-table">
          <thead><tr><th>장학금</th><th>판정</th><th>신청 방법</th><th>내용</th></tr></thead>
          <tbody>
            {data.results.map((item) => (
              <Fragment key={item.scholarship_id}>
                <tr className="clickable" aria-expanded={open === item.scholarship_id}
                  onClick={() => setOpen(open === item.scholarship_id ? null : item.scholarship_id)}>
                  <td>{item.name}</td>
                  <td><span className={`badge is-${item.status.toLowerCase()}`}>{ELIGIBILITY_LABEL[item.status]}</span></td>
                  <td>{METHOD_LABEL[item.application_method]}</td>
                  <td>{describe(item)}</td>
                </tr>
                {open === item.scholarship_id && (
                  <tr className="detail-row"><td colSpan={4}><ScholarshipDetail scholarshipId={item.scholarship_id} /></td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </section>
    </PageShell>
  )
}

function describe(item: ScholarshipResultItem): string {
  return [item.summary, ...(item.failed ?? []), ...(item.extra_requirements ?? []).map((r) => `증빙: ${r}`)]
    .filter(Boolean).join(' / ') || '-'
}

function BasisCard({ basis }: { basis: ScholarshipBasis }) {
  return (
    <section className="card summary-card">
      <h2 className="card-title">판정 기준</h2>
      <dl className="summary-list">
        <div><dt>대상 학기</dt><dd>{basis.target_term_id} ({basis.target_semester_no}학기차)</dd></div>
        <div><dt>기준 학기</dt><dd>{basis.term_id ?? '없음(입학 첫 학기)'}</dd></div>
        <div><dt>기준 학기 성적</dt><dd>{basis.term_id ? (basis.finalized ? '확정' : `미확정(발표일 ${basis.grade_release_date})`) : '-'}</dd></div>
        {basis.gpa !== undefined && <div><dt>기준 학기 평점</dt><dd>{basis.gpa}</dd></div>}
        {basis.earned_credits !== undefined && <div><dt>기준 학기 취득학점</dt><dd>{basis.earned_credits}</dd></div>}
      </dl>
    </section>
  )
}

function ScholarshipDetail({ scholarshipId }: { scholarshipId: number }) {
  const { data, error } = useApi(() => checkScholarship(scholarshipId), scholarshipId)
  if (!data) return <Loading error={error} />
  return (
    <div className="detail">
      <CheckTable checks={data.checks} />
      {[...data.extra_requirements.map((r) => `추가 증빙: ${r}`), ...(data.selection ?? []).map((s) => `선발: ${s}`), ...data.notes]
        .map((line) => <p key={line} className="note">{line}</p>)}
    </div>
  )
}
