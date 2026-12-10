import { checkAcademic, getMe, getMyApplications, getTerms } from '../api/portal'
import type { MyApplications } from '../api/types'
import { useApi } from '../api/useApi'
import CheckTable from '../components/CheckTable'
import { APPLICATION_STATUS_LABEL, LEAVE_KIND_LABEL, STATUS_LABEL, formatDateTime } from '../components/labels'
import PageShell, { Loading } from '../components/PageShell'

// 휴학 신청 / 복학 신청 화면(API_SPEC 4.5.1 academic-eligibility, 4.6). 조회 전용: 다음 학기 기준 자격 판정과
// 내 신청 이력·진행 단계(신청 → 승인 → 학적 반영)를 보여 준다. 신청은 AI 도우미에서 한다.
type Kind = 'LEAVE' | 'RETURN'
const TITLE: Record<Kind, string> = { LEAVE: '휴학 신청', RETURN: '복학 신청' }

export default function AcademicPage({ type }: { type: Kind }) {
  const { data, error } = useApi(async () => {
    const [me, terms, mine] = await Promise.all([getMe(), getTerms(), getMyApplications()])
    const eligibility = terms.next_term_id ? await checkAcademic(type, terms.next_term_id) : null
    return { me, terms, mine, eligibility }
  }, type)

  if (!data) return <PageShell title={TITLE[type]}><Loading error={error} /></PageShell>
  const { me, terms, mine, eligibility } = data
  const nextLabel = terms.terms.find((t) => t.term_id === terms.next_term_id)?.label

  return (
    <PageShell title={TITLE[type]}>
      <section className="card summary-card">
        <h2 className="card-title">학적 정보</h2>
        <dl className="summary-list">
          <div><dt>학번</dt><dd>{me.student_no}</dd></div>
          <div><dt>학적 상태</dt><dd>{STATUS_LABEL[me.academic_status]}</dd></div>
          <div><dt>누적 휴학 학기</dt><dd>{me.leave_semesters_used}</dd></div>
          <div><dt>기준일</dt><dd>{me.demo_date}</dd></div>
        </dl>
      </section>

      <section className="card">
        <h2 className="card-title">
          {TITLE[type]} 자격 {nextLabel && <span className="card-sub">· {nextLabel} 대상</span>}
        </h2>
        {!eligibility ? <p className="empty">신청 대상이 되는 다음 학기가 없습니다.</p> : (
          <>
            <p className={`verdict ${eligibility.eligible ? 'is-ok' : 'is-no'}`}>
              {eligibility.eligible ? '신청할 수 있습니다' : '지금은 신청할 수 없습니다'}
              {eligibility.leave_kind && ` · ${LEAVE_KIND_LABEL[eligibility.leave_kind]}`}
            </p>
            <CheckTable checks={eligibility.checks} />
            <p className="help">신청은 오른쪽 아래 <strong>AI 도우미</strong>에서 할 수 있습니다.</p>
          </>
        )}
      </section>

      <History items={mine.academic_applications.filter((a) => a.type === type)} title={`${TITLE[type]} 내역`} />
    </PageShell>
  )
}

const STEPS = ['신청', '승인', '학적 반영'] as const

function History({ items, title }: { items: MyApplications['academic_applications']; title: string }) {
  return (
    <section className="card">
      <h2 className="card-title">{title}</h2>
      {items.length === 0 ? <p className="empty">신청 내역이 없습니다.</p> : (
        <ul className="history">
          {items.map((a) => {
            const reached = a.status === 'PENDING' ? 1 : a.status === 'APPROVED' ? (a.applied_to_status_at ? 3 : 2) : 1
            const stopped = a.status === 'REJECTED' || a.status === 'CANCELLED'
            return (
              <li key={a.application_id}>
                <div className="history-head">
                  <strong>{a.target_term_id} {a.leave_kind ? LEAVE_KIND_LABEL[a.leave_kind] : '복학'}</strong>
                  <span className={`badge is-${a.status.toLowerCase()}`}>{APPLICATION_STATUS_LABEL[a.status]}</span>
                  {a.cancellable && <span className="history-meta">취소 가능</span>}
                </div>
                <ol className={`steps${stopped ? ' is-stopped' : ''}`}>
                  {STEPS.map((step, index) => (
                    <li key={step} className={index < reached ? 'is-done' : ''}>
                      {step}
                      {step === '학적 반영' && a.applied_to_status_at && <small>{formatDateTime(a.applied_to_status_at)}</small>}
                    </li>
                  ))}
                </ol>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
