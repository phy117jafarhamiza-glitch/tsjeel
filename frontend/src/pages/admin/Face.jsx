import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Badge, Button, Card, Checkbox, FACE_STATUS, Field, Input, Select, Table, Textarea, fmtDateTime, useAction, useLoad, useToast } from '../../components/ui'
import { del, get, post, qs } from '../../lib/api'
import { useStages } from './Subjects'

const MSG_STUDENT = 'عزيزي الطالب {name}، لتسجيل بصمة وجهك لنظام الحضور في {college} افتح الرابط التالي من موبايلك واتبع التعليمات (أقل من دقيقة): {link}'
const MSG_GROUP = 'عزيزي الطالب {name}، لتسجيل بصمة وجهك لنظام الحضور في {college} افتح الرابط: {link} وأدخل رقمك الجامعي {student_no} ورمز التحقق {pin}'

function useCopy() {
  const toast = useToast()
  return async (text, what = 'تم النسخ') => {
    try { await navigator.clipboard.writeText(text); toast(what) } catch { window.prompt('انسخ النص:', text) }
  }
}

function downloadXlsx(b64, filename) {
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))
  const url = URL.createObjectURL(new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: filename })
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** نتيجة التوليد: الروابط على الشاشة + نسخ + واتساب + Excel */
function LinksResult({ result, onClose }) {
  const copy = useCopy()
  const { items, mode, link } = result
  const groupMsg = `لتسجيل بصمة الوجه لنظام الحضور افتح الرابط التالي من موبايلك، ثم أدخل رقمك الجامعي ورمز التحقق الخاص بك:\n${link}`
  return (
    <Card title={`الروابط الجاهزة (${items.length} طالب)`} actions={<>
      <Button size="sm" variant="secondary" onClick={() => downloadXlsx(result.xlsx_base64, result.filename)}>تنزيل Excel</Button>
      <Button size="sm" variant="ghost" onClick={onClose}>إغلاق</Button>
    </>}>
      {mode === 'group' && (
        <div className="mb-4 p-3 rounded-xl bg-brand-50 border border-brand-100">
          <p className="font-semibold mb-2">رابط المرحلة (واحد لكل الطلبة):</p>
          <div className="flex flex-wrap gap-2 items-center">
            <code dir="ltr" className="flex-1 min-w-0 break-all bg-white rounded-lg px-3 py-2 border text-sm">{link}</code>
            <Button size="sm" onClick={() => copy(link, 'تم نسخ الرابط')}>نسخ الرابط</Button>
            <a href={`https://wa.me/?text=${encodeURIComponent(groupMsg)}`} target="_blank" rel="noreferrer"
              className="rounded-xl font-semibold px-3 py-1.5 text-sm bg-emerald-600 hover:bg-emerald-700 text-white">مشاركة في مجموعة واتساب</a>
          </div>
          <p className="text-xs text-slate-600 mt-2">انشر الرابط في مجموعة المرحلة، ثم أرسل لكل طالب رمز التحقق الخاص به من الجدول أدناه (يحتاجه مع رقمه الجامعي).</p>
        </div>
      )}
      <Table rows={items} columns={[
        { label: 'الاسم', key: 'name' },
        { label: 'الرقم', key: 'student_no' },
        ...(mode === 'group' ? [{ label: 'رمز التحقق', render: (r) => <code dir="ltr" className="font-bold">{r.pin}</code> }] : []),
        { label: '', render: (r) => (
          <div className="flex flex-wrap gap-1 justify-end">
            {mode === 'student' && <Button size="sm" variant="secondary" onClick={() => copy(r.link, 'تم نسخ الرابط')}>نسخ الرابط</Button>}
            <Button size="sm" variant="secondary" onClick={() => copy(r.message, 'تم نسخ الرسالة')}>نسخ الرسالة</Button>
            <a href={r.whatsapp} target="_blank" rel="noreferrer"
              className="rounded-xl font-semibold px-3 py-1.5 text-sm bg-emerald-600 hover:bg-emerald-700 text-white"
              title={r.phone ? `إرسال إلى ${r.phone}` : 'لا يوجد رقم مسجّل: اختر المحادثة في واتساب'}>
              واتساب{r.phone ? '' : ' (اختر المحادثة)'}
            </a>
          </div>) },
      ]} />
    </Card>
  )
}

export default function FacePage() {
  const stages = useStages()
  const [f, setF] = useState({ stage_id: '', group: '', face_status: '' })
  const students = useLoad(() => get(`/api/students${qs({ ...f, page_size: 500 })}`), [f])
  const links = useLoad(() => get('/api/enroll-links'))
  const [run, busy] = useAction()
  const [opt, setOpt] = useState({ mode: 'student', expires_days: 7, max_uses: 1, only_missing: true, message: MSG_STUDENT })

  const [result, setResult] = useState(null)

  const generate = async () => {
    if (!f.stage_id) return alert('اختر المرحلة أولاً')
    const d = opt.mode === 'student'
      ? await run(() => post('/api/enroll-links/students?format=json', {
        stage_id: Number(f.stage_id), group_name: f.group || null, only_missing: opt.only_missing,
        expires_days: Number(opt.expires_days), max_uses: Number(opt.max_uses), message: opt.message }), 'تم توليد الروابط')
      : await run(() => post('/api/enroll-links/group?format=json', {
        stage_id: Number(f.stage_id), group_name: f.group || null, expires_days: Number(opt.expires_days),
        max_uses: 5000, message: opt.message }), 'تم توليد رابط المرحلة ورموز التحقق')
    if (d) setResult({ ...d, mode: opt.mode })
    links.reload()
  }
  const reset = async (s) => {
    if (confirm(`إلغاء بصمة "${s.full_name}" وطلب إعادة التسجيل؟`)) { await run(() => post(`/api/students/${s.id}/request-reenroll`), 'تم'); students.reload() }
  }
  const wipe = async (s) => {
    if (confirm(`حذف كل البيانات البيومترية للطالب "${s.full_name}" نهائياً (حق الحذف)؟`)) { await run(() => del(`/api/students/${s.id}/biometrics`), 'تم الحذف النهائي'); students.reload() }
  }
  const list = students.data?.items || []
  const counts = list.reduce((a, s) => ({ ...a, [s.face_status]: (a[s.face_status] || 0) + 1 }), {})

  return (
    <div className="space-y-4">
      <Card title="روابط تسجيل بصمة الوجه">
        <div className="grid md:grid-cols-2 gap-4">
          <div>
            <Field label="المرحلة">
              <Select value={f.stage_id} onChange={(e) => setF({ ...f, stage_id: e.target.value })}>
                <option value="">اختر…</option>
                {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
              </Select>
            </Field>
            {f.stage_id && students.data && (students.data.items || []).length === 0 && !f.face_status && (
              <p className="mb-3 text-sm text-amber-800 bg-amber-50 rounded-xl p-3">
                لا يوجد طلبة في هذه المرحلة بعد. أضفهم أولاً من صفحة <Link to="/students" className="font-semibold underline">الطلبة</Link> (إضافة يدوية أو استيراد من Excel)، ثم ارجع لتوليد الروابط.
              </p>
            )}
            <Field label="الشعبة (اختياري)"><Input value={f.group} onChange={(e) => setF({ ...f, group: e.target.value })} /></Field>
            <div className="flex gap-2 mb-3">
              <Button size="sm" variant={opt.mode === 'student' ? 'primary' : 'secondary'} onClick={() => setOpt({ ...opt, mode: 'student', message: MSG_STUDENT })}>رابط خاص لكل طالب</Button>
              <Button size="sm" variant={opt.mode === 'group' ? 'primary' : 'secondary'} onClick={() => setOpt({ ...opt, mode: 'group', message: MSG_GROUP })}>رابط واحد للمرحلة + رمز</Button>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Field label="الصلاحية (أيام)"><Input type="number" min="1" max="90" value={opt.expires_days} onChange={(e) => setOpt({ ...opt, expires_days: e.target.value })} /></Field>
              {opt.mode === 'student' && <Field label="عدد مرات الاستخدام"><Input type="number" min="1" max="10" value={opt.max_uses} onChange={(e) => setOpt({ ...opt, max_uses: e.target.value })} /></Field>}
            </div>
            {opt.mode === 'student' && <Checkbox label="فقط الطلبة الذين لم يسجلوا بعد" checked={opt.only_missing} onChange={(e) => setOpt({ ...opt, only_missing: e.target.checked })} />}
          </div>
          <div>
            <Field label="نص الرسالة (قابل للتعديل)" hint="المتغيرات: {name} {college} {link} {student_no} {pin}">
              <Textarea rows={6} value={opt.message} onChange={(e) => setOpt({ ...opt, message: e.target.value })} />
            </Field>
            <p className="text-xs text-slate-500 mb-3">تظهر الروابط هنا مع أزرار النسخ والإرسال عبر واتساب، ويمكن تنزيلها كملف Excel أيضاً. الروابط تُعرض مرة واحدة فقط ولا تُخزَّن إلا مُجزّأة، فاحفظها أو أرسلها قبل مغادرة الصفحة.</p>
            <Button className="w-full" size="lg" loading={busy} onClick={generate}>توليد الروابط</Button>
          </div>
        </div>
      </Card>

      {result && <LinksResult result={result} onClose={() => setResult(null)} />}

      <Card title="حالة بصمات الطلبة" actions={
        <Select value={f.face_status} onChange={(e) => setF({ ...f, face_status: e.target.value })} className="w-44">
          <option value="">الكل</option>
          {Object.entries(FACE_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>}>
        <div className="flex gap-2 mb-3 flex-wrap">
          {Object.entries(FACE_STATUS).map(([k, v]) => <Badge key={k} color={v.color}>{v.label}: {counts[k] || 0}</Badge>)}
        </div>
        <Table rows={list} columns={[
          { label: 'الاسم', key: 'full_name' }, { label: 'الرقم', key: 'student_no' }, { label: 'الشعبة', key: 'group_name' },
          { label: 'الحالة', render: (s) => <Badge color={FACE_STATUS[s.face_status]?.color}>{FACE_STATUS[s.face_status]?.label}</Badge> },
          { label: '', render: (s) => s.face_status === 'enrolled' && (
            <div className="flex gap-1">
              <Button size="sm" variant="secondary" onClick={() => reset(s)}>طلب إعادة</Button>
              <Button size="sm" variant="ghost" className="text-red-600" onClick={() => wipe(s)}>حذف البصمة</Button>
            </div>) },
        ]} />
      </Card>

      <Card title="الروابط المُصدرة">
        <Table rows={links.data || []} columns={[
          { label: 'النوع', render: (l) => (l.kind === 'student' ? 'طالب' : 'مرحلة') },
          { label: 'الطالب/الشعبة', render: (l) => l.student || `${stages.find((s) => s.id === l.stage_id)?.label || ''} ${l.group_name || ''}` },
          { label: 'الاستخدام', render: (l) => `${l.uses} / ${l.max_uses}` },
          { label: 'تنتهي', render: (l) => fmtDateTime(l.expires_at) },
          { label: 'الحالة', render: (l) => <Badge color={l.active ? 'green' : 'slate'}>{l.active ? 'فعّال' : 'منتهٍ'}</Badge> },
          { label: '', render: (l) => l.active && <Button size="sm" variant="ghost" className="text-red-600" onClick={async () => { await run(() => del(`/api/enroll-links/${l.id}`), 'أُلغي الرابط'); links.reload() }}>إلغاء</Button> },
        ]} />
      </Card>
    </div>
  )
}
