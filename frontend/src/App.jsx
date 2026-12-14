import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Layout from './components/Layout'
import { Spinner } from './components/ui'
import { useAuth } from './lib/auth'
import { ChangePassword, Login, Register, Setup } from './pages/Auth'

const SuperColleges = lazy(() => import('./pages/super/Colleges'))
const Dashboard = lazy(() => import('./pages/admin/Dashboard'))
const Structure = lazy(() => import('./pages/admin/Structure'))
const Subjects = lazy(() => import('./pages/admin/Subjects'))
const Students = lazy(() => import('./pages/admin/Students'))
const FacePage = lazy(() => import('./pages/admin/Face'))
const Users = lazy(() => import('./pages/admin/Users'))
const Settings = lazy(() => import('./pages/admin/Settings'))
const Audit = lazy(() => import('./pages/admin/Audit'))
const Sessions = lazy(() => import('./pages/staff/Sessions'))
const SessionLive = lazy(() => import('./pages/staff/SessionLive'))
const Reports = lazy(() => import('./pages/staff/Reports'))
const Enroll = lazy(() => import('./pages/public/Enroll'))
const CheckIn = lazy(() => import('./pages/public/CheckIn'))
const Privacy = lazy(() => import('./pages/public/Privacy'))

const Loading = () => <div className="flex justify-center py-16"><Spinner /></div>

function Guard({ roles, children }) {
  const { user, ready } = useAuth()
  const loc = useLocation()
  if (!ready) return <Loading />
  if (!user) {
    return <Navigate to="/login" state={{ from: loc.pathname }} replace />
  }
  if (user.must_change_password) return <ChangePassword forced />
  if (roles && !roles.includes(user.role)) return <Navigate to="/" replace />
  return children
}

function Home() {
  const { user } = useAuth()
  if (user?.role === 'superadmin') return <Navigate to="/super" replace />
  if (user?.role === 'college_admin') return <Navigate to="/dashboard" replace />
  return <Navigate to="/sessions" replace />
}

const ADMIN = ['college_admin']
const STAFF = ['college_admin', 'instructor']

export default function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/c/:slug" element={<Login />} />
        <Route path="/c/:slug/setup" element={<Setup />} />
        <Route path="/enroll/:token" element={<Enroll />} />
        <Route path="/checkin/:publicId" element={<CheckIn />} />
        <Route path="/privacy" element={<Privacy />} />
        <Route path="/sessions/:id/live" element={<Guard roles={STAFF}><SessionLive /></Guard>} />
        <Route element={<Guard><Layout /></Guard>}>
          <Route index element={<Home />} />
          <Route path="/super" element={<Guard roles={['superadmin']}><SuperColleges /></Guard>} />
          <Route path="/dashboard" element={<Guard roles={STAFF}><Dashboard /></Guard>} />
          <Route path="/sessions" element={<Guard roles={STAFF}><Sessions /></Guard>} />
          <Route path="/reports" element={<Guard roles={STAFF}><Reports /></Guard>} />
          <Route path="/subjects" element={<Guard roles={ADMIN}><Subjects /></Guard>} />
          <Route path="/students" element={<Guard roles={ADMIN}><Students /></Guard>} />
          <Route path="/face" element={<Guard roles={ADMIN}><FacePage /></Guard>} />
          <Route path="/structure" element={<Guard roles={ADMIN}><Structure /></Guard>} />
          <Route path="/users" element={<Guard roles={ADMIN}><Users /></Guard>} />
          <Route path="/settings" element={<Guard roles={ADMIN}><Settings /></Guard>} />
          <Route path="/audit" element={<Guard roles={ADMIN}><Audit /></Guard>} />
          <Route path="/password" element={<ChangePassword />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}
