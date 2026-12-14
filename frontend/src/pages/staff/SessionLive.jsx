// شاشة الجلسة أثناء المحاضرة: أزرار كبيرة، تعمل على الموبايل، وتستمر بدون إنترنت.
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import QRCode from 'qrcode'
import { Badge, Button, Input, METHOD, STATUS, Spinner, fmtTime, useAction, useToast } from '../../components/ui'
import { useOnline } from '../../components/Layout'
import { api, get, patch, post, put } from '../../lib/api'
import { deviceId, feedback } from '../../lib/device'
import { enqueue, loadRoster, localLookup, pending, saveRoster, syncSession, uuid } from '../../lib/offline'
import { listenUsbScanner, openCamera, startContinuousScan, stopCamera } from '../../lib/scanner'

const RESULT_STYLE = {
  recorded: ['bg-emerald-600', 'ok'], upgraded: ['bg-emerald-600', 'ok'], duplicate: ['bg-amber-500', 'warn'],
  not_enrolled: ['bg-red-600', 'err'], unknown: ['bg-red-600', 'err'], closed: ['bg-red-600', 'err'],
  queued: ['bg-sky-600', 'ok'], pending: ['bg-amber-500', 'warn'], spoof: ['bg-red-600', 'err'],
}

function usePhoto(studentId, hasPhoto) {
  const [url, setUrl] = useState(null)
  useEffect(() => {
    if (!studentId || !hasPhoto) { setUrl(null); return undefined }
    let u
    api(`/api/students/${studentId}/photo`).then((r) => r.blob()).then((b) => { u = URL.createObjectURL(b); setUrl(u) }).catch(() => setUrl(null))
    return () => u && URL.revokeObjectURL(u)
  }, [studentId, hasPhoto])
  return url
}

function ResultFlash({ res }) {
  const photo = usePhoto(res?.student?.id, res?.student?.has_photo)
  if (!res) return <div className="rounded-2xl bg-slate-800 text-slate-300 p-5 text-center text-lg">وجّه الكاميرا نحو باركود الطالب…</div>
  const [bg] = RESULT_STYLE[res.result] || ['bg-slate-700']
  return (
    <div className={`${bg} text-white rounded-2xl p-4 flex items-center gap-4 transition`}>
      {photo && <img src={photo} alt="" className="w-16 h-16 rounded-xl object-cover" />}
      <div>
        <div className="text-2xl font-bold">{res.student?.full_name || res.code}</div>
        <div className="text-lg">{res.message}</div>
      </div>
    </div>
  )
}

// ---------------- وضع الباركود ----------------
function BarcodeMode({ session, roster, setRoster, online, onQueued }) {
  const videoRef = useRef(null)
  const [cam, setCam] = useState(false)
  const [engine, setEngine] = useState('')
  const [last, setLast] = useState(null)
  const [history, setHistory] = useState([])
  const [manual, setManual] = useState('')
  const rosterRef = useRef(roster)
  rosterRef.current = roster

  const handle = useCallback(async (code) => {
    const local = localLookup(rosterRef.current, code)
    const markLocal = () => setRoster((r) => r.map((s) => (s.id === local?.id && !s.status ? { ...s, status: 'present', method: 'barcode', scanned_at: new Date().toISOString() } : s)))
    let res
    const item = { session_id: session.id, code, client_uuid: uuid(), scanned_at: new Date().toISOString(), device_id: deviceId() }
    const queueIt = async () => {
      await enqueue({ ...item, kind: 'scan' })
      onQueued()
      if (!local) return { result: 'unknown', code, message: 'غير موجود في قائمة المادة (حُفظ للمزامنة)' }
      if (local.status) return { result: 'duplicate', student: local, message: 'مسجّل مسبقاً' }
      markLocal()
      return { result: 'queued', student: local, message: 'تم الحضور (محفوظ محلياً، سيُزامن)' }
    }
    if (!online) res = await queueIt()
    else {
      try {
        res = await post(`/api/sessions/${session.id}/scan`, { code, client_uuid: item.client_uuid, device_id: item.device_id })
        if (res.result === 'recorded') markLocal()
      } catch (e) {
        res = e.status ? { result: 'unknown', code, message: e.message } : await queueIt()
      }
    }
    feedback(RESULT_STYLE[res.result]?.[1] || 'err')
    setLast(res)
    setHistory((h) => [{ ...res, at: new Date(), code }, ...h].slice(0, 30))
  }, [online, session.id, setRoster, onQueued])

  useEffect(() => listenUsbScanner(handle), [handle])

  useEffect(() => {
    if (!cam) return undefined
    let stream
    let scan
    let cancelled = false
    ;(async () => {
      try {
        stream = await openCamera(videoRef.current)
        if (cancelled) return stopCamera(stream)
        scan = await startContinuousScan(videoRef.current, handle)
        setEngine(scan.engine)
      } catch (e) {
        alert('تعذر تشغيل الكاميرا: ' + e.message)
        setCam(false)
      }
    })()
    return () => { cancelled = true; scan?.stop(); stopCamera(stream) }
  }, [cam, handle])

  return (
    <div className="space-y-3">
      <ResultFlash res={last} />
      <div className="relative bg-black rounded-2xl overflow-hidden aspect-video max-h-[50vh] mx-auto">
        <video ref={videoRef} className="w-full h-full object-cover" playsInline muted />
        {!cam && (
          <div className="absolute inset-0 flex items-center justify-center">
            <Button size="lg" onClick={() => setCam(true)}>تشغيل الكاميرا للمسح</Button>
          </div>
        )}
        {cam && <div className="absolute inset-x-[15%] inset-y-[25%] border-4 border-white/70 rounded-2xl pointer-events-none" />}
      </div>
      <div className="flex gap-2">
        {cam && <Button variant="secondary" onClick={() => setCam(false)}>إيقاف الكاميرا</Button>}
        <form className="flex-1 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (manual.trim()) { handle(manual.trim()); setManual('') } }}>
          <Input placeholder="إدخال يدوي للباركود أو الرقم الجامعي" value={manual} onChange={(e) => setManual(e.target.value)} dir="ltr" />
          <Button>تسجيل</Button>
        </form>
      </div>
      <p className="text-xs text-slate-500">المسح متتابع تلقائياً{engine && ` (${engine})`}. قارئ الباركود USB يعمل مباشرة في هذه الصفحة.</p>
      <ul className="divide-y bg-white rounded-2xl border">
        {history.map((h, i) => (
          <li key={i} className="flex items-center justify-between px-3 py-2 text-sm">
            <span>{h.student?.full_name || h.code}</span>
            <span className="flex items-center gap-2"><Badge color={h.result === 'recorded' || h.result === 'queued' ? 'green' : h.result === 'duplicate' ? 'amber' : 'red'}>{h.message}</Badge>{h.at.toLocaleTimeString('ar-IQ')}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

// ---------------- وضع المدرّس للتعرف على الوجوه (Kiosk) ----------------
function KioskMode({ session, online, onQueued, refresh }) {
  const videoRef = useRef(null)
  const [state, setState] = useState('idle') // idle | loading | running
  const [seen, setSeen] = useState([])
  const [info, setInfo] = useState('')
  const [coverage, setCoverage] = useState(null)
  useEffect(() => { get(`/api/sessions/${session.id}/face-coverage`).then(setCoverage).catch(() => {}) }, [session.id])

  useEffect(() => {
    if (state !== 'loading' && state !== 'running') return undefined
    let stream
    let stop = false
    let timer
    ;(async () => {
      try {
        const { getHuman } = await import('../../lib/face')
        const human = await getHuman(10)
        stream = await openCamera(videoRef.current, 'environment')
        setState('running')
        const tick = async () => {
          if (stop) return
          try {
            const res = await human.detect(videoRef.current)
            const faces = (res.face || []).filter((f) => f.embedding?.length && (f.box?.[2] || 0) > 60)
            setInfo(`وجوه في الإطار: ${res.face?.length || 0}`)
            if (faces.length) {
              const payload = faces.map((f) => ({ embedding: Array.from(f.embedding), real: f.real ?? null, client_uuid: uuid() }))
              if (!navigator.onLine) {
                for (const p of payload) await enqueue({ session_id: session.id, kind: 'face', ...p })
                onQueued()
                setInfo(`حُفظت ${payload.length} بصمة محلياً للمزامنة`)
              } else {
                const r = await post(`/api/sessions/${session.id}/kiosk/identify`, { faces: payload, device_id: deviceId() })
                const known = r.results.filter((x) => x.student)
                if (known.some((x) => x.result === 'recorded' || x.result === 'upgraded')) { feedback('ok'); refresh() }
                if (r.results.some((x) => x.result === 'pending')) refresh()
                setSeen((s) => {
                  const m = new Map(s.map((x) => [x.student.id, x]))
                  known.forEach((x) => m.set(x.student.id, { ...x, at: new Date() }))
                  return [...m.values()].sort((a, b) => b.at - a.at)
                })
              }
            }
          } catch (e) { setInfo('خطأ: ' + e.message) }
          timer = setTimeout(tick, 900)
        }
        tick()
      } catch (e) {
        alert('تعذر تشغيل التعرف على الوجوه: ' + e.message)
        setState('idle')
      }
    })()
    return () => { stop = true; clearTimeout(timer); stopCamera(stream) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state === 'idle'])

  return (
    <div className="space-y-3">
      {coverage && <p className="text-sm">طلبة المادة: {coverage.students} — المسجّلة بصماتهم: <b>{coverage.face_enrolled}</b>. التعرّف يتم فقط بين طلبة هذه المادة.</p>}
      <div className="relative bg-black rounded-2xl overflow-hidden aspect-video max-h-[55vh]">
        <video ref={videoRef} className="w-full h-full object-cover" playsInline muted />
        {state === 'idle' && <div className="absolute inset-0 flex items-center justify-center"><Button size="lg" onClick={() => setState('loading')}>بدء التعرّف على الوجوه</Button></div>}
        {state === 'loading' && <div className="absolute inset-0 flex flex-col items-center justify-center text-white gap-2"><Spinner />جاري تحميل نماذج الوجه (أول مرة فقط)…</div>}
        {state === 'running' && <div className="absolute top-2 right-2 bg-black/60 text-white text-sm rounded-lg px-2 py-1">{info}</div>}
      </div>
      {state === 'running' && <Button variant="secondary" onClick={() => setState('idle')}>إيقاف</Button>}
      <div className="grid sm:grid-cols-2 gap-2">
        {seen.map((x) => (
          <div key={x.student.id} className={`rounded-xl p-3 text-white ${x.result === 'pending' ? 'bg-amber-500' : 'bg-emerald-600'}`}>
            <div className="font-bold">{x.student.full_name}</div>
            <div className="text-sm">{x.result === 'pending' ? 'ثقة منخفضة — بانتظار تأكيدك' : x.message} · تطابق {(x.score * 100).toFixed(0)}%</div>
          </div>
        ))}
      </div>
    </div>
  )
}

// ---------------- عرض QR الديناميكي للحضور الذاتي ----------------
function QrMode({ session, roster }) {
  const canvasRef = useRef(null)
  const [qr, setQr] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    let t
    const load = async () => {
      try {
        const d = await get(`/api/sessions/${session.id}/qr`)
        setQr(d)
        setErr('')
        await QRCode.toCanvas(canvasRef.current, d.url, { width: 360, margin: 1, errorCorrectionLevel: 'M' })
        t = setTimeout(load, Math.max(2, d.expires_in) * 1000)
      } catch (e) { setErr(e.message); t = setTimeout(load, 5000) }
    }
    load()
    return () => clearTimeout(t)
  }, [session.id])
  const present = roster.filter((s) => s.status === 'present' || s.status === 'late').length
  const full = () => canvasRef.current?.parentElement?.requestFullscreen?.()
  return (
    <div className="text-center space-y-3">
      {err && <p className="text-red-600">{err}</p>}
      <div className="inline-block bg-white p-4 rounded-3xl shadow" onDoubleClick={full}>
        <canvas ref={canvasRef} className="mx-auto max-w-full" />
        <div className="text-2xl font-bold mt-2">{session.subject_name}</div>
        <div className="text-lg">امسح الرمز بكاميرا موبايلك لتسجيل حضورك بالوجه</div>
        <div className="text-4xl font-bold text-brand-600 mt-2">{present} / {roster.length}</div>
        {qr && <div className="text-xs text-slate-500">يتجدد الرمز كل {qr.rotation_seconds} ثانية</div>}
      </div>
      <div><Button variant="secondary" onClick={full}>ملء الشاشة (للعرض على شاشة القاعة)</Button></div>
    </div>
  )
}

// ---------------- القائمة والتصحيح اليدوي ----------------
function RosterMode({ session, roster, reload }) {
  const [run] = useAction()
  const [q, setQ] = useState('')
  const set = async (s, status) => { await run(() => put(`/api/sessions/${session.id}/records/${s.id}`, { status })); reload() }
  const list = roster.filter((s) => !q || s.full_name.includes(q) || s.student_no.includes(q))
  return (
    <div className="space-y-2">
      <Input placeholder="بحث" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="bg-white rounded-2xl border divide-y">
        {list.map((s) => (
          <div key={s.id} className="p-3 flex flex-wrap items-center gap-2">
            <div className="flex-1 min-w-[10rem]">
              <div className="font-semibold">{s.full_name}</div>
              <div className="text-xs text-slate-500">{s.student_no} {s.scanned_at && `· ${fmtTime(s.scanned_at)}`} {s.method && `· ${METHOD[s.method]}`} {s.confidence && `· ${(s.confidence * 100).toFixed(0)}%`}</div>
            </div>
            {s.status ? <Badge color={STATUS[s.status]?.color}>{STATUS[s.status]?.label}</Badge> : <Badge color="red">غائب</Badge>}
            <div className="flex gap-1">
              {['present', 'late', 'excused'].map((st) => (
                <Button key={st} size="sm" variant={s.status === st ? 'primary' : 'secondary'} onClick={() => set(s, st)}>{STATUS[st].label}</Button>
              ))}
              <Button size="sm" variant="ghost" onClick={() => set(s, null)}>غائب</Button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function ReviewsMode({ session, onChange }) {
  const [items, setItems] = useState([])
  const [run] = useAction()
  const load = useCallback(() => get(`/api/sessions/${session.id}/reviews`).then(setItems).catch(() => {}), [session.id])
  useEffect(() => { load() }, [load])
  const resolve = async (it, accept) => { await run(() => post(`/api/sessions/${session.id}/reviews/${it.student_id}`, { accept })); load(); onChange() }
  if (!items.length) return <p className="text-center text-slate-500 py-8">لا توجد حالات بانتظار المراجعة</p>
  return (
    <div className="space-y-2">
      {items.map((it) => (
        <div key={it.student_id} className="bg-white border rounded-2xl p-3 flex items-center gap-3">
          <div className="flex-1"><div className="font-bold">{it.full_name}</div><div className="text-sm text-slate-500">{it.student_no} · تطابق {(it.confidence * 100).toFixed(0)}%</div></div>
          <Button variant="success" onClick={() => resolve(it, true)}>قبول</Button>
          <Button variant="danger" onClick={() => resolve(it, false)}>رفض</Button>
        </div>
      ))}
    </div>
  )
}

export default function SessionLive() {
  const { id } = useParams()
  const sid = Number(id)
  const online = useOnline()
  const toast = useToast()
  const [session, setSession] = useState(null)
  const [roster, setRoster] = useState([])
  const [mode, setMode] = useState('barcode')
  const [queued, setQueued] = useState(0)
  const [syncing, setSyncing] = useState(false)
  const [run] = useAction()

  const loadAll = useCallback(async () => {
    try {
      const d = await get(`/api/sessions/${sid}/roster`)
      setSession(d.session)
      setRoster(d.students)
      saveRoster(sid, { session: d.session, students: d.students })
    } catch (e) {
      const cached = await loadRoster(sid)
      if (cached) { setSession(cached.session); setRoster(cached.students); toast('وضع بدون إنترنت: تُستخدم القائمة المحفوظة', 'warn') }
      else toast(e.message, 'error')
    }
  }, [sid, toast])
  useEffect(() => { loadAll() }, [loadAll])

  const countQueued = useCallback(() => pending(sid).then((p) => setQueued(p.length)).catch(() => {}), [sid])
  const sync = useCallback(async () => {
    if (!navigator.onLine || syncing) return
    setSyncing(true)
    try {
      const r = await syncSession(sid, {
        sendScans: (items) => post(`/api/sessions/${sid}/sync`, { items }).then((x) => x.results),
        sendFaces: (faces) => post(`/api/sessions/${sid}/kiosk/identify`, { faces, device_id: deviceId() }).then((x) => x.results),
      })
      if (r.synced) { toast(`تمت مزامنة ${r.synced} عملية`); loadAll() }
    } catch { /* نعيد المحاولة لاحقاً */ } finally {
      setSyncing(false)
      countQueued()
    }
  }, [sid, syncing, toast, loadAll, countQueued])
  useEffect(() => { countQueued() }, [countQueued])
  useEffect(() => { if (online) sync() }, [online]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = setInterval(sync, 20000); return () => clearInterval(t) }, [sync])
  useEffect(() => {
    if (mode !== 'qr' && mode !== 'kiosk') return undefined
    const t = setInterval(() => navigator.onLine && loadAll(), 6000)
    return () => clearInterval(t)
  }, [mode, loadAll])

  if (!session) return <div className="flex justify-center py-16"><Spinner /></div>
  const present = roster.filter((s) => s.status === 'present' || s.status === 'late').length
  const pendingReviews = roster.filter((s) => s.status === 'pending').length
  const close = async () => { if (confirm('إغلاق الجلسة؟')) { await run(() => post(`/api/sessions/${sid}/close`), 'أُغلقت الجلسة'); loadAll() } }
  const extend = async () => { await run(() => patch(`/api/sessions/${sid}`, { extend_minutes: 15 }), 'مُددت 15 دقيقة'); loadAll() }
  const toggleSelf = async () => { await run(() => patch(`/api/sessions/${sid}`, { self_checkin: !session.self_checkin })); loadAll() }

  const tabs = [['barcode', 'باركود'], ['kiosk', 'تعرّف الوجوه'], ['qr', 'حضور ذاتي (QR)'], ['roster', `القائمة (${present}/${roster.length})`], ['reviews', `مراجعة${pendingReviews ? ` (${pendingReviews})` : ''}`]]
  return (
    <div className="min-h-screen bg-slate-100">
      <header className="bg-brand-600 text-white px-3 py-2 sticky top-0 z-20">
        <div className="max-w-5xl mx-auto flex flex-wrap items-center gap-2">
          <Link to="/sessions" className="text-xl px-1" aria-label="رجوع">→</Link>
          <div className="flex-1 min-w-0">
            <div className="font-bold truncate">{session.subject_name}</div>
            <div className="text-xs opacity-80">{session.date} · محاضرة {session.lecture_no} · حتى {fmtTime(session.closes_at)}</div>
          </div>
          <div className="text-2xl font-bold">{present}<span className="text-sm opacity-80">/{roster.length}</span></div>
          {!online && <Badge color="amber">بدون إنترنت</Badge>}
          {queued > 0 && <button onClick={sync} className="bg-sky-500 rounded-lg px-2 py-1 text-sm">{syncing ? 'مزامنة…' : `بانتظار المزامنة: ${queued}`}</button>}
          {session.status === 'open'
            ? <><button onClick={extend} className="bg-white/15 rounded-lg px-2 py-1 text-sm">+15د</button><button onClick={close} className="bg-red-500 rounded-lg px-3 py-1 text-sm">إغلاق</button></>
            : <><Badge>مغلقة</Badge><button onClick={extend} className="bg-white/15 rounded-lg px-2 py-1 text-sm">إعادة فتح</button></>}
        </div>
      </header>
      <div className="max-w-5xl mx-auto p-3">
        <div className="flex gap-1 overflow-x-auto mb-3 no-print">
          {tabs.map(([k, l]) => (
            <button key={k} onClick={() => setMode(k)} className={`whitespace-nowrap rounded-xl px-4 py-3 font-semibold ${mode === k ? 'bg-brand-600 text-white' : 'bg-white'}`}>{l}</button>
          ))}
        </div>
        {mode === 'barcode' && <BarcodeMode session={session} roster={roster} setRoster={setRoster} online={online} onQueued={countQueued} />}
        {mode === 'kiosk' && <KioskMode session={session} online={online} onQueued={countQueued} refresh={loadAll} />}
        {mode === 'qr' && (session.self_checkin
          ? <QrMode session={session} roster={roster} />
          : <div className="text-center py-8"><p className="mb-3">الحضور الذاتي غير مفعّل لهذه الجلسة.</p><Button onClick={toggleSelf}>تفعيل الحضور الذاتي</Button></div>)}
        {mode === 'roster' && <RosterMode session={session} roster={roster} reload={loadAll} />}
        {mode === 'reviews' && <ReviewsMode session={session} onChange={loadAll} />}
      </div>
    </div>
  )
}
