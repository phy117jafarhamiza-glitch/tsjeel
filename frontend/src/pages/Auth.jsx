import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Button, Card, Credit, Field, Input, useToast } from '../components/ui'
import { get, post } from '../lib/api'
import { useAuth } from '../lib/auth'

function Shell({ title, subtitle, children }) {
  return (
    <div className="min-h-screen flex flex-col items-center justify-center p-4 bg-gradient-to-b from-brand-600 to-brand-700">
      <div className="w-full max-w-md">
        <div className="text-center text-white mb-6">
          <img src="/icon.svg" alt="" className="w-16 h-16 mx-auto mb-3 rounded-2xl" />
          <h1 className="text-2xl font-bold">{title}</h1>
          {subtitle && <p className="opacity-80 mt-1">{subtitle}</p>}
        </div>
        <Card>{children}</Card>
      </div>
      <Credit className="text-white/85 mt-6" />
    </div>
  )
}

function useRegistrationOpen() {
  const [open, setOpen] = useState(false)
  useEffect(() => { get('/api/auth/options').then((o) => setOpen(!!o.allow_registration)).catch(() => {}) }, [])
  return open
}

export function Login() {
  const { slug } = useParams()
  const { login, user } = useAuth()
  const nav = useNavigate()
  const loc = useLocation()
  const toast = useToast()
  const canRegister = useRegistrationOpen()
  const [college, setCollege] = useState(null)
  const [f, setF] = useState({ username: '', password: '', code: '' })
  const [showCode, setShowCode] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    if (slug) get(`/api/auth/college/${slug}`).then(setCollege).catch((e) => setErr(e.message))
  }, [slug])
  useEffect(() => { if (user) nav(loc.state?.from || '/', { replace: true }) }, [user, nav, loc.state])

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setErr('')
    try {
      await login(f.username.trim(), f.password, slug || f.code.trim().toLowerCase() || null)
      toast('أهلاً بك')
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Shell title={college?.name || (slug ? '…' : 'تسجيل الدخول')} subtitle="نظام حضور الطلبة">
      <form onSubmit={submit}>
        {college && !college.is_active && <p className="text-red-600 mb-3">هذه الكلية موقوفة حالياً</p>}
        {!slug && showCode && (
          <Field label="رمز الكلية" hint="مطلوب فقط إذا كان اسم المستخدم نفسه موجوداً في أكثر من كلية">
            <Input value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} dir="ltr" placeholder="engineering" />
          </Field>
        )}
        <Field label="اسم المستخدم أو البريد الإلكتروني">
          <Input autoComplete="username" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} required dir="ltr" />
        </Field>
        <Field label="كلمة المرور">
          <Input type="password" autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required dir="ltr" />
        </Field>
        {err && (
          <div className="text-red-600 mb-3 text-sm">
            <p>{err}</p>
            {canRegister && <p className="text-slate-600 mt-1">إن لم تنشئ حساباً بعد، اضغط «إنشاء حساب جديد» في الأسفل أولاً.</p>}
            {!slug && !showCode && /رمز الكلية/.test(err) && (
              <button type="button" className="text-brand-700 underline mt-1" onClick={() => setShowCode(true)}>إدخال رمز الكلية</button>
            )}
          </div>
        )}
        <Button className="w-full" size="lg" loading={busy}>دخول</Button>
        {/* ظاهر دائماً؛ صفحة التسجيل نفسها تُعلم المستخدم إن كان التسجيل مغلقاً */}
        <div className="flex items-center gap-3 my-4 text-sm text-slate-400">
          <span className="flex-1 border-t border-slate-200" />ليس لديك حساب؟<span className="flex-1 border-t border-slate-200" />
        </div>
        <Link to="/register"
          className="block w-full text-center rounded-xl font-semibold px-6 py-3 border-2 border-brand-600 text-brand-700 hover:bg-brand-50 transition">
          إنشاء حساب جديد
        </Link>
        {slug && (
          <p className="mt-4 text-center text-sm">
            <Link to="/login" className="text-brand-700 hover:underline">الدخول بكلية أخرى</Link>
          </p>
        )}
      </form>
    </Shell>
  )
}

export function Register() {
  const { apply, user } = useAuth()
  const nav = useNavigate()
  const toast = useToast()
  const canRegister = useRegistrationOpen()
  const [f, setF] = useState({ college_name: '', full_name: '', username: '', password: '', confirm: '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { if (user) nav('/', { replace: true }) }, [user, nav])
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  const submit = async (e) => {
    e.preventDefault()
    setErr('')
    if (f.password !== f.confirm) return setErr('كلمتا المرور غير متطابقتين')
    setBusy(true)
    try {
      const { confirm, ...body } = f
      body.username = body.username.trim()
      const d = await post('/api/auth/register', body)
      apply(d)
      toast('تم إنشاء الحساب')
      nav('/', { replace: true })
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }
  return (
    <Shell title="إنشاء حساب جديد" subtitle="سجّل كليتك واختر كلمة المرور الخاصة بك">
      <form onSubmit={submit}>
        <Field label="اسم الكلية">
          <Input value={f.college_name} onChange={set('college_name')} required placeholder="كلية التربية" />
        </Field>
        <Field label="الاسم الكامل">
          <Input value={f.full_name} onChange={set('full_name')} required autoComplete="name" />
        </Field>
        <Field label="اسم المستخدم أو البريد الإلكتروني" hint="ستدخل به لاحقاً. أحرف إنكليزية وأرقام، أو بريدك الإلكتروني">
          <Input value={f.username} onChange={set('username')} required dir="ltr" autoComplete="username" />
        </Field>
        <Field label="كلمة المرور" hint="8 أحرف على الأقل وتحتوي أحرفاً وأرقاماً">
          <Input type="password" value={f.password} onChange={set('password')} required dir="ltr" autoComplete="new-password" />
        </Field>
        <Field label="تأكيد كلمة المرور">
          <Input type="password" value={f.confirm} onChange={set('confirm')} required dir="ltr" autoComplete="new-password" />
        </Field>
        {err && <p className="text-red-600 mb-3 text-sm">{err}</p>}
        <Button className="w-full" size="lg" loading={busy} disabled={!canRegister}>إنشاء الحساب</Button>
        {!canRegister && <p className="text-amber-700 text-sm mt-2 text-center">التسجيل مغلق حالياً. اطلب حساباً من إدارة النظام.</p>}
        <p className="mt-4 text-center text-sm">لديك حساب؟ <Link to="/login" className="text-brand-700 font-semibold hover:underline">تسجيل الدخول</Link></p>
      </form>
    </Shell>
  )
}

export function Setup() {
  const { slug } = useParams()
  const [sp] = useSearchParams()
  const { apply } = useAuth()
  const nav = useNavigate()
  const [pw, setPw] = useState({ a: '', b: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [college, setCollege] = useState(null)
  useEffect(() => { get(`/api/auth/college/${slug}`).then(setCollege).catch(() => {}) }, [slug])
  const submit = async (e) => {
    e.preventDefault()
    if (pw.a !== pw.b) return setErr('كلمتا المرور غير متطابقتين')
    setBusy(true)
    try {
      const d = await post('/api/auth/setup', { token: sp.get('token'), new_password: pw.a })
      apply(d)
      nav('/', { replace: true })
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }
  return (
    <Shell title={college?.name || 'تفعيل حساب الكلية'} subtitle="اختر كلمة مرور لحساب مدير الكلية">
      <form onSubmit={submit}>
        <Field label="كلمة المرور الجديدة" hint="8 أحرف على الأقل وتحتوي أحرفاً وأرقاماً">
          <Input type="password" autoComplete="new-password" value={pw.a} onChange={(e) => setPw({ ...pw, a: e.target.value })} required dir="ltr" />
        </Field>
        <Field label="تأكيد كلمة المرور">
          <Input type="password" autoComplete="new-password" value={pw.b} onChange={(e) => setPw({ ...pw, b: e.target.value })} required dir="ltr" />
        </Field>
        {err && <p className="text-red-600 mb-3 text-sm">{err}</p>}
        <Button className="w-full" size="lg" loading={busy}>تفعيل والدخول</Button>
      </form>
    </Shell>
  )
}

export function ChangePassword({ forced }) {
  const { user, setUser, logout } = useAuth()
  const toast = useToast()
  const nav = useNavigate()
  const [f, setF] = useState({ old: '', a: '', b: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault()
    if (f.a !== f.b) return setErr('كلمتا المرور غير متطابقتين')
    setBusy(true)
    try {
      await post('/api/auth/change-password', { old_password: f.old, new_password: f.a })
      setUser({ ...user, must_change_password: false })
      toast('تم تغيير كلمة المرور')
      if (!forced) nav('/')
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }
  const body = (
    <form onSubmit={submit}>
      {forced && <p className="mb-4 text-amber-700 bg-amber-50 rounded-xl p-3">هذا أول دخول لك. يجب تغيير كلمة المرور المؤقتة.</p>}
      <Field label="كلمة المرور الحالية"><Input type="password" value={f.old} onChange={(e) => setF({ ...f, old: e.target.value })} required dir="ltr" /></Field>
      <Field label="كلمة المرور الجديدة" hint="8 أحرف على الأقل وتحتوي أحرفاً وأرقاماً"><Input type="password" autoComplete="new-password" value={f.a} onChange={(e) => setF({ ...f, a: e.target.value })} required dir="ltr" /></Field>
      <Field label="تأكيد كلمة المرور"><Input type="password" autoComplete="new-password" value={f.b} onChange={(e) => setF({ ...f, b: e.target.value })} required dir="ltr" /></Field>
      {err && <p className="text-red-600 mb-3 text-sm">{err}</p>}
      <div className="flex gap-2">
        <Button className="flex-1" loading={busy}>حفظ</Button>
        {forced && <Button type="button" variant="secondary" onClick={logout}>خروج</Button>}
      </div>
    </form>
  )
  return forced ? <Shell title="تغيير كلمة المرور" subtitle={user.full_name}>{body}</Shell> : <Card title="تغيير كلمة المرور" className="max-w-md">{body}</Card>
}
