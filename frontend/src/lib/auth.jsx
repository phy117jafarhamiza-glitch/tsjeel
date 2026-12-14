import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { post, refresh, setLogoutHandler, setToken } from './api'

const AuthCtx = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)

  const apply = useCallback((d) => {
    setToken(d.access_token)
    setUser(d.user)
    if (d.user?.college?.slug) localStorage.setItem('att_last_college', d.user.college.slug)
  }, [])

  const logout = useCallback(async () => {
    try { await post('/api/auth/logout') } catch { /* */ }
    setToken(null)
    setUser(null)
  }, [])

  useEffect(() => {
    setLogoutHandler(() => { setToken(null); setUser(null) })
    refresh().then(apply).catch(() => {}).finally(() => setReady(true))
  }, [apply])

  const login = async (username, password, college_slug) => {
    const d = await post('/api/auth/login', { username, password, college_slug: college_slug || null })
    apply(d)
    return d.user
  }

  return (
    <AuthCtx.Provider value={{ user, ready, login, logout, apply, setUser }}>
      {children}
    </AuthCtx.Provider>
  )
}

export const useAuth = () => useContext(AuthCtx)

export const ROLE_LABEL = { superadmin: 'مطوّر النظام', college_admin: 'مدير الكلية', instructor: 'مدرّس' }
