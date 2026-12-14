import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Button, Card, Checkbox, Credit, Field, Input, Spinner } from '../../components/ui'
import { get, post } from '../../lib/api'
import { deviceId } from '../../lib/device'
import FaceCapture, { Retry } from './FaceCapture'

const STEPS = ['front', 'turn_left', 'turn_right', 'blink', 'front']

export function PublicShell({ title, children }) {
  return (
    <div className="min-h-screen bg-slate-100">
      <header className="bg-brand-600 text-white text-center py-4 px-3">
        <h1 className="text-xl font-bold">{title || 'نظام حضور الطلبة'}</h1>
      </header>
      <main className="max-w-md mx-auto p-3">{children}</main>
      <Credit className="text-slate-500 pb-4" />
    </div>
  )
}

export default function Enroll() {
  const { token } = useParams()
  const [info, setInfo] = useState(null)
  const [error, setError] = useState('')
  const [ticket, setTicket] = useState(null)
  const [student, setStudent] = useState(null)
  const [ident, setIdent] = useState({ student_no: '', pin: '' })
  const [consent, setConsent] = useState(false)
  const [stage, setStage] = useState('intro') // intro | capture | sending | done | failed
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    get(`/api/public/enroll/${token}`).then((d) => {
      setInfo(d)
      if (d.ticket) { setTicket(d.ticket); setStudent(d.student) }
    }).catch((e) => setError(e.message))
  }, [token])

  const identify = async (e) => {
    e.preventDefault()
    setBusy(true)
    setMsg('')
    try {
      const d = await post(`/api/public/enroll/${token}/identify`, ident)
      setTicket(d.ticket)
      setStudent(d.student)
    } catch (e2) { setMsg(e2.message) } finally { setBusy(false) }
  }

  const submit = async ({ samples, liveness, thumbnail }) => {
    setStage('sending')
    try {
      await post(`/api/public/enroll/${token}/submit`, {
        ticket, consent: true, samples, liveness, device_id: deviceId(),
        thumbnail_jpeg_b64: info.store_thumbnails ? thumbnail : null,
      })
      setStage('done')
    } catch (e) {
      setMsg(e.message)
      setStage('failed')
    }
  }

  if (error) return <PublicShell><Card><p className="text-red-600 text-center text-lg">{error}</p></Card></PublicShell>
  if (!info) return <PublicShell><div className="flex justify-center py-16"><Spinner /></div></PublicShell>

  return (
    <PublicShell title={info.college}>
      {!ticket ? (
        <Card title="تسجيل بصمة الوجه">
          <form onSubmit={identify}>
            <p className="mb-3 text-slate-600">أدخل رقمك الجامعي ورمز التحقق الذي وصلك من الكلية.</p>
            <Field label="الرقم الجامعي"><Input dir="ltr" inputMode="numeric" value={ident.student_no} onChange={(e) => setIdent({ ...ident, student_no: e.target.value })} required /></Field>
            <Field label="رمز التحقق"><Input dir="ltr" inputMode="numeric" value={ident.pin} onChange={(e) => setIdent({ ...ident, pin: e.target.value })} required /></Field>
            {msg && <p className="text-red-600 mb-3">{msg}</p>}
            <Button className="w-full" size="lg" loading={busy}>متابعة</Button>
          </form>
        </Card>
      ) : stage === 'intro' ? (
        <Card title={`أهلاً ${student.full_name}`}>
          {student.face_status === 'enrolled' && <p className="bg-amber-50 text-amber-800 rounded-xl p-3 mb-3">لديك بصمة مسجلة مسبقاً؛ التسجيل الجديد سيستبدلها.</p>}
          <ol className="list-decimal pr-5 space-y-1 mb-4 text-slate-700">
            <li>قف في مكان جيد الإضاءة، والضوء أمام وجهك وليس خلفك.</li>
            <li>انزع النظارة الداكنة والكمامة، ولا يظهر أحد غيرك في الكاميرا.</li>
            <li>اتبع التعليمات: انظر للأمام، التفت قليلاً يميناً ويساراً، ثم ارمش.</li>
          </ol>
          <div className="bg-slate-50 rounded-xl p-3 text-sm mb-3">
            <b>الموافقة على معالجة البيانات البيومترية:</b> سيُحوَّل وجهك داخل موبايلك إلى بصمة رقمية (أرقام) تُحفظ مشفّرة لدى الكلية لاستخدامها في تسجيل حضورك فقط. <b>لا تُرسل ولا تُحفظ صور وجهك</b>{info.store_thumbnails ? ' (عدا صورة مصغرة جداً للعرض للمدرّس إن فعّلتها الكلية)' : ''}. يمكنك طلب حذف بصمتك في أي وقت من إدارة الكلية.
            <Link to="/privacy" className="text-brand-600 underline mr-1" target="_blank">سياسة الخصوصية</Link>
          </div>
          <Checkbox label="أوافق على معالجة بصمة وجهي لغرض تسجيل الحضور" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <Button className="w-full" size="lg" disabled={!consent} onClick={() => setStage('capture')}>ابدأ</Button>
        </Card>
      ) : stage === 'capture' ? (
        <Card>
          <FaceCapture key={attempt} steps={STEPS} captureOn={['front', 'turn_left', 'turn_right']} wantThumbnail={info.store_thumbnails}
            onDone={submit} onError={(m) => { setMsg(m); setStage('failed') }} />
        </Card>
      ) : stage === 'sending' ? (
        <Card><div className="text-center py-8"><Spinner /><p className="mt-3">جاري الحفظ…</p></div></Card>
      ) : stage === 'done' ? (
        <Card><div className="text-center py-6"><div className="text-6xl mb-3">✅</div><p className="text-xl font-bold">تم تسجيل بصمة وجهك بنجاح</p><p className="text-slate-500 mt-2">يمكنك إغلاق هذه الصفحة.</p></div></Card>
      ) : (
        <Card>
          <p className="text-red-600 text-center text-lg mb-4">{msg || 'فشل التسجيل'}</p>
          <Retry onClick={() => { setMsg(''); setAttempt(attempt + 1); setStage('capture') }} />
        </Card>
      )}
    </PublicShell>
  )
}
