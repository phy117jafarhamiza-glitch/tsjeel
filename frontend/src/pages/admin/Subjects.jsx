import { useMemo, useState } from 'react'
import { Badge, Button, Card, Checkbox, Field, Input, Modal, Select, Table, Textarea, useAction, useLoad } from '../../components/ui'
import { api, del, get, post, put, qs } from '../../lib/api'

export function useStages() {
  const { data } = useLoad(() => get('/api/departments'))
  return useMemo(() => (data || []).flatMap((d) => d.stages.map((s) => ({ ...s, label: `${d.name} — ${s.name}` }))), [data])
}

const thisYear = () => {
  const d = new Date()
  const y = d.getMonth() >= 8 ? d.getFullYear() : d.getFullYear() - 1
  return `${y}-${y + 1}`
}

export default function Subjects() {
  const stages = useStages()
  const instructors = useLoad(() => get('/api/instructors')).data || []
  const [archived, setArchived] = useState(false)
  const [stageFilter, setStageFilter] = useState('')
  const { data, reload } = useLoad(() => get(`/api/subjects${qs({ include_archived: archived, stage_id: stageFilter })}`), [archived, stageFilter])
  const [run, busy] = useAction()
  const [edit, setEdit] = useState(null)
  const [bulk, setBulk] = useState(null)
  const [enroll, setEnroll] = useState(null)
  const [sis, setSis] = useState(null)

  const save = async (e) => {
    e.preventDefault()
    const body = { ...edit, stage_id: Number(edit.stage_id), semester: Number(edit.semester) }
    const ok = await run(() => (edit.id ? put(`/api/subjects/${edit.id}`, body) : post('/api/subjects', body)), 'تم الحفظ')
    if (ok) { setEdit(null); reload() }
  }
  const remove = async (s) => {
    if (confirm(`حذف المادة "${s.name}" نهائياً مع كل جلساتها وسجلات حضورها؟ (يمكنك أرشفتها بدلاً من ذلك)`)) {
      await run(() => del(`/api/subjects/${s.id}`), 'تم الحذف')
      reload()
    }
  }
  const archive = async (s) => {
    await run(() => put(`/api/subjects/${s.id}`, { ...s, archived: !s.archived }), s.archived ? 'أُعيدت المادة' : 'تمت الأرشفة')
    reload()
  }
  const doBulk = async (e) => {
    e.preventDefault()
    let r
    if (bulk.mode === 'text') {
      r = await run(() => post('/api/subjects/bulk-text', { stage_id: Number(bulk.stage_id), semester: Number(bulk.semester), academic_year: bulk.academic_year, text: bulk.text }))
    } else {
      const fd = new FormData()
      fd.append('file', bulk.file)
      r = await run(() => api(`/api/subjects/bulk-excel${qs({ stage_id: bulk.stage_id, semester: bulk.semester, academic_year: bulk.academic_year })}`, { method: 'POST', body: fd }))
    }
    if (r) {
      alert(`أُضيفت ${r.created} مادة.` + (r.skipped_duplicates.length ? `\nموجودة مسبقاً: ${r.skipped_duplicates.join('، ')}` : ''))
      setBulk(null)
      reload()
    }
  }
  const doEnroll = async (e) => {
    e.preventDefault()
    const r = await run(() => post('/api/students/subjects', { subject_id: enroll.subject.id, stage_id: Number(enroll.stage_id), group_name: enroll.group || null, remove: enroll.remove }))
    if (r) { alert(`${enroll.remove ? 'أُزيل' : 'أُضيف'} ${r.changed} طالب`); setEnroll(null); reload() }
  }
  const uploadSis = async (e) => {
    e.preventDefault()
    const fd = new FormData()
    fd.append('file', sis.file)
    const r = await run(() => api(`/api/subjects/${sis.subject.id}/sis-template${qs({ import_students: sis.import })}`, { method: 'POST', body: fd }))
    if (r) {
      alert(`تم حفظ القالب.\nطلبة جدد: ${r.students_created}\nرُبطوا بالمادة: ${r.students_enrolled}` + (r.errors.length ? `\nصفوف بها أخطاء: ${r.errors.length}` : ''))
      setSis(null)
      reload()
    }
  }
  const newSubject = () => setEdit({ name: '', code: '', stage_id: stageFilter || stages[0]?.id || '', semester: 1, academic_year: thisYear(), instructor_ids: [], archived: false })
  const instName = (id) => instructors.find((i) => i.id === id)?.full_name || '—'

  return (
    <div className="space-y-4">
      <Card title="مواد الكلية" actions={<>
        <Button onClick={newSubject} disabled={!stages.length}>+ مادة</Button>
        <Button variant="secondary" onClick={() => setBulk({ mode: 'text', stage_id: stageFilter || stages[0]?.id, semester: 1, academic_year: thisYear(), text: '' })} disabled={!stages.length}>إدخال دفعة</Button>
      </>}>
        {!stages.length && <p className="text-amber-700 bg-amber-50 rounded-xl p-3 mb-3">أضف الأقسام والمراحل أولاً من صفحة "الأقسام والمراحل".</p>}
        <div className="flex flex-wrap gap-3 items-center mb-3">
          <Select value={stageFilter} onChange={(e) => setStageFilter(e.target.value)} className="max-w-xs">
            <option value="">كل المراحل</option>
            {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </Select>
          <Checkbox label="إظهار المؤرشفة" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
        </div>
        <Table rows={data || []} rowClass={(s) => (s.archived ? 'opacity-60' : '')} columns={[
          { label: 'المادة', render: (s) => <div><div className="font-semibold">{s.name}</div>{s.code && <div className="text-xs text-slate-500">{s.code}</div>}</div> },
          { label: 'المرحلة', key: 'stage_name' },
          { label: 'الفصل', render: (s) => (s.semester === 1 ? 'الأول' : s.semester === 2 ? 'الثاني' : 'صيفي') },
          { label: 'السنة', key: 'academic_year' },
          { label: 'المدرّس', render: (s) => s.instructor_ids.map(instName).join('، ') || <Badge color="amber">غير مُسند</Badge> },
          { label: 'الطلبة', key: 'students_count' },
          { label: 'قالب SIS', render: (s) => (s.has_sis_template ? <Badge color="green" >{s.sis_template_name}</Badge> : <Badge>افتراضي</Badge>) },
          { label: '', render: (s) => (
            <div className="flex flex-wrap gap-1">
              <Button size="sm" variant="secondary" onClick={() => setEdit({ ...s, code: s.code || '' })}>تعديل</Button>
              <Button size="sm" variant="secondary" onClick={() => setEnroll({ subject: s, stage_id: s.stage_id, group: '', remove: false })}>الطلبة</Button>
              <Button size="sm" variant="secondary" onClick={() => setSis({ subject: s, file: null, import: true })}>قالب SIS</Button>
              <Button size="sm" variant="ghost" onClick={() => archive(s)}>{s.archived ? 'استعادة' : 'أرشفة'}</Button>
              <Button size="sm" variant="ghost" className="text-red-600" onClick={() => remove(s)}>حذف</Button>
            </div>) },
        ]} />
      </Card>

      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? 'تعديل مادة' : 'مادة جديدة'}>
        {edit && (
          <form onSubmit={save}>
            <Field label="اسم المادة"><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} required /></Field>
            <Field label="الرمز (اختياري)"><Input dir="ltr" value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
            <Field label="المرحلة">
              <Select value={edit.stage_id} onChange={(e) => setEdit({ ...edit, stage_id: e.target.value })} required>
                {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="الفصل">
                <Select value={edit.semester} onChange={(e) => setEdit({ ...edit, semester: e.target.value })}>
                  <option value={1}>الأول</option><option value={2}>الثاني</option><option value={3}>صيفي</option>
                </Select>
              </Field>
              <Field label="السنة الدراسية"><Input dir="ltr" value={edit.academic_year} onChange={(e) => setEdit({ ...edit, academic_year: e.target.value })} /></Field>
            </div>
            <Field label="المدرّس المسؤول">
              <div className="max-h-40 overflow-auto border rounded-xl p-2">
                {instructors.map((i) => (
                  <Checkbox key={i.id} label={i.full_name} checked={edit.instructor_ids.includes(i.id)}
                    onChange={(e) => setEdit({ ...edit, instructor_ids: e.target.checked ? [...edit.instructor_ids, i.id] : edit.instructor_ids.filter((x) => x !== i.id) })} />
                ))}
              </div>
            </Field>
            <Button className="w-full" loading={busy}>حفظ</Button>
          </form>
        )}
      </Modal>

      <Modal open={!!bulk} onClose={() => setBulk(null)} title="إدخال مواد دفعة واحدة">
        {bulk && (
          <form onSubmit={doBulk}>
            <div className="flex gap-2 mb-3">
              <Button type="button" size="sm" variant={bulk.mode === 'text' ? 'primary' : 'secondary'} onClick={() => setBulk({ ...bulk, mode: 'text' })}>لصق قائمة</Button>
              <Button type="button" size="sm" variant={bulk.mode === 'excel' ? 'primary' : 'secondary'} onClick={() => setBulk({ ...bulk, mode: 'excel' })}>ملف Excel</Button>
            </div>
            <Field label="المرحلة">
              <Select value={bulk.stage_id} onChange={(e) => setBulk({ ...bulk, stage_id: e.target.value })}>
                {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="الفصل"><Select value={bulk.semester} onChange={(e) => setBulk({ ...bulk, semester: e.target.value })}><option value={1}>الأول</option><option value={2}>الثاني</option></Select></Field>
              <Field label="السنة"><Input dir="ltr" value={bulk.academic_year} onChange={(e) => setBulk({ ...bulk, academic_year: e.target.value })} /></Field>
            </div>
            {bulk.mode === 'text' ? (
              <Field label="المواد" hint="سطر لكل مادة. لإضافة رمز: اسم المادة | الرمز">
                <Textarea rows={8} value={bulk.text} onChange={(e) => setBulk({ ...bulk, text: e.target.value })} placeholder={'برمجة الحاسوب | CS101\nالرياضيات\nاللغة الإنكليزية'} required />
              </Field>
            ) : (
              <Field label="ملف Excel" hint="العمود الأول: اسم المادة، الثاني (اختياري): الرمز">
                <Input type="file" accept=".xlsx" onChange={(e) => setBulk({ ...bulk, file: e.target.files[0] })} required />
              </Field>
            )}
            <Button className="w-full" loading={busy}>إضافة</Button>
          </form>
        )}
      </Modal>

      <Modal open={!!enroll} onClose={() => setEnroll(null)} title={`طلبة مادة: ${enroll?.subject.name}`}>
        {enroll && (
          <form onSubmit={doEnroll}>
            <p className="text-sm text-slate-500 mb-3">أضف كل طلبة مرحلة (أو شعبة محددة) إلى المادة دفعة واحدة. يمكن أيضاً الربط عند الاستيراد من Excel.</p>
            <Field label="المرحلة">
              <Select value={enroll.stage_id} onChange={(e) => setEnroll({ ...enroll, stage_id: e.target.value })}>
                {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
              </Select>
            </Field>
            <Field label="الشعبة (اختياري)"><Input value={enroll.group} onChange={(e) => setEnroll({ ...enroll, group: e.target.value })} placeholder="مثلاً A — اتركه فارغاً لكل الشعب" /></Field>
            <Checkbox label="إزالة هؤلاء الطلبة من المادة بدلاً من إضافتهم" checked={enroll.remove} onChange={(e) => setEnroll({ ...enroll, remove: e.target.checked })} />
            <Button className="w-full" variant={enroll.remove ? 'danger' : 'primary'} loading={busy}>{enroll.remove ? 'إزالة' : 'إضافة للمادة'}</Button>
          </form>
        )}
      </Modal>

      <Modal open={!!sis} onClose={() => setSis(null)} title={`قالب SIS: ${sis?.subject.name}`}>
        {sis && (
          <form onSubmit={uploadSis}>
            <p className="text-sm text-slate-600 mb-3">ارفع ملف Excel الأصلي من نظام معلومات الطلبة (SIS) لهذه المادة — نفس الملف الذي كنت تستخدمه في التطبيق القديم. عند التصدير سيُملأ هذا الملف نفسه: عمود لكل محاضرة ووقت الحضور في خلية الطالب، دون تغيير بقية الأعمدة.</p>
            <Field label="ملف SIS (xlsx)"><Input type="file" accept=".xlsx" onChange={(e) => setSis({ ...sis, file: e.target.files[0] })} required /></Field>
            <Checkbox label="استيراد الطلبة من الملف وربطهم بالمادة" checked={sis.import} onChange={(e) => setSis({ ...sis, import: e.target.checked })} />
            <div className="flex gap-2">
              <Button className="flex-1" loading={busy}>رفع</Button>
              {sis.subject.has_sis_template && <Button type="button" variant="danger" onClick={async () => { await run(() => del(`/api/subjects/${sis.subject.id}/sis-template`), 'أُزيل القالب'); setSis(null); reload() }}>إزالة القالب</Button>}
            </div>
          </form>
        )}
      </Modal>
    </div>
  )
}
