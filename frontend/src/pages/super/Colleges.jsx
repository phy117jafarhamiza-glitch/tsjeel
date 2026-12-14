import { useState } from 'react'
import { Badge, Button, Card, Field, Input, Modal, Table, useAction, useLoad } from '../../components/ui'
import { get, patch, post } from '../../lib/api'

function CopyBox({ label, value }) {
  const [ok, setOk] = useState(false)
  return (
    <div className="mb-3">
      <div className="text-sm font-semibold mb-1">{label}</div>
      <div className="flex gap-2">
        <code className="flex-1 bg-slate-100 rounded-lg p-2 text-xs break-all" dir="ltr">{value}</code>
        <Button size="sm" variant="secondary" onClick={() => { navigator.clipboard?.writeText(value); setOk(true) }}>{ok ? '✓' : 'نسخ'}</Button>
      </div>
    </div>
  )
}

export default function Colleges() {
  const { data, reload } = useLoad(() => get('/api/super/colleges'))
  const stats = useLoad(() => get('/api/super/stats'))
  const [run, busy] = useAction()
  const [form, setForm] = useState(null)
  const [created, setCreated] = useState(null)
  const [edit, setEdit] = useState(null)

  const create = async (e) => {
    e.preventDefault()
    const r = await run(() => post('/api/super/colleges', { ...form, max_students: Number(form.max_students) }), 'تم إنشاء الكلية')
    if (r) { setCreated(r); setForm(null); reload(); stats.reload() }
  }
  const toggle = (c) => run(() => patch(`/api/super/colleges/${c.id}`, { is_active: !c.is_active }), c.is_active ? 'تم إيقاف الكلية' : 'تم تفعيل الكلية').then(reload)
  const reset = async (c) => {
    if (!confirm(`إعادة تعيين حساب مدير "${c.name}"؟ ستُلغى كلمة المرور الحالية.`)) return
    const r = await run(() => post(`/api/super/colleges/${c.id}/reset-admin`))
    if (r) setCreated({ ...r, college: c, login_url: c.link })
  }
  const saveEdit = async (e) => {
    e.preventDefault()
    await run(() => patch(`/api/super/colleges/${edit.id}`, { name: edit.name, max_students: Number(edit.max_students) }), 'تم الحفظ')
    setEdit(null)
    reload()
  }
  const s = stats.data || {}
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        {[['الكليات', s.colleges], ['الفعّالة', s.active_colleges], ['الطلبة', s.students], ['الجلسات', s.sessions], ['بصمات الوجه', s.face_enrolled]].map(([l, v]) => (
          <div key={l} className="bg-white rounded-2xl border p-4 text-center"><div className="text-2xl font-bold text-brand-600">{v ?? '—'}</div><div className="text-sm text-slate-500">{l}</div></div>
        ))}
      </div>
      <Card title="الكليات" actions={<Button onClick={() => setForm({ name: '', slug: '', max_students: 5000, admin_username: 'admin', admin_full_name: 'مدير الكلية' })}>+ كلية جديدة</Button>}>
        <p className="text-sm text-slate-500 mb-3">تظهر هنا إحصاءات عامة فقط. لا يمكن لمطوّر النظام الاطلاع على أسماء الطلبة أو سجلاتهم.</p>
        <Table rows={data || []} columns={[
          { label: 'الكلية', render: (c) => <div><div className="font-semibold">{c.name}</div><div className="text-xs text-slate-500" dir="ltr">/c/{c.slug}</div></div> },
          { label: 'الحالة', render: (c) => <Badge color={c.is_active ? 'green' : 'red'}>{c.is_active ? 'فعّالة' : 'موقوفة'}</Badge> },
          { label: 'الطلبة', render: (c) => `${c.stats.students} / ${c.max_students}` },
          { label: 'المواد', render: (c) => c.stats.subjects },
          { label: 'الجلسات', render: (c) => c.stats.sessions },
          { label: 'البصمات', render: (c) => c.stats.face_enrolled },
          { label: 'المستخدمون', render: (c) => c.stats.users },
          { label: '', render: (c) => (
            <div className="flex flex-wrap gap-1">
              <Button size="sm" variant="secondary" onClick={() => setEdit({ ...c })}>تعديل</Button>
              <Button size="sm" variant={c.is_active ? 'danger' : 'success'} onClick={() => toggle(c)}>{c.is_active ? 'إيقاف' : 'تفعيل'}</Button>
              <Button size="sm" variant="ghost" onClick={() => reset(c)}>حساب المدير</Button>
            </div>) },
        ]} />
      </Card>

      <Modal open={!!form} onClose={() => setForm(null)} title="إضافة كلية">
        {form && (
          <form onSubmit={create}>
            <Field label="اسم الكلية"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></Field>
            <Field label="المعرّف في الرابط (slug)" hint="أحرف إنكليزية صغيرة وأرقام وشرطات، مثل: eng-baghdad">
              <Input dir="ltr" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '') })} required />
            </Field>
            <Field label="الحد الأقصى لعدد الطلبة"><Input type="number" min="1" value={form.max_students} onChange={(e) => setForm({ ...form, max_students: e.target.value })} /></Field>
            <Field label="اسم مستخدم المدير"><Input dir="ltr" value={form.admin_username} onChange={(e) => setForm({ ...form, admin_username: e.target.value })} required /></Field>
            <Button className="w-full" loading={busy}>إنشاء</Button>
          </form>
        )}
      </Modal>

      <Modal open={!!created} onClose={() => setCreated(null)} title={`بيانات دخول: ${created?.college?.name || ''}`}>
        {created && (
          <div>
            <p className="bg-amber-50 text-amber-800 rounded-xl p-3 mb-3 text-sm">تُعرض كلمة المرور المؤقتة مرة واحدة فقط. أرسل للكلية إما (أ) الرابط واسم المستخدم وكلمة المرور المؤقتة، أو (ب) رابط التفعيل المباشر (صالح 7 أيام ولمرة واحدة).</p>
            <CopyBox label="رابط دخول الكلية" value={created.login_url} />
            <CopyBox label="اسم المستخدم" value={created.admin_username} />
            <CopyBox label="كلمة المرور المؤقتة" value={created.temporary_password} />
            <CopyBox label="رابط التفعيل المباشر" value={created.setup_link} />
            <CopyBox label="رسالة جاهزة" value={`أهلاً بكم في نظام حضور الطلبة.\nرابط التفعيل (اختر كلمة مرور وابدأ مباشرة): ${created.setup_link}\nأو ادخل من: ${created.login_url}\nاسم المستخدم: ${created.admin_username}\nكلمة المرور المؤقتة: ${created.temporary_password}`} />
          </div>
        )}
      </Modal>

      <Modal open={!!edit} onClose={() => setEdit(null)} title="تعديل الكلية">
        {edit && (
          <form onSubmit={saveEdit}>
            <Field label="الاسم"><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="الحد الأقصى للطلبة"><Input type="number" value={edit.max_students} onChange={(e) => setEdit({ ...edit, max_students: e.target.value })} /></Field>
            <Button className="w-full" loading={busy}>حفظ</Button>
          </form>
        )}
      </Modal>
    </div>
  )
}
