import { useCallback, useState } from 'react'
import { Link, Navigate, Outlet, useLocation, useNavigate } from 'react-router-dom'
import Brand from './Brand'
import { ChatIcon, MenuIcon } from './icons'
import { findMenuTrail } from './menu'
import { useSession } from './session'
import Sidebar from './Sidebar'
import UnsupportedModal from './UnsupportedModal'

export interface PortalOutletContext {
  onUnsupported: (label: string) => void
}

// 로그인한 뒤 모든 학생 화면에 공통으로 깔리는 틀: 상단 바 + 사이드바 + 본문.
export default function PortalLayout() {
  const { student, signOut } = useSession()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const [unsupportedOpen, setUnsupportedOpen] = useState(false)
  const onUnsupported = useCallback(() => setUnsupportedOpen(true), [])
  const closeUnsupported = useCallback(() => setUnsupportedOpen(false), [])

  if (!student) return <Navigate to="/login" replace />

  const trail = pathname === '/' ? ['포털 메인'] : pathname === '/chat' ? ['AI 학사 도우미'] : findMenuTrail(pathname)

  async function handleSignOut() {
    await signOut()
    navigate('/login', { replace: true })
  }

  return (
    <div className="portal">
      <header className="topbar">
        <Link to="/" className="topbar-brand"><Brand /></Link>
        <div className="topbar-trail">
          <MenuIcon />
          {trail.map((label, index) => (
            <span key={label} className="trail-item">{index > 0 && <span className="trail-sep">›</span>}{label}</span>
          ))}
        </div>
        <div className="topbar-actions">
          <Link to="/chat" className={`chat-button${pathname === '/chat' ? ' is-active' : ''}`} title="AI 학사 도우미">
            <ChatIcon /><span>AI 도우미</span>
          </Link>
          <span className="greeting">{student.name} 님 안녕하세요!</span>
          <button type="button" className="logout-button" onClick={handleSignOut}>로그아웃</button>
        </div>
      </header>
      <Sidebar onUnsupported={onUnsupported} />
      <main className="portal-main">
        <Outlet context={{ onUnsupported } satisfies PortalOutletContext} />
      </main>
      {unsupportedOpen && <UnsupportedModal onClose={closeUnsupported} />}
    </div>
  )
}
