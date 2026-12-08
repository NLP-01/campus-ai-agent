import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import * as admin from '../api/admin'
import { ApiError } from '../api/client'
import type { AdminApplication, LibraryDay, OperationMode, TermTransition } from '../api/types'
import Brand from '../components/Brand'
import { STATUS_LABEL } from '../components/labels'
import '../styles/admin.css'

// Mock 승인 패널(F-04). 지도교수·학과장 승인을 대신하고 시연 환경(demo_date, 열람실 운영, 리셋)을 바꾼다.
// 모든 요청은 관리 API(API_SPEC 7장)를 부르며, 토큰이 틀리면 403이 나서 토큰 입력으로 돌아간다.

const APPLICATION_TYPE: Record<AdminApplication['type'], string> = { LEAVE: '휴학', RETURN: '복학' }
const LEAVE_KIND: Record<NonNullable<AdminApplication['leave_kind']>, string> = { GENERAL: '일반휴학', RE_LEAVE: '재휴학' }
const APPLICATION_STATUS: Record<AdminApplication['status'], string> = {
  PENDING: '처리 대기', APPROVED: '승인', REJECTED: '반려', CANCELLED: '취소',
}
const OPERATION_MODE: Record<OperationMode, string> = { CLOSED: '휴관', OPEN: '정상 운영', OPEN_24H: '24시간 개방' }

type Notice = { kind: 'ok' | 'error'; text: string } | null
// load는 다시 읽기만 하므로 카드의 결과 문구를 지우지 않는다.
type Run = (action: () => Promise<string | void>, load?: boolean) => Promise<void>

function errorText(error: unknown): string {
  return error instanceof ApiError ? `${error.body.message} (${error.body.code})` : '요청을 처리하지 못했습니다.'
}

function transitionText(transitions: TermTransition[] | undefined): string {
  if (!transitions?.length) return '학적 변경 없음'
  return transitions
    .map((t) => `학생 ${t.student_id}: ${STATUS_LABEL[t.from]} → ${STATUS_LABEL[t.to]} (신청 ${t.application_id})`)
    .join(', ')
}

function formatTime(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString('ko-KR', { dateStyle: 'short', timeStyle: 'short' }) : '-'
}

export default function AdminPage() {
  const [hasToken, setHasToken] = useState(() => admin.adminToken.get() !== null)
  const [tokenError, setTokenError] = useState(false)

  const onForbidden = useCallback(() => {
    admin.adminToken.clear()
    setTokenError(true)
    setHasToken(false)
  }, [])

  return (
    <div className="admin-page">
      <header className="admin-header">
        <Brand />
        <span className="admin-header-title">Mock 승인 패널</span>
        <span className="admin-header-actions">
          {hasToken && (
            <button type="button" className="text-button" onClick={() => { admin.adminToken.clear(); setHasToken(false) }}>
              토큰 지우기
            </button>
          )}
          <Link to="/" className="text-button">포털로 돌아가기</Link>
        </span>
      </header>
      <main className="admin-main">
        {hasToken
          ? <AdminSections onForbidden={onForbidden} />
          : <TokenForm failed={tokenError} onSaved={() => { setTokenError(false); setHasToken(true) }} />}
      </main>
    </div>
  )
}

function TokenForm({ failed, onSaved }: { failed: boolean; onSaved: () => void }) {
  const [value, setValue] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!value.trim()) return
    admin.adminToken.set(value.trim())
    onSaved()
  }

  return (
    <form className="card admin-token" onSubmit={submit}>
      <h1 className="card-title">관리자 토큰</h1>
      <p className="admin-help">
        <code>.env</code>의 <code>ADMIN_TOKEN</code> 값을 입력하세요. 이 탭을 닫으면 다시 입력해야 합니다.
      </p>
      {failed && <p className="admin-notice is-error">토큰이 없거나 올바르지 않습니다.</p>}
      <div className="admin-row">
        <input type="password" className="admin-input" aria-label="관리자 토큰" autoComplete="off"
          value={value} onChange={(e) => setValue(e.target.value)} />
        <button type="submit" className="admin-button is-primary">확인</button>
      </div>
    </form>
  )
}

// 각 구역은 같은 실행 함수(run)로 요청하고, 결과·에러를 자기 카드 아래에 글자로 보여 준다.
// 성공 문구는 가장 최근에 조작한 구역에만 남긴다(리셋 뒤에 이전 날짜 변경 문구가 남지 않게).
function useSection({ name, onForbidden, active, onAct }: SectionBase): [Notice, Run, boolean] {
  const [notice, setNotice] = useState<Notice>(null)
  const [busy, setBusy] = useState(false)
  const run: Run = useCallback(async (action, load = false) => {
    setBusy(true)
    if (!load) {
      setNotice(null)
      onAct(name)
    }
    try {
      const message = await action()
      if (message) setNotice({ kind: 'ok', text: message })
    } catch (error) {
      if (error instanceof ApiError && error.status === 403) onForbidden()
      else setNotice({ kind: 'error', text: errorText(error) })
    } finally {
      setBusy(false)
    }
  }, [name, onForbidden, onAct])
  const visible = notice?.kind === 'error' || active === name ? notice : null
  return [visible, run, busy]
}

function NoticeLine({ notice }: { notice: Notice }) {
  if (!notice) return null
  return <p className={`admin-notice${notice.kind === 'error' ? ' is-error' : ''}`} role="status">{notice.text}</p>
}

function AdminSections({ onForbidden }: { onForbidden: () => void }) {
  // 승인·날짜 변경·리셋은 다른 구역의 값도 바꾸므로, 그때마다 모든 구역을 다시 읽게 한다.
  const [version, setVersion] = useState(0)
  const refresh = useCallback(() => setVersion((v) => v + 1), [])
  const [active, setActive] = useState<string | null>(null)
  const common = { version, onForbidden, onChanged: refresh, active, onAct: setActive }

  return (
    <>
      <ApplicationsSection name="applications" {...common} />
      <DemoDateSection name="demo-date" {...common} />
      <LibrarySection name="library" {...common} />
      <ResetSection name="reset" {...common} />
    </>
  )
}

interface SectionBase {
  name: string
  onForbidden: () => void
  active: string | null
  onAct: (name: string) => void
}

interface SectionProps extends SectionBase {
  version: number
  onChanged: () => void
}

function ApplicationsSection({ version, onChanged, ...base }: SectionProps) {
  const [notice, run, busy] = useSection(base)
  const [showAll, setShowAll] = useState(false)
  const [rows, setRows] = useState<AdminApplication[] | null>(null)

  useEffect(() => {
    run(async () => setRows((await admin.listApplications(showAll ? undefined : 'PENDING')).applications), true)
  }, [run, showAll, version])

  function decide(app: AdminApplication, decision: 'APPROVED' | 'REJECTED') {
    run(async () => {
      const result = await admin.decideApplication(app.application_id, decision)
      onChanged()
      return `신청 ${app.application_id} ${APPLICATION_STATUS[result.status]} 처리. ${transitionText(result.transitions)}`
    })
  }

  return (
    <section className="card admin-card">
      <div className="admin-card-head">
        <h2 className="card-title">휴·복학 신청 승인</h2>
        <label className="admin-check">
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
          처리된 신청도 보기
        </label>
      </div>
      <p className="admin-help">지도교수·학과장 승인을 대신합니다. 승인하면 학적 반영 시점이 된 신청은 바로 반영됩니다.</p>
      {rows?.length === 0 && <p className="empty">{showAll ? '신청이 없습니다.' : '처리 대기 중인 신청이 없습니다.'}</p>}
      {!!rows?.length && (
        <table className="admin-table">
          <thead>
            <tr>
              <th>번호</th><th>학생</th><th>구분</th><th>대상 학기</th><th>사유</th><th>신청 시각</th><th>상태</th><th>처리</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((app) => (
              <tr key={app.application_id}>
                <td>{app.application_id}</td>
                <td>{app.student_name} <span className="admin-muted">({app.student_id})</span></td>
                <td>{app.leave_kind ? LEAVE_KIND[app.leave_kind] : APPLICATION_TYPE[app.type]}</td>
                <td>{app.target_term_id}</td>
                <td>{app.reason ?? '-'}</td>
                <td>{formatTime(app.applied_at)}</td>
                <td>
                  {APPLICATION_STATUS[app.status]}
                  {app.applied_to_status_at && <span className="admin-muted"> · 학적 반영됨</span>}
                </td>
                <td className="admin-actions">
                  {app.status === 'PENDING' ? (
                    <>
                      <button type="button" className="admin-button is-primary" disabled={busy} onClick={() => decide(app, 'APPROVED')}>승인</button>
                      <button type="button" className="admin-button" disabled={busy} onClick={() => decide(app, 'REJECTED')}>반려</button>
                    </>
                  ) : formatTime(app.decided_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <NoticeLine notice={notice} />
    </section>
  )
}

function DemoDateSection({ version, onChanged, ...base }: SectionProps) {
  const [notice, run, busy] = useSection(base)
  const [current, setCurrent] = useState<string | null>(null)
  const [next, setNext] = useState('')

  useEffect(() => {
    run(async () => {
      const { demo_date } = await admin.getDemoDate()
      setCurrent(demo_date)
      setNext(demo_date)
    }, true)
  }, [run, version])

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!next || next === current) return
    run(async () => {
      const result = await admin.setDemoDate(next)
      onChanged()
      return `데모 날짜를 ${result.demo_date}로 바꿨습니다. ${transitionText(result.transitions)}`
    })
  }

  return (
    <section className="card admin-card">
      <h2 className="card-title">데모 날짜 <span className="card-sub">· 현재 {current ?? '-'}</span></h2>
      <p className="admin-help">날짜를 바꾸면 시작된 학기의 승인된 휴·복학이 학적에 반영되고, 성적발표일이 지난 학기 성적이 확정됩니다.</p>
      <form className="admin-row" onSubmit={submit}>
        <input type="date" className="admin-input" aria-label="새 데모 날짜" value={next} onChange={(e) => setNext(e.target.value)} />
        <button type="submit" className="admin-button is-primary" disabled={busy || !next || next === current}>변경</button>
      </form>
      <NoticeLine notice={notice} />
    </section>
  )
}

function LibrarySection({ version, ...base }: SectionProps) {
  const [notice, run, busy] = useSection(base)
  const [enabled, setEnabled] = useState<boolean | null>(null)
  const [days, setDays] = useState<LibraryDay[] | null>(null)
  const [form, setForm] = useState<{ date: string; mode: OperationMode; note: string }>({ date: '', mode: 'OPEN_24H', note: '' })

  useEffect(() => {
    run(async () => {
      const [check, list] = await Promise.all([admin.getSeatHoursCheck(), admin.listLibraryDays()])
      setEnabled(check.enabled)
      setDays(list.days)
    }, true)
  }, [run, version])

  function toggle() {
    run(async () => {
      const result = await admin.setSeatHoursCheck(!enabled)
      setEnabled(result.enabled)
      return `좌석 운영 검사를 ${result.enabled ? '켰습니다' : '껐습니다'}.`
    })
  }

  function addDay(event: FormEvent) {
    event.preventDefault()
    if (!form.date) return
    run(async () => {
      await admin.putLibraryDay(form.date, form.mode, form.note.trim() || null)
      setDays((await admin.listLibraryDays()).days)
      setForm({ ...form, date: '', note: '' })
      return `${form.date} 운영 예외를 등록했습니다.`
    })
  }

  function removeDay(date: string) {
    run(async () => {
      await admin.deleteLibraryDay(date)
      setDays((await admin.listLibraryDays()).days)
      return `${date}을 기본 운영으로 되돌렸습니다.`
    })
  }

  return (
    <section className="card admin-card">
      <h2 className="card-title">열람실 운영</h2>
      <div className="admin-row">
        <span>좌석 운영 검사(휴관일·06:00~23:00)</span>
        <button type="button" role="switch" aria-checked={!!enabled} className={`admin-switch${enabled ? ' is-on' : ''}`}
          disabled={busy || enabled === null} onClick={toggle}>
          {enabled === null ? '-' : enabled ? '켜짐' : '꺼짐'}
        </button>
      </div>
      <p className="admin-help">시연 시간이 운영 시간 밖이면 꺼 두세요. 꺼져 있으면 휴관일·시간과 관계없이 좌석을 발급합니다.</p>

      <h3 className="admin-subtitle">날짜별 운영 예외</h3>
      {days?.length === 0 && <p className="empty">등록된 예외가 없습니다. 모든 날짜가 기본 규칙을 따릅니다.</p>}
      {!!days?.length && (
        <table className="admin-table">
          <thead><tr><th>날짜</th><th>운영</th><th>메모</th><th /></tr></thead>
          <tbody>
            {days.map((day) => (
              <tr key={day.date}>
                <td>{day.date}</td>
                <td>{OPERATION_MODE[day.mode]}</td>
                <td>{day.note ?? '-'}</td>
                <td className="admin-actions">
                  <button type="button" className="admin-button" disabled={busy} onClick={() => removeDay(day.date)}>삭제</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <form className="admin-row" onSubmit={addDay}>
        <input type="date" className="admin-input" aria-label="예외 날짜" value={form.date}
          onChange={(e) => setForm({ ...form, date: e.target.value })} />
        <select className="admin-input" aria-label="운영 방식" value={form.mode}
          onChange={(e) => setForm({ ...form, mode: e.target.value as OperationMode })}>
          {(Object.keys(OPERATION_MODE) as OperationMode[]).map((mode) => (
            <option key={mode} value={mode}>{OPERATION_MODE[mode]}</option>
          ))}
        </select>
        <input type="text" className="admin-input admin-input-wide" aria-label="메모" placeholder="메모(선택)"
          value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
        <button type="submit" className="admin-button is-primary" disabled={busy || !form.date}>등록</button>
      </form>
      <NoticeLine notice={notice} />
    </section>
  )
}

function ResetSection({ onChanged, ...base }: SectionProps) {
  const [notice, run, busy] = useSection(base)

  function reset() {
    if (!window.confirm('DB를 시드 상태로 되돌리고 데모 날짜·대화 기록을 초기화합니다. 계속할까요?')) return
    run(async () => {
      const result = await admin.resetDemo()
      onChanged()
      return `초기화했습니다. 데모 날짜 ${result.demo_date}, 좌석 운영 검사 ${result.seat_operation_check ? '켜짐' : '꺼짐'}.`
    })
  }

  return (
    <section className="card admin-card">
      <h2 className="card-title">데모 초기화</h2>
      <p className="admin-help">모든 신청·좌석·성적 변경과 대화 기록을 지우고 처음 상태로 되돌립니다.</p>
      <button type="button" className="admin-button is-danger" disabled={busy} onClick={reset}>전체 초기화</button>
      <NoticeLine notice={notice} />
    </section>
  )
}
