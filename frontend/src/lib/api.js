// عميل API: رمز الوصول في الذاكرة فقط (ليس localStorage) لتقليل خطر XSS،
// ورمز التجديد في كوكي httpOnly يرسله المتصفح تلقائياً لمسار /api/auth.
let accessToken = null
let onLogout = () => {}

export function setToken(t) { accessToken = t }
export function setLogoutHandler(fn) { onLogout = fn }

export class ApiError extends Error {
  constructor(status, message, data) { super(message); this.status = status; this.data = data }
}

let refreshing = null
export async function refresh() {
  if (!refreshing) {
    refreshing = fetch('/api/auth/refresh', { method: 'POST', credentials: 'same-origin' })
      .then(async (r) => {
        if (!r.ok) throw new ApiError(r.status, 'انتهت الجلسة')
        const d = await r.json()
        accessToken = d.access_token
        return d
      })
      .finally(() => { refreshing = null })
  }
  return refreshing
}

async function raw(path, opts = {}, retry = true) {
  const headers = { ...(opts.headers || {}) }
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  let body = opts.body
  if (body && !(body instanceof FormData) && typeof body !== 'string') {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(body)
  }
  const r = await fetch(path, { ...opts, headers, body, credentials: 'same-origin' })
  if (r.status === 401 && retry && accessToken && !path.startsWith('/api/auth/')) {
    try { await refresh() } catch { onLogout(); throw new ApiError(401, 'انتهت الجلسة، سجّل الدخول من جديد') }
    return raw(path, opts, false)
  }
  if (!r.ok) {
    let msg = `خطأ ${r.status}`
    let data = null
    try {
      data = await r.json()
      if (typeof data.detail === 'string') msg = data.detail
      else if (Array.isArray(data.detail)) msg = 'بيانات غير صالحة: ' + data.detail.map((d) => d.loc?.slice(-1)[0]).join('، ')
    } catch { /* ليس JSON */ }
    throw new ApiError(r.status, msg, data)
  }
  return r
}

export async function api(path, opts = {}) {
  const r = await raw(path, opts)
  const ct = r.headers.get('content-type') || ''
  return ct.includes('application/json') ? r.json() : r
}

export const get = (p) => api(p)
export const post = (p, body) => api(p, { method: 'POST', body })
export const put = (p, body) => api(p, { method: 'PUT', body })
export const patch = (p, body) => api(p, { method: 'PATCH', body })
export const del = (p) => api(p, { method: 'DELETE' })

export function qs(params) {
  const s = new URLSearchParams()
  Object.entries(params || {}).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') s.set(k, v) })
  const str = s.toString()
  return str ? `?${str}` : ''
}

/** تنزيل ملف (Excel/PDF/CSV) من API مع الحفاظ على اسم الملف العربي */
export async function download(path, opts = {}) {
  const r = await raw(path, { method: opts.method || 'GET', body: opts.body })
  const blob = await r.blob()
  const cd = r.headers.get('content-disposition') || ''
  let name = opts.filename || 'download'
  const m = cd.match(/filename\*=UTF-8''([^;]+)/) || cd.match(/filename="?([^";]+)"?/)
  if (m) name = decodeURIComponent(m[1])
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
  return r
}
