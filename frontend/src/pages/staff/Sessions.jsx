import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Badge, Button, Card, Checkbox, Field, Input, Modal, Select, Table, fmtTime, useAction, useLoad } from '../../components/ui'
import { del, get, post, qs } from '../../lib/api'
import { useAuth } from '../../lib/auth'

export default function Sessions() {
  const { user } = useAuth()
  const nav = useNavigate()
  const subjects = useLoad(() => get('/api/subjects')).data || []
  const [subjectId, setSubjectId] = useState('')
  const { data, reload } = useLoad(() => get(`/api/sessions${qs({ subject_id: subjectId })}`), [subjectId])
  const [run, busy] = useAction()
  const [form, setForm] = useState(null)

  const open = async (e) => {
    e.preventDefault()
    let lat = null
    let lng = null
    if (form.gps && navigator.geolocation) {
      try {
        const pos = await new Promise((res, rej) => navigator.geolocation.getCurrentPosition(res, rej, { enableHighAccuracy: true, timeout: 10000 }))
        lat = pos.coords.latitude
        lng = pos.coords.longitude
      } catch { alert('تعذر تحديد الموقع؛ ستُفتح الجلسة بدون تحقق جغرافي') }
    }
    const s = await run(() => post('/api/sessions', {
      subject_id: Number(form.subject_id), date: form.date, lecture_no: Number(form.lecture_no), title: form.title,
      duration_minutes: Number(form.duration_minutes), self_checkin: form.self_checkin, lat, lng,
    }), 'تم فتح الجلسة')
    if (s) nav(`/sessions/${s.id}/live`)
  }
  const remove = async (s) => {
    if (confirm('حذف الجلسة وكل سجلات حضورها؟')) { await run(() => del(`/api/sessions/${s.id}`), 'تم الحذف'); reload() }
  }
  const today = new Date().toISOString().slice(0, 10)

  return (
    <div className="space-y-4">
      <Card title="جلسات الحضور" actions={
        <Button size="lg" onClick={() => setForm({ subject_id: subjectId || subjects[0]?.id || '', date: today, lecture_no: 1, title: '', duration_minutes: 90, self_checkin: false, gps: false })} disabled={!subjects.length}>
          + فتح جلسة
        </Button>}>
        {!subjects.length && <p className="text-amber-700 bg-amber-50 rounded-xl p-3 mb-3">{user.role === 'instructor' ? 'لا توجد مواد مسندة لك بعد. راجع مدير الكلية.' : 'أضف المواد أولاً.'}</p>}
        <Select value={subjectId} onChange={(e) => setSubjectId(e.target.value)} className="max-w-sm mb-3">
          <option value="">كل المواد</option>
          {subjects.map((s) => <option key={s.id} value={s.id}>{s.name} — {s.stage_name}</option>)}
        </Select>
        <Table rows={data || []} columns={[
          { label: 'المادة', key: 'subject_name' },
          { label: 'التاريخ', render: (s) => `${s.date} · محاضرة ${s.lecture_no}` },
          { label: 'فُتحت', render: (s) => fmtTime(s.opened_at) },
          { label: 'الحضور', key: 'present_count' },
          { label: 'الحالة', render: (s) => <Badge color={s.status === 'open' ? 'green' : 'slate'}>{s.status === 'open' ? 'مفتوحة' : 'مغلقة'}</Badge> },
          { label: '', render: (s) => (
            <div className="flex gap-1">
              <Link to={`/sessions/${s.id}/live`}><Button size="sm">{s.status === 'open' ? 'تسجيل الحضور' : 'عرض/تصحيح'}</Button></Link>
              <Button size="sm" variant="ghost" className="text-red-600" onClick={() => remove(s)}>حذف</Button>
            </div>) },
        ]} />
      </Card>
      <Modal open={!!form} onClose={() => setForm(null)} title="فتح جلسة حضور">
        {form && (
          <form onSubmit={open}>
            <Field label="المادة">
              <Select value={form.subject_id} onChange={(e) => setForm({ ...form, subject_id: e.target.value })} required>
                {subjects.map((s) => <option key={s.id} value={s.id}>{s.name} — {s.stage_name}</option>)}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="التاريخ"><Input type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} /></Field>
              <Field label="رقم المحاضرة"><Input type="number" min="1" max="20" value={form.lecture_no} onChange={(e) => setForm({ ...form, lecture_no: e.target.value })} /></Field>
            </div>
            <Field label="العنوان (اختياري)"><Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
            <Field label="مدة الصلاحية (دقيقة)"><Input type="number" min="5" max="600" value={form.duration_minutes} onChange={(e) => setForm({ ...form, duration_minutes: e.target.value })} /></Field>
            <Checkbox label="السماح بالحضور الذاتي بالوجه (QR متجدد على شاشة القاعة)" checked={form.self_checkin} onChange={(e) => setForm({ ...form, self_checkin: e.target.checked })} />
            {form.self_checkin && <Checkbox label="تسجيل موقع القاعة الآن (للتحقق الجغرافي إن كان مفعّلاً)" checked={form.gps} onChange={(e) => setForm({ ...form, gps: e.target.checked })} />}
            <Button className="w-full" size="lg" loading={busy}>فتح الجلسة</Button>
          </form>
        )}
      </Modal>
    </div>
  )
}
