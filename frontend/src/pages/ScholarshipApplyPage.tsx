import { useState } from 'react'
import { getMyApplications, getTerms, listScholarships } from '../api/portal'
import { useApi } from '../api/useApi'
import { APPLICATION_STATUS_LABEL, formatDateTime } from '../components/labels'
import PageShell, { Loading } from '../components/PageShell'
import { useSession } from '../components/session'

// 장학신청: 포털 신청형 장학금 목록과 내 장학 신청 내역(API_SPEC 4장 목록, 4.6). 조회 전용이며
// 신청은 AI 도우미(채팅)에서 승인 카드를 거쳐 한다. 수령 계좌는 하드코딩한 가상 정보다.
const TABS = ['장학 신청', '장학 신청 내역'] as const

export default function ScholarshipApplyPage() {
  const { student } = useSession()
  const { data, error } = useApi(() => Promise.all([listScholarships(), getMyApplications(), getTerms()]))
  const [tab, setTab] = useState<(typeof TABS)[number]>('장학 신청')

  if (!data) return <PageShell title="장학신청"><Loading error={error} /></PageShell>
  const [{ scholarships }, mine, terms] = data
  const portal = scholarships.filter((s) => s.application_method === 'PORTAL'
    && (!terms.next_term_id || s.target_term_id === terms.next_term_id))
  const statusOf = (name: string) => mine.scholarship_applications.find((a) => a.scholarship_name === name
    && a.status !== 'CANCELLED')?.status

  return (
    <PageShell title="장학신청">
      <section className="card">
        <div className="tabs page-tabs" role="tablist">
          {TABS.map((t) => (
            <button key={t} type="button" role="tab" aria-selected={t === tab}
              className={`tab${t === tab ? ' is-active' : ''}`} onClick={() => setTab(t)}>{t}</button>
          ))}
        </div>
        {tab === '장학 신청' ? (
          <div className="apply-layout">
            <div>
              <p className="help">포털에서 신청하는 장학금입니다. 신청은 오른쪽 아래 <strong>AI 도우미</strong>에서 할 수 있습니다.</p>
              <table className="data-table">
                <thead><tr><th>장학금명</th><th>대상 학기</th><th>신청 기간</th><th>신청 상태</th></tr></thead>
                <tbody>
                  {portal.length === 0 && <tr><td colSpan={4} className="empty">신청할 수 있는 장학금이 없습니다.</td></tr>}
                  {portal.map((s) => {
                    const status = statusOf(s.name)
                    return (
                      <tr key={s.scholarship_id}>
                        <td>{s.name}</td>
                        <td>{s.target_term_id}</td>
                        <td>{s.application_start ?? '-'} ~ {s.application_end ?? '-'}</td>
                        <td>{status ? APPLICATION_STATUS_LABEL[status] : '-'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <aside className="account-box">
              <h3>장학금 수령 계좌정보</h3>
              <dl>
                <div><dt>은행명</dt><dd>길동은행</dd></div>
                <div><dt>계좌번호</dt><dd>12345689</dd></div>
                <div><dt>예금주</dt><dd>{student?.name}</dd></div>
              </dl>
            </aside>
          </div>
        ) : (
          <table className="data-table">
            <thead><tr><th>장학금명</th><th>신청일</th><th>신청 상태</th><th>취소 가능</th></tr></thead>
            <tbody>
              {mine.scholarship_applications.length === 0 && <tr><td colSpan={4} className="empty">신청 내역이 없습니다.</td></tr>}
              {mine.scholarship_applications.map((a) => (
                <tr key={a.application_id}>
                  <td>{a.scholarship_name}</td>
                  <td>{formatDateTime(a.applied_at)}</td>
                  <td>{APPLICATION_STATUS_LABEL[a.status]}</td>
                  <td>{a.cancellable ? '가능' : '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </PageShell>
  )
}
