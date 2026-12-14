import { useEffect, useState } from 'react'
import { Button, Card, Checkbox, Field, Input, useAction, useLoad } from '../../components/ui'
import { get, put } from '../../lib/api'

export default function Settings() {
  const { data } = useLoad(() => get('/api/settings'))
  const [s, setS] = useState(null)
  const [run, busy] = useAction()
  useEffect(() => { if (data) setS(data) }, [data])
  if (!s) return null
  const num = (k) => ({ type: 'number', value: s[k], onChange: (e) => setS({ ...s, [k]: e.target.value }) })
  const save = async (e) => {
    e.preventDefault()
    const body = { ...s }
    ;['absence_limit_count', 'late_after_minutes', 'gps_radius_m', 'qr_rotation_seconds'].forEach((k) => { body[k] = parseInt(body[k], 10) })
    ;['absence_limit_percent', 'match_threshold', 'review_threshold'].forEach((k) => { body[k] = parseFloat(body[k]) })
    const r = await run(() => put('/api/settings', body), 'تم حفظ الإعدادات')
    if (r) setS(r)
  }
  return (
    <form onSubmit={save} className="grid lg:grid-cols-2 gap-4">
      <Card title="الغياب والتأخير">
        <Field label="حد الغياب (عدد المحاضرات)" hint="0 = تعطيل. يظهر تحذير عند بلوغ الطالب هذا العدد"><Input min="0" {...num('absence_limit_count')} /></Field>
        <Field label="حد الغياب (نسبة %)" hint="0 = تعطيل"><Input min="0" max="100" step="0.5" {...num('absence_limit_percent')} /></Field>
        <Field label="اعتبار الطالب متأخراً بعد (دقيقة من فتح الجلسة)" hint="0 = تعطيل"><Input min="0" {...num('late_after_minutes')} /></Field>
        <Field label="صيغة الوقت في Excel (SIS)" hint="مثل %H:%M أو %I:%M %p"><Input dir="ltr" value={s.time_format} onChange={(e) => setS({ ...s, time_format: e.target.value })} /></Field>
        <Field label="صيغة التاريخ في عناوين الأعمدة" hint="مثل %Y-%m-%d أو %d/%m/%Y"><Input dir="ltr" value={s.date_format} onChange={(e) => setS({ ...s, date_format: e.target.value })} /></Field>
      </Card>
      <Card title="بصمة الوجه ومنع الغش">
        <Field label="عتبة التطابق للقبول التلقائي (0.30 – 0.95)" hint="أعلى = أمان أكثر ورفض خاطئ أكثر. الافتراضي 0.60"><Input step="0.01" min="0.3" max="0.95" {...num('match_threshold')} /></Field>
        <Field label="عتبة المراجعة اليدوية (وضع المدرّس)" hint="بين هذه القيمة وعتبة القبول تُحال الحالة للمدرّس ليقبلها أو يرفضها"><Input step="0.01" min="0.2" max="0.95" {...num('review_threshold')} /></Field>
        <Checkbox label="فحص الحيوية إلزامي (رمش/التفات + كشف الصور والشاشات)" checked={s.liveness_required} onChange={(e) => setS({ ...s, liveness_required: e.target.checked })} />
        <Field label="تجديد رمز QR للحضور الذاتي كل (ثانية)"><Input min="10" max="120" {...num('qr_rotation_seconds')} /></Field>
        <Checkbox label="ربط الطالب بجهازه (يرفض الحضور من جهاز آخر)" checked={s.device_binding} onChange={(e) => setS({ ...s, device_binding: e.target.checked })} />
        <Checkbox label="التحقق من الموقع الجغرافي (GPS)" checked={s.require_gps} onChange={(e) => setS({ ...s, require_gps: e.target.checked })} />
        {s.require_gps && <Field label="نصف قطر القاعة المسموح (متر)"><Input min="20" {...num('gps_radius_m')} /></Field>}
        <Checkbox label="حفظ صورة مصغرة للطالب (للعرض فقط، مشفّرة)" checked={s.store_thumbnails} onChange={(e) => setS({ ...s, store_thumbnails: e.target.checked })} />
      </Card>
      <div className="lg:col-span-2"><Button size="lg" loading={busy}>حفظ الإعدادات</Button></div>
    </form>
  )
}
