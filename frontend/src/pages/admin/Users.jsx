import { useState } from 'react'
import { Badge, Button, Card, Field, Input, Modal, Select, Table, fmtDateTime, useAction, useLoad } from '../../components/ui'
import { get, patch, post } from '../../lib/api'
import { ROLE_LABEL, useAuth } from '../../lib/auth'

export default function Users() {
  const { user } = useAuth()
  const { data, reload } = useLoad(() => get('/api/users'))
  const [run, busy] = useAction()
  const [form, setForm] = useState(null)
  const [cred, setCred] = useState(null)

  const create = async (e) => {
    e.preventDefault()
    const r = await run(() => post('/api/users', form), 'تمت الإضافة')
    if (r) { setCred({ username: r.username, password: r.temporary_password }); setForm(null); reload() }
  }
  const resetPw = async (u) => {
    if (!confirm(`إعادة تعيين كلمة مرور ${u.full_name}؟`)) return
    const r = await run(() => post(`/api/users/${u.id}/reset-password`))
    if (r) setCred({ username: u.username, password: r.temporary_password })
  }
  const toggle = async (u) => { await run(() => patch(`/api/users/${u.id}`, { is_active: !u.is_active })); reload() }
  const loginUrl = `${location.origin}/c/${user.college?.slug}`

  return (
    <Card title="المدرّسون والمستخدمون" actions={<Button onClick={() => setForm({ username: '', full_name: '', role: 'instructor' })}>+ مستخدم</Button>}>
      <Table rows={data || []} columns={[
        { label: 'الاسم', key: 'full_name' },
        { label: 'اسم المستخدم', render: (u) => <code dir="ltr">{u.username}</code> },
        { label: 'الدور', render: (u) => ROLE_LABEL[u.role] },
        { label: 'آخر دخول', render: (u) => fmtDateTime(u.last_login_at) || '—' },
        { label: 'الحالة', render: (u) => <Badge color={u.is_active ? 'green' : 'red'}>{u.is_active ? 'فعّال' : 'موقوف'}</Badge> },
        { label: '', render: (u) => u.id !== user.id && (
          <div className="flex gap-1">
            <Button size="sm" variant="secondary" onClick={() => resetPw(u)}>كلمة مرور جديدة</Button>
            <Button size="sm" variant="ghost" onClick={() => toggle(u)}>{u.is_active ? 'إيقاف' : 'تفعيل'}</Button>
          </div>) },
      ]} />
      <Modal open={!!form} onClose={() => setForm(null)} title="مستخدم جديد">
        {form && (
          <form onSubmit={create}>
            <Field label="الاسم الكامل"><Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required /></Field>
            <Field label="اسم المستخدم" hint="أحرف إنكليزية وأرقام"><Input dir="ltr" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value.trim() })} required minLength={3} /></Field>
            <Field label="الدور">
              <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                <option value="instructor">مدرّس</option><option value="college_admin">مدير الكلية</option>
              </Select>
            </Field>
            <Button className="w-full" loading={busy}>إضافة</Button>
          </form>
        )}
      </Modal>
      <Modal open={!!cred} onClose={() => setCred(null)} title="بيانات الدخول (تُعرض مرة واحدة)">
        {cred && (
          <div className="space-y-2">
            <p>رابط الدخول: <code dir="ltr" className="break-all">{loginUrl}</code></p>
            <p>اسم المستخدم: <code dir="ltr">{cred.username}</code></p>
            <p>كلمة المرور المؤقتة: <code dir="ltr">{cred.password}</code></p>
            <p className="text-sm text-slate-500">سيُطلب منه تغيير كلمة المرور عند أول دخول.</p>
            <Button variant="secondary" onClick={() => navigator.clipboard?.writeText(`رابط الدخول: ${loginUrl}\nاسم المستخدم: ${cred.username}\nكلمة المرور المؤقتة: ${cred.password}`)}>نسخ كرسالة</Button>
          </div>
        )}
      </Modal>
    </Card>
  )
}
