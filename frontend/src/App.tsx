import { Navigate, Route, Routes } from 'react-router-dom'
import PortalLayout from './components/PortalLayout'
import SessionProvider from './components/SessionProvider'
import DashboardPage from './pages/DashboardPage'
import AdminPage from './pages/AdminPage'
import LoginPage from './pages/LoginPage'
import PlaceholderPage from './pages/PlaceholderPage'

const MENU_PAGES = [
  { path: '/grades', title: '학기별 성적 조회' },
  { path: '/courses', title: '내 강의 조회' },
  { path: '/attendance', title: '출결조회' },
  { path: '/scholarships', title: '장학조회' },
  { path: '/scholarships/apply', title: '장학신청' },
  { path: '/leave', title: '휴학 신청' },
  { path: '/return', title: '복학 신청' },
  { path: '/seats', title: '좌석발급' },
]

export default function App() {
  return (
    <SessionProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route element={<PortalLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="/chat" element={<PlaceholderPage title="AI 학사 도우미" backlog="F-03" />} />
          {MENU_PAGES.map((page) => (
            <Route key={page.path} path={page.path} element={<PlaceholderPage title={page.title} backlog="F-02" />} />
          ))}
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </SessionProvider>
  )
}
