import { Navigate, Route, Routes } from 'react-router-dom'
import PortalLayout from './components/PortalLayout'
import SessionProvider from './components/SessionProvider'
import DashboardPage from './pages/DashboardPage'
import GradesPage from './pages/GradesPage'
import AcademicPage from './pages/AcademicPage'
import AdminPage from './pages/AdminPage'
import AttendancePage from './pages/AttendancePage'
import CoursesPage from './pages/CoursesPage'
import LoginPage from './pages/LoginPage'
import PlaceholderPage from './pages/PlaceholderPage'
import ScholarshipApplyPage from './pages/ScholarshipApplyPage'
import ScholarshipsPage from './pages/ScholarshipsPage'
import SeatsPage from './pages/SeatsPage'

export default function App() {
  return (
    <SessionProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route element={<PortalLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="/chat" element={<PlaceholderPage title="AI 학사 도우미" backlog="F-03" />} />
          <Route path="/grades" element={<GradesPage />} />
          <Route path="/courses" element={<CoursesPage />} />
          <Route path="/attendance" element={<AttendancePage />} />
          <Route path="/scholarships" element={<ScholarshipsPage />} />
          <Route path="/scholarships/apply" element={<ScholarshipApplyPage />} />
          <Route path="/leave" element={<AcademicPage key="leave" type="LEAVE" />} />
          <Route path="/return" element={<AcademicPage key="return" type="RETURN" />} />
          <Route path="/seats" element={<SeatsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </SessionProvider>
  )
}
