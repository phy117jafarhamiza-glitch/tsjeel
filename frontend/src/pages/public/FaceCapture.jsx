// مكوّن التقاط الوجه الموجَّه: ينفذ خطوات (انظر للأمام، التفت، ارمش) مع فحص الجودة،
// ويجمع البصمات (embeddings) ودرجات الحيوية. لا تُرسل أي صورة من هنا.
import { useEffect, useRef, useState } from 'react'
import { Button, Spinner } from '../../components/ui'
import { openCamera, stopCamera } from '../../lib/scanner'

export default function FaceCapture({ steps, captureOn = ['front', 'turn_left', 'turn_right'], onDone, onError, wantThumbnail }) {
  const videoRef = useRef(null)
  const [phase, setPhase] = useState('loading') // loading | running | done
  const [stepIdx, setStepIdx] = useState(0)
  const [hint, setHint] = useState('')
  const [progress, setProgress] = useState(0)
  const [labels, setLabels] = useState({})

  useEffect(() => {
    let stream
    let stopLoop
    let cancelled = false
    ;(async () => {
      try {
        const F = await import('../../lib/face')
        setLabels(F.STEP_LABEL)
        const human = await F.getHuman(2)
        stream = await openCamera(videoRef.current, 'user')
        if (cancelled) return
        setPhase('running')
        const video = videoRef.current
        const acc = F.livenessAccumulator()
        const ctx = {}
        const samples = []
        let thumb = null
        let i = 0
        let hold = 0 // إطارات متتالية صحيحة قبل قبول الخطوة (يمنع الصدفة)
        stopLoop = F.detectLoop(human, video, async (res) => {
          if (i >= steps.length) return
          const q = F.qualityCheck(res, video)
          if (q) { setHint(q); hold = 0; return }
          const face = res.face[0]
          acc.add(face)
          const step = steps[i]
          if (!F.stepDone(step, res, ctx)) { setHint(F.turnHint(step, ctx) || F.STEP_LABEL[step]); hold = 0; return }
          hold += 1
          if (step !== 'blink' && hold < 2) return
          hold = 0
          if (captureOn.includes(step)) samples.push(Array.from(face.embedding))
          if (wantThumbnail && step === 'front' && !thumb) thumb = F.thumbnail(video, face.box)
          i += 1
          setStepIdx(i)
          setProgress(Math.round((i / steps.length) * 100))
          if (navigator.vibrate) navigator.vibrate(40)
          if (i >= steps.length) {
            setPhase('done')
            stopLoop?.()
            stopCamera(stream)
            onDone({ samples, liveness: acc.summary(steps), thumbnail: thumb })
          }
        })
      } catch (e) {
        onError?.(e.name === 'NotAllowedError' ? 'يجب السماح باستخدام الكاميرا من إعدادات المتصفح' : `تعذر تشغيل الكاميرا: ${e.message}`)
      }
    })()
    return () => { cancelled = true; stopLoop?.(); stopCamera(stream) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <div className="space-y-3">
      <div className="relative mx-auto w-full max-w-sm aspect-[3/4] bg-black rounded-3xl overflow-hidden">
        <video ref={videoRef} className="mirror w-full h-full object-cover" playsInline muted />
        <div className="absolute inset-[12%] rounded-[50%] border-4 border-white/80 pointer-events-none" />
        {phase === 'loading' && (
          <div className="absolute inset-0 flex flex-col items-center justify-center text-white gap-3 bg-black/70">
            <Spinner />
            <span>جاري تحميل نموذج التعرف (مرة واحدة فقط)…</span>
          </div>
        )}
      </div>
      {phase === 'running' && (
        <>
          <div className="text-center text-2xl font-bold text-brand-700 min-h-[2.5rem]">{labels[steps[stepIdx]] || ''}</div>
          <div className="text-center text-slate-600 min-h-[1.5rem]">{hint}</div>
          <div className="h-3 bg-slate-200 rounded-full overflow-hidden"><div className="h-3 bg-emerald-500 transition-all" style={{ width: `${progress}%` }} /></div>
          <div className="flex justify-center gap-2">
            {steps.map((s, k) => <span key={k} className={`w-3 h-3 rounded-full ${k < stepIdx ? 'bg-emerald-500' : k === stepIdx ? 'bg-brand-600 animate-pulse' : 'bg-slate-300'}`} />)}
          </div>
        </>
      )}
      {phase === 'done' && <div className="text-center"><Spinner /></div>}
    </div>
  )
}

export function Retry({ onClick }) {
  return <Button variant="secondary" className="w-full" onClick={onClick}>إعادة المحاولة</Button>
}
