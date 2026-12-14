import { createContext, useCallback, useContext, useEffect, useState } from 'react'

export function Button({ variant = 'primary', size = 'md', className = '', loading, children, ...p }) {
  const v = {
    primary: 'bg-brand-600 hover:bg-brand-700 text-white',
    secondary: 'bg-white border border-slate-300 hover:bg-slate-100 text-slate-800',
    danger: 'bg-red-600 hover:bg-red-700 text-white',
    success: 'bg-emerald-600 hover:bg-emerald-700 text-white',
    ghost: 'hover:bg-slate-100 text-slate-700',
  }[variant]
  const s = { sm: 'px-3 py-1.5 text-sm', md: 'px-4 py-2', lg: 'px-6 py-4 text-lg' }[size]
  return (
    <button className={`rounded-xl font-semibold transition disabled:opacity-50 disabled:cursor-not-allowed inline-flex items-center justify-center gap-2 ${v} ${s} ${className}`}
      {...p} disabled={loading || p.disabled}>
      {loading && <Spinner small />}
      {children}
    </button>
  )
}

export const Card = ({ title, actions, children, className = '' }) => (
  <section className={`bg-white rounded-2xl shadow-sm border border-slate-200 ${className}`}>
    {(title || actions) && (
      <header className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-slate-100">
        <h2 className="font-bold text-lg">{title}</h2>
        <div className="flex flex-wrap gap-2">{actions}</div>
      </header>
    )}
    <div className="p-4">{children}</div>
  </section>
)

/** توقيع الإعداد: يظهر أسفل صفحات الدخول والتطبيق والصفحات العامة. */
export const Credit = ({ className = 'text-slate-500' }) => (
  <p className={`text-center text-xs leading-6 ${className}`}>
    إعداد م. جعفر حمزة كاظم · منصة شطور ·{' '}
    <a href="tel:07716970700" dir="ltr" className="font-semibold hover:underline">07716970700</a>
  </p>
)

export const Field = ({ label, hint, children }) => (
  <label className="block mb-3">
    <span className="block text-sm font-semibold mb-1 text-slate-700">{label}</span>
    {children}
    {hint && <span className="block text-xs text-slate-500 mt-1">{hint}</span>}
  </label>
)

export const Input = (p) => (
  <input {...p} className={`w-full rounded-xl border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-brand-500 ${p.className || ''}`} />
)
export const Select = ({ children, ...p }) => (
  <select {...p} className={`w-full rounded-xl border border-slate-300 px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-brand-500 ${p.className || ''}`}>{children}</select>
)
export const Textarea = (p) => (
  <textarea {...p} className={`w-full rounded-xl border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-brand-500 ${p.className || ''}`} />
)
export const Checkbox = ({ label, ...p }) => (
  <label className="flex items-center gap-2 mb-2 cursor-pointer select-none">
    <input type="checkbox" className="w-5 h-5 accent-brand-600" {...p} />
    <span>{label}</span>
  </label>
)

export const Spinner = ({ small }) => (
  <span className={`inline-block animate-spin rounded-full border-2 border-current border-t-transparent ${small ? 'w-4 h-4' : 'w-8 h-8 text-brand-600'}`} />
)

export const Badge = ({ color = 'slate', children }) => {
  const c = {
    slate: 'bg-slate-100 text-slate-700', green: 'bg-emerald-100 text-emerald-800', red: 'bg-red-100 text-red-800',
    amber: 'bg-amber-100 text-amber-800', blue: 'bg-blue-100 text-blue-800',
  }[color]
  return <span className={`inline-block px-2 py-0.5 rounded-lg text-xs font-semibold ${c}`}>{children}</span>
}

export function Modal({ open, onClose, title, children, wide }) {
  useEffect(() => {
    if (!open) return
    const h = (e) => e.key === 'Escape' && onClose?.()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 bg-black/40 flex items-end sm:items-center justify-center p-2" onClick={onClose}>
      <div className={`bg-white rounded-2xl shadow-xl w-full ${wide ? 'max-w-4xl' : 'max-w-lg'} max-h-[92vh] overflow-auto`}
        onClick={(e) => e.stopPropagation()}>
        <header className="flex items-center justify-between px-4 py-3 border-b sticky top-0 bg-white">
          <h3 className="font-bold text-lg">{title}</h3>
          <button onClick={onClose} className="text-2xl leading-none px-2" aria-label="إغلاق">×</button>
        </header>
        <div className="p-4">{children}</div>
      </div>
    </div>
  )
}

export const Empty = ({ children }) => <div className="text-center text-slate-500 py-8">{children}</div>

export function Table({ columns, rows, rowKey = 'id', rowClass }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-right bg-slate-50 border-b">
            {columns.map((c) => <th key={c.key || c.label} className="px-3 py-2 font-semibold whitespace-nowrap">{c.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r[rowKey] ?? i} className={`border-b last:border-0 hover:bg-slate-50 ${rowClass?.(r) || ''}`}>
              {columns.map((c) => <td key={c.key || c.label} className="px-3 py-2 align-middle">{c.render ? c.render(r) : r[c.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length === 0 && <Empty>لا توجد بيانات</Empty>}
    </div>
  )
}

// ---------------- إشعارات ----------------
const ToastCtx = createContext(() => {})
export function ToastProvider({ children }) {
  const [items, setItems] = useState([])
  const push = useCallback((msg, kind = 'ok') => {
    const id = Math.random()
    setItems((x) => [...x, { id, msg, kind }])
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), kind === 'error' ? 6000 : 3500)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 inset-x-0 z-50 flex flex-col items-center gap-2 pointer-events-none px-2">
        {items.map((t) => (
          <div key={t.id} className={`pointer-events-auto rounded-xl px-4 py-3 shadow-lg text-white font-semibold max-w-md ${
            t.kind === 'error' ? 'bg-red-600' : t.kind === 'warn' ? 'bg-amber-600' : 'bg-emerald-600'}`}>{t.msg}</div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}
export const useToast = () => useContext(ToastCtx)

/** مساعد لتشغيل عملية async مع إشعار خطأ */
export function useAction() {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const run = useCallback(async (fn, okMsg) => {
    setBusy(true)
    try {
      const r = await fn()
      if (okMsg) toast(okMsg)
      return r
    } catch (e) {
      toast(e.message || 'حدث خطأ', 'error')
      return undefined
    } finally {
      setBusy(false)
    }
  }, [toast])
  return [run, busy]
}

/** تحميل بيانات مع إعادة التحميل */
export function useLoad(fn, deps = []) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const reload = useCallback(async () => {
    setLoading(true)
    try { setData(await fn()); setError(null) } catch (e) { setError(e.message) } finally { setLoading(false) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => { reload() }, [reload])
  return { data, error, loading, reload, setData }
}

export const fmtDateTime = (s) => (s ? new Date(s.endsWith?.('Z') || s.includes('+') ? s : s + 'Z').toLocaleString('ar-IQ', { dateStyle: 'short', timeStyle: 'short' }) : '')
export const fmtTime = (s) => (s ? new Date(s.endsWith?.('Z') || s.includes('+') ? s : s + 'Z').toLocaleTimeString('ar-IQ', { hour: '2-digit', minute: '2-digit' }) : '')

export const STATUS = {
  present: { label: 'حاضر', color: 'green' },
  late: { label: 'متأخر', color: 'amber' },
  absent: { label: 'غائب', color: 'red' },
  excused: { label: 'بعذر', color: 'blue' },
  pending: { label: 'بانتظار المراجعة', color: 'amber' },
}
export const METHOD = { barcode: 'باركود', face_kiosk: 'وجه (مدرّس)', face_self: 'وجه (ذاتي)', manual: 'يدوي' }
export const FACE_STATUS = {
  none: { label: 'لم يسجل', color: 'slate' },
  enrolled: { label: 'مسجّل', color: 'green' },
  needs_reenroll: { label: 'يحتاج إعادة', color: 'amber' },
}

/** رسم أعمدة بسيط بـ SVG (بدون مكتبات) */
export function Bars({ data, valueKey = 'rate', labelKey = 'name', max = 100, suffix = '%' }) {
  if (!data?.length) return <Empty>لا توجد بيانات كافية</Empty>
  return (
    <div className="space-y-2">
      {data.map((d, i) => {
        const v = d[valueKey] ?? 0
        const color = v >= 75 ? 'bg-emerald-500' : v >= 50 ? 'bg-amber-500' : 'bg-red-500'
        return (
          <div key={i} className="flex items-center gap-2 text-sm">
            <div className="w-36 truncate" title={d[labelKey]}>{d[labelKey]}</div>
            <div className="flex-1 bg-slate-100 rounded-lg h-5 overflow-hidden">
              <div className={`${color} h-5 rounded-lg`} style={{ width: `${Math.min(100, (v / max) * 100)}%` }} />
            </div>
            <div className="w-14 text-left font-semibold">{d[valueKey] == null ? '—' : `${v}${suffix}`}</div>
          </div>
        )
      })}
    </div>
  )
}

export function LineChart({ data, height = 160 }) {
  if (!data?.length) return <Empty>لا توجد بيانات كافية</Empty>
  const w = 600
  const pts = data.map((d, i) => [data.length === 1 ? w / 2 : (i / (data.length - 1)) * (w - 40) + 20, height - 20 - ((d.rate ?? 0) / 100) * (height - 40)])
  return (
    <svg viewBox={`0 0 ${w} ${height}`} className="w-full" style={{ direction: 'ltr' }}>
      {[0, 50, 100].map((y) => (
        <g key={y}>
          <line x1="20" x2={w - 20} y1={height - 20 - (y / 100) * (height - 40)} y2={height - 20 - (y / 100) * (height - 40)} stroke="#e2e8f0" />
          <text x="0" y={height - 16 - (y / 100) * (height - 40)} fontSize="10" fill="#64748b">{y}</text>
        </g>
      ))}
      <polyline fill="none" stroke="#1F4E78" strokeWidth="2.5" points={pts.map((p) => p.join(',')).join(' ')} />
      {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r="3.5" fill="#1F4E78"><title>{`${data[i].date}: ${data[i].rate}%`}</title></circle>)}
    </svg>
  )
}
