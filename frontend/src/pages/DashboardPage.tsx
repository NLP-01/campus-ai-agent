import { useEffect, useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { getDashboard } from '../api/portal'
import { useRefreshVersion } from '../api/refresh'
import type { Dashboard } from '../api/types'
import { STATUS_LABEL } from '../components/labels'
import type { PortalOutletContext } from '../components/PortalLayout'

// 포털 메인. 학생 데이터는 GET /api/me/dashboard(API_SPEC 4.2) 하나로 채우고,
// 학생과 무관한 소식·공지·학사일정은 하드코딩한 가상 문구다.

interface QuickLink {
  label: string
  path?: string
}

const QUICK_UNDERGRADUATE: QuickLink[] = [
  { label: '내 강의 조회', path: '/courses' }, { label: '출결확인', path: '/attendance' },
  { label: '수강신청' }, { label: '장바구니신청' },
  { label: '성적확인', path: '/grades' }, { label: '등록금고지서' },
  { label: '장학조회', path: '/scholarships' },
]

const QUICK_SERVICE: QuickLink[] = [
  { label: '열람실 좌석발급', path: '/seats' }, { label: '학술정보관' },
  { label: '인터넷증명발급' }, { label: '모바일출입증' },
]

const COURSE_ACTIONS = ['강의계획서', '강의공지', '강의과제', '주차별강의']

const NEWS: Record<string, { date: string; title: string }[]> = {
  '학부 공지': [
    { date: '2026-11-13', title: '2027학년도 1학기 휴·복학 신청 안내' },
    { date: '2026-11-05', title: '2학기 기말고사 기간 열람실 24시간 개방 안내' },
    { date: '2026-10-28', title: '2027학년도 1학기 교내장학금 신청 일정 안내' },
  ],
  '대학 소식': [
    { date: '2026-11-12', title: 'XX대학교, 학사 행정 AI 에이전트 시범 운영' },
    { date: '2026-11-03', title: '2026 가을 학술제 개최' },
    { date: '2026-10-21', title: '학생 창업 경진대회 결과 발표' },
  ],
  '학부 FAQ': [
    { date: '2026-09-01', title: '휴학은 몇 학기까지 할 수 있나요?' },
    { date: '2026-09-01', title: '복학 신청은 언제 하나요?' },
    { date: '2026-09-01', title: '열람실 좌석은 어떻게 발급받나요?' },
  ],
}

const NOTICES = [
  { date: '2026-11-10', title: '포털 시스템 정기 점검 안내' },
  { date: '2026-11-02', title: '개인정보 보호를 위한 비밀번호 관리 안내' },
  { date: '2026-10-15', title: '2026학년도 법정의무교육 이수 안내' },
  { date: '2026-09-23', title: '조기취업자 출석인정 관련 안내' },
]

const SCHEDULE = [
  { date: '2026-10-20 ~ 2026-11-02', title: '2학기 중간 강의평가' },
  { date: '2026-11-24', title: '수업일수 3/4선' },
  { date: '2026-12-14 ~ 2026-12-18', title: '2학기 기말고사' },
]

export default function DashboardPage() {
  const { onUnsupported } = useOutletContext<PortalOutletContext>()
  const [data, setData] = useState<Dashboard | null>(null)
  const [failed, setFailed] = useState(false)
  const [newsTab, setNewsTab] = useState('학부 공지')

  const refreshVersion = useRefreshVersion()

  useEffect(() => {
    getDashboard().then(setData, () => setFailed(true))
  }, [refreshVersion])

  if (failed) return <p className="page-message">포털 정보를 불러오지 못했습니다.</p>
  if (!data) return <p className="page-message">불러오는 중…</p>

  const termLabel = data.current_term?.label ?? '현재 학기 없음(학기 사이 기간)'

  return (
    <>
      <section className="hero">
        <h1>안녕하세요. <span className="hero-name">{data.student.name}</span>님!</h1>
        <p>{data.student.department} | {STATUS_LABEL[data.student.academic_status]} | {termLabel}</p>
      </section>

      <div className="dashboard-grid">
        <section className="card card-courses">
          <h2 className="card-title">수강교과목 <span className="card-sub">· {termLabel}</span></h2>
          {data.courses.length === 0 && <p className="empty">수강 중인 과목이 없습니다.</p>}
          <ul className="course-list">
            {data.courses.map((course) => (
              <li key={course.course_id}>
                <span className="course-name">{course.course_name}</span>
                <span className="course-actions">
                  {COURSE_ACTIONS.map((action) => (
                    <button key={action} type="button" className="text-button" onClick={() => onUnsupported(action)}>
                      {action}
                    </button>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="card card-quick">
          <h2 className="card-title">Quick Link</h2>
          <QuickLinks title="학부" subtitle="Undergraduate" links={QUICK_UNDERGRADUATE} onUnsupported={onUnsupported} />
          <QuickLinks title="서비스" subtitle="Service" links={QUICK_SERVICE} onUnsupported={onUnsupported} />
        </section>

        <section className="card card-news">
          <h2 className="card-title">대학 소식</h2>
          <div className="tabs" role="tablist">
            {Object.keys(NEWS).map((tab) => (
              <button key={tab} type="button" role="tab" aria-selected={tab === newsTab}
                className={`tab${tab === newsTab ? ' is-active' : ''}`} onClick={() => setNewsTab(tab)}>{tab}</button>
            ))}
          </div>
          <DatedList items={NEWS[newsTab]} />
        </section>

        <section className="card card-notice">
          <h2 className="card-title">포털 공지사항</h2>
          <DatedList items={NOTICES} />
        </section>

        <div className="dashboard-side">
          <section className="card card-status">
            <h2 className="card-title">나의 학사 현황</h2>
            <dl className="status-list">
              <div><dt>열람실 좌석</dt><dd>{data.active_seat ? `${data.active_seat.room_name} ${data.active_seat.seat_no}번` : '이용 중인 좌석 없음'}</dd></div>
              <div><dt>처리 대기 신청</dt><dd>{data.pending_applications}건</dd></div>
              <div><dt>직전 학기 평점</dt><dd>{data.last_term_gpa?.gpa != null ? `${data.last_term_gpa.gpa.toFixed(2)} (${data.last_term_gpa.term_id})` : '-'}</dd></div>
            </dl>
          </section>
          <section className="card card-schedule">
            <h2 className="card-title">학사일정</h2>
            <DatedList items={SCHEDULE.map((s) => ({ date: s.date, title: s.title }))} />
          </section>
        </div>
      </div>
    </>
  )
}

function QuickLinks({ title, subtitle, links, onUnsupported }:
  { title: string; subtitle: string; links: QuickLink[] } & PortalOutletContext) {
  return (
    <div className="quick-group">
      <h3>{title} <span>{subtitle}</span></h3>
      <ul className="quick-list">
        {links.map((link) => (
          <li key={link.label}>
            {link.path
              ? <Link to={link.path} className="quick-link">{link.label}<span aria-hidden="true">›</span></Link>
              : <button type="button" className="quick-link" onClick={() => onUnsupported(link.label)}>{link.label}<span aria-hidden="true">›</span></button>}
          </li>
        ))}
      </ul>
    </div>
  )
}

function DatedList({ items }: { items: { date: string; title: string }[] }) {
  return (
    <ul className="dated-list">
      {items.map((item) => (
        <li key={item.date + item.title}><span className="dated-date">{item.date}</span>{item.title}</li>
      ))}
    </ul>
  )
}
