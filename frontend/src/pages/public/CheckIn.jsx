import { useEffect, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { Button, Card, Field, Input, Spinner } from '../../components/ui'
import { get, post } from '../../lib/api'
import { deviceId } from '../../lib/device'
import { PublicShell } from './Enroll'
import FaceCapture, { Retry } from './FaceCapture'

function getPosition() {
  return new Promise((res, rej) => {
    if (!navigator.geolocation) return rej(new Error('المتصفح لا يدعم تحديد الموقع'))
    navigator.geolocation.getCurrentPosition((p) => res(p.coords), () => rej(new Error('يجب السماح بالوصول للموقع')), { enableHighAccuracy: true, timeout: 15000 })
  })
}

export default function CheckIn() {
  const { publicId } = useParams()
  const [sp] = useSearchParams()
  const t = sp.get('t')
  const [info, setInfo] = useState(null)
  const [error, setError] = useState('')
  const [sno, setSno] = useState(() => localStorage.getItem('att_student_no') || '')
  const [challenge, setChallenge] = useState(null)
  const [stage, setStage] = useState('form') // form | capture | sending | done | failed
  const [msg, setMsg] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    get(`/api/public/checkin/${publicId}?t=${encodeURIComponent(t || '')}`).then(setInfo).catch((e) => setError(e.message))
  }, [publicId, t])

  const start = async (e) => {
    e?.preventDefault()
    setBusy(true)
    setMsg('')
    try {
      localStorage.setItem('att_student_no', sno.trim())
      const c = await post(`/api/public/checkin/${publicId}/challenge`, { t, student_no: sno.trim(), device_id: deviceId() })
      setChallenge(c)
      setStage('capture')
    } catch (e2) { setMsg(e2.message) } finally { setBusy(false) }
  }

  const verify = async ({ samples, liveness }) => {
    setStage('sending')
    try {
      let coords = {}
      if (info.require_gps) {
        const c = await getPosition()
        coords = { lat: c.latitude, lng: c.longitude }
      }
      const r = await post(`/api/public/checkin/${publicId}/verify`, {
        nonce: challenge.nonce, embedding: samples[samples.length - 1], liveness, device_id: deviceId(), ...coords,
      })
      setResult(r)
      setStage('done')
    } catch (e) {
      setMsg(e.message)
      setStage('failed')
    }
  }

  if (error) return <PublicShell><Card><p className="text-red-600 text-center text-lg">{error}</p></Card></PublicShell>
  if (!info) return <PublicShell><div className="flex justify-center py-16"><Spinner /></div></PublicShell>
  // الخطوات: انظر للأمام → حركات التحدي العشوائية من السيرفر → انظر للأمام (تُلتقط البصمة النهائية)
  const steps = challenge ? ['front', ...challenge.steps, 'front'] : []

  return (
    <PublicShell title={info.college}>
      <div className="text-center mb-3"><div className="text-lg font-bold">{info.subject}</div><div className="text-sm text-slate-500">{info.date} · محاضرة {info.lecture_no}</div></div>
      {stage === 'form' && (
        <Card title="تسجيل الحضور بالوجه">
          <form onSubmit={start}>
            <Field label="رقمك الجامعي"><Input dir="ltr" inputMode="numeric" value={sno} onChange={(e) => setSno(e.target.value)} required autoFocus /></Field>
            {msg && <p className="text-red-600 mb-3">{msg}</p>}
            <Button className="w-full" size="lg" loading={busy}>متابعة</Button>
          </form>
        </Card>
      )}
      {stage === 'capture' && (
        <Card>
          <p className="text-center mb-2">مرحباً <b>{challenge.student.full_name}</b> — اتبع التعليمات بسرعة (خلال دقيقتين)</p>
          <FaceCapture steps={steps} captureOn={['front']} onDone={verify} onError={(m) => { setMsg(m); setStage('failed') }} />
        </Card>
      )}
      {stage === 'sending' && <Card><div className="text-center py-8"><Spinner /><p className="mt-3">جاري التحقق…</p></div></Card>}
      {stage === 'done' && (
        <Card>
          <div className="text-center py-6">
            <div className="text-6xl mb-3">{result.result === 'duplicate' ? 'ℹ️' : '✅'}</div>
            <p className="text-2xl font-bold">{result.message}</p>
            <p className="text-slate-500 mt-2">{result.student}</p>
          </div>
        </Card>
      )}
      {stage === 'failed' && (
        <Card>
          <p className="text-red-600 text-center text-lg mb-4">{msg}</p>
          <p className="text-sm text-slate-500 text-center mb-3">إن انتهت صلاحية رمز QR فامسح الرمز المعروض حالياً على الشاشة من جديد.</p>
          <Retry onClick={() => { setMsg(''); setChallenge(null); start() }} />
        </Card>
      )}
    </PublicShell>
  )
}
