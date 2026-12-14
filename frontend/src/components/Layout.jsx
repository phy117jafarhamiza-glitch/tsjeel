import { useEffect, useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { ROLE_LABEL, useAuth } from '../lib/auth'
import { Credit } from './ui'

const NAV = {
  superadmin: [['/super', 'الكليات']],
  college_admin: [
    ['/dashboard', 'الإحصاءات'], ['/sessions', 'الجلسات'], ['/reports', 'التقارير'], ['/subjects', 'المواد'],
    ['/students', 'الطلبة'], ['/face', 'بصمة الوجه'], ['/structure', 'الأقسام والمراحل'], ['/users', 'المدرّسون'],
    ['/settings', 'الإعدادات'], ['/audit', 'سجل التدقيق'],
  ],
  instructor: [['/sessions', 'الجلسات'], ['/reports', 'التقارير'], ['/dashboard', 'الإحصاءات']],
}

export function useOnline() {
  const [online, setOnline] = useState(navigator.onLine)
  useEffect(() => {
    const on = () => setOnline(true)
    const off = () => setOnline(false)
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off) }
  }, [])
  return online
}

export default function Layout() {
  const { user, logout } = useAuth()
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const online = useOnline()
  const items = NAV[user.role] || []
  const doLogout = async () => {
    await logout()
    nav('/login')
  }
  return (
    <div className="min-h-screen flex flex-col">
      <header className="bg-brand-600 text-white sticky top-0 z-30 shadow">
        <div className="max-w-7xl mx-auto flex items-center gap-3 px-3 py-2">
          <button className="lg:hidden text-2xl px-2" onClick={() => setOpen(!open)} aria-label="القائمة">☰</button>
          <div className="font-bold text-lg truncate">{user.college?.name || 'إدارة النظام'}</div>
          {!online && <span className="bg-amber-500 text-xs rounded-lg px-2 py-1">بدون إنترنت</span>}
          <div className="mr-auto flex items-center gap-2 text-sm">
            <span className="hidden sm:inline">{user.full_name} · {ROLE_LABEL[user.role]}</span>
            <button onClick={doLogout} className="bg-white/15 hover:bg-white/25 rounded-lg px-3 py-1">خروج</button>
          </div>
        </div>
      </header>
      <div className="flex-1 max-w-7xl w-full mx-auto flex">
        <nav className={`${open ? 'block' : 'hidden'} lg:block fixed lg:static inset-y-0 right-0 top-12 z-20 w-56 bg-white lg:bg-transparent border-l lg:border-0 p-3 space-y-1 shadow lg:shadow-none`}>
          {items.map(([to, label]) => (
            <NavLink key={to} to={to} onClick={() => setOpen(false)}
              className={({ isActive }) => `block rounded-xl px-3 py-2 font-semibold ${isActive ? 'bg-brand-600 text-white' : 'hover:bg-slate-200'}`}>
              {label}
            </NavLink>
          ))}
          <NavLink to="/privacy" className="block rounded-xl px-3 py-2 text-sm text-slate-500 hover:bg-slate-200">سياسة الخصوصية</NavLink>
        </nav>
        <main className="flex-1 p-3 sm:p-5 min-w-0 flex flex-col">
          <div className="flex-1"><Outlet /></div>
          <Credit className="text-slate-400 mt-8 pt-3 border-t border-slate-200" />
        </main>
      </div>
    </div>
  )
}
