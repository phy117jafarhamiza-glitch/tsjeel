import { useState } from 'react'
import { Badge, Button, Card, Checkbox, FACE_STATUS, Field, Input, Modal, Select, Table, useAction, useLoad } from '../../components/ui'
import { api, del, download, get, post, put, qs } from '../../lib/api'
import { useStages } from './Subjects'

function ImportWizard({ onClose, onDone, stages }) {
  const subjects = useLoad(() => get('/api/subjects')).data || []
  const [run, busy] = useAction()
  const [file, setFile] = useState(null)
  const [defStage, setDefStage] = useState('')
  const [preview, setPreview] = useState(null)
  const [subjectIds, setSubjectIds] = useState([])
  const [showOnlyErrors, setShowOnlyErrors] = useState(false)

  const doPreview = async (e) => {
    e.preventDefault()
    const fd = new FormData()
    fd.append('file', file)
    const r = await run(() => api(`/api/students/import/preview${qs({ default_stage_id: defStage })}`, { method: 'POST', body: fd }))
    if (r) setPreview(r)
  }
  const commit = async () => {
    const r = await run(() => post(`/api/students/import/${preview.import_id}/commit`, { subject_ids: subjectIds }))
    if (r) { alert(`تم الحفظ: ${r.created} جديد، ${r.updated} تحديث، ${r.enrolled} ربط بمواد، ${r.skipped} صف متجاوز`); onDone() }
  }
  const rows = preview ? preview.rows.filter((r) => !showOnlyErrors || r.errors.length) : []
  return (
    <Modal open onClose={onClose} title="استيراد الطلبة من Excel" wide>
      {!preview ? (
        <form onSubmit={doPreview}>
          <p className="text-sm text-slate-600 mb-3">الأعمدة المعروفة: <b>الاسم، الرقم الجامعي، المرحلة، الشعبة، الباركود، الهاتف</b>. يكفي عمود الاسم مع الرقم الجامعي أو الباركود. يمكن أن يحتوي الملف صفوف عناوين قبل جدول الأسماء.
            <button type="button" className="text-brand-600 underline mr-1" onClick={() => download('/api/students/import/template')}>تنزيل نموذج</button></p>
          <Field label="ملف Excel (xlsx)"><Input type="file" accept=".xlsx" onChange={(e) => setFile(e.target.files[0])} required /></Field>
          <Field label="المرحلة الافتراضية" hint="تُستخدم للصفوف التي لا تحتوي عمود مرحلة">
            <Select value={defStage} onChange={(e) => setDefStage(e.target.value)}>
              <option value="">—</option>
              {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </Select>
          </Field>
          <Button className="w-full" loading={busy}>معاينة قبل الحفظ</Button>
        </form>
      ) : (
        <div>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 mb-3 text-center">
            {[['الصفوف', preview.total, 'slate'], ['صالحة', preview.valid, 'green'], ['جديد', preview.to_create, 'blue'], ['تحديث', preview.to_update, 'amber'], ['أخطاء', preview.errors, 'red']].map(([l, v, c]) => (
              <div key={l} className="border rounded-xl p-2"><div className="text-xl font-bold">{v}</div><Badge color={c}>{l}</Badge></div>
            ))}
          </div>
          <Checkbox label="عرض الصفوف التي فيها أخطاء فقط" checked={showOnlyErrors} onChange={(e) => setShowOnlyErrors(e.target.checked)} />
          <div className="max-h-80 overflow-auto border rounded-xl mb-3">
            <Table rowKey="row" rows={rows} rowClass={(r) => (r.errors.length ? 'bg-red-50' : r.warnings.length ? 'bg-amber-50' : '')} columns={[
              { label: 'صف', key: 'row' }, { label: 'الاسم', key: 'full_name' }, { label: 'الرقم', key: 'student_no' },
              { label: 'الباركود', key: 'barcode' }, { label: 'الشعبة', key: 'group_name' },
              { label: 'العملية', render: (r) => (r.errors.length ? <Badge color="red">لن يُحفظ</Badge> : r.action === 'create' ? <Badge color="blue">جديد</Badge> : <Badge color="amber">تحديث</Badge>) },
              { label: 'ملاحظات', render: (r) => <div className="text-xs">{[...r.errors, ...r.warnings].join(' — ')}</div> },
            ]} />
          </div>
          <Field label="ربط كل الطلبة المستوردين بالمواد (اختياري)">
            <div className="max-h-32 overflow-auto border rounded-xl p-2 grid sm:grid-cols-2">
              {subjects.map((s) => <Checkbox key={s.id} label={`${s.name} (${s.stage_name})`} checked={subjectIds.includes(s.id)}
                onChange={(e) => setSubjectIds(e.target.checked ? [...subjectIds, s.id] : subjectIds.filter((x) => x !== s.id))} />)}
            </div>
          </Field>
          <div className="flex gap-2">
            <Button className="flex-1" onClick={commit} loading={busy} disabled={!preview.valid}>حفظ {preview.valid} طالب</Button>
            <Button variant="secondary" onClick={() => setPreview(null)}>ملف آخر</Button>
          </div>
        </div>
      )}
    </Modal>
  )
}

export default function Students() {
  const stages = useStages()
  const [f, setF] = useState({ q: '', stage_id: '', group: '', face_status: '', page: 1 })
  const { data, reload } = useLoad(() => get(`/api/students${qs({ ...f, page_size: 50 })}`), [f])
  const [run, busy] = useAction()
  const [edit, setEdit] = useState(null)
  const [importing, setImporting] = useState(false)
  const [selected, setSelected] = useState([])
  const [move, setMove] = useState(null)

  const save = async (e) => {
    e.preventDefault()
    const body = { ...edit, stage_id: edit.stage_id ? Number(edit.stage_id) : null, barcode: edit.barcode || null }
    const ok = await run(() => (edit.id ? put(`/api/students/${edit.id}`, body) : post('/api/students', body)), 'تم الحفظ')
    if (ok) { setEdit(null); reload() }
  }
  const remove = async (s) => {
    if (confirm(`حذف الطالب "${s.full_name}" وكل سجلات حضوره وبصمته نهائياً؟`)) { await run(() => del(`/api/students/${s.id}`), 'تم الحذف'); reload() }
  }
  const doMove = async (e) => {
    e.preventDefault()
    await run(() => post('/api/students/move', { student_ids: selected, stage_id: Number(move.stage_id), group_name: move.group || null }), 'تم النقل')
    setMove(null)
    setSelected([])
    reload()
  }
  const items = data?.items || []
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1
  const toggleSel = (id) => setSelected(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id])

  return (
    <div className="space-y-4">
      <Card title={`الطلبة (${data?.total ?? '…'})`} actions={<>
        <Button onClick={() => setEdit({ full_name: '', student_no: '', barcode: '', stage_id: f.stage_id || '', group_name: '', phone: '', is_active: true })}>+ طالب</Button>
        <Button variant="secondary" onClick={() => setImporting(true)}>استيراد Excel</Button>
        <Button variant="secondary" onClick={() => run(() => download(`/api/students/cards.pdf${qs({ stage_id: f.stage_id, group: f.group, ids: selected.join(',') })}`))}>طباعة البطاقات</Button>
        <Button variant="ghost" onClick={async () => { const r = await run(() => post('/api/students/generate-barcodes')); if (r) { alert(`تم توليد ${r.generated} باركود`); reload() } }}>توليد باركود للناقص</Button>
      </>}>
        <div className="grid sm:grid-cols-4 gap-2 mb-3">
          <Input placeholder="بحث بالاسم أو الرقم أو الباركود" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} />
          <Select value={f.stage_id} onChange={(e) => setF({ ...f, stage_id: e.target.value, page: 1 })}>
            <option value="">كل المراحل</option>
            {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </Select>
          <Input placeholder="الشعبة" value={f.group} onChange={(e) => setF({ ...f, group: e.target.value, page: 1 })} />
          <Select value={f.face_status} onChange={(e) => setF({ ...f, face_status: e.target.value, page: 1 })}>
            <option value="">كل حالات البصمة</option>
            {Object.entries(FACE_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </Select>
        </div>
        {selected.length > 0 && (
          <div className="flex items-center gap-2 mb-3 bg-brand-50 rounded-xl p-2">
            <span>محدد: {selected.length}</span>
            <Button size="sm" onClick={() => setMove({ stage_id: stages[0]?.id, group: '' })}>نقل لمرحلة</Button>
            <Button size="sm" variant="ghost" onClick={() => setSelected([])}>إلغاء التحديد</Button>
          </div>
        )}
        <Table rows={items} columns={[
          { label: <input type="checkbox" className="w-4 h-4" checked={items.length > 0 && items.every((s) => selected.includes(s.id))} onChange={(e) => setSelected(e.target.checked ? [...new Set([...selected, ...items.map((s) => s.id)])] : [])} />,
            key: 'sel', render: (s) => <input type="checkbox" className="w-4 h-4" checked={selected.includes(s.id)} onChange={() => toggleSel(s.id)} /> },
          { label: 'الاسم', key: 'full_name' },
          { label: 'الرقم الجامعي', key: 'student_no' },
          { label: 'الباركود', render: (s) => <code dir="ltr">{s.barcode}</code> },
          { label: 'المرحلة', key: 'stage_name' },
          { label: 'الشعبة', key: 'group_name' },
          { label: 'البصمة', render: (s) => <Badge color={FACE_STATUS[s.face_status]?.color}>{FACE_STATUS[s.face_status]?.label}</Badge> },
          { label: '', render: (s) => (
            <div className="flex gap-1">
              <Button size="sm" variant="secondary" onClick={() => setEdit({ ...s, barcode: s.barcode || '', phone: s.phone || '', stage_id: s.stage_id || '' })}>تعديل</Button>
              <Button size="sm" variant="ghost" className="text-red-600" onClick={() => remove(s)}>حذف</Button>
            </div>) },
        ]} />
        <div className="flex items-center justify-center gap-3 mt-3">
          <Button size="sm" variant="secondary" disabled={f.page <= 1} onClick={() => setF({ ...f, page: f.page - 1 })}>السابق</Button>
          <span>{f.page} / {pages}</span>
          <Button size="sm" variant="secondary" disabled={f.page >= pages} onClick={() => setF({ ...f, page: f.page + 1 })}>التالي</Button>
        </div>
      </Card>

      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit?.id ? 'تعديل طالب' : 'طالب جديد'}>
        {edit && (
          <form onSubmit={save}>
            <Field label="الاسم الكامل"><Input value={edit.full_name} onChange={(e) => setEdit({ ...edit, full_name: e.target.value })} required /></Field>
            <Field label="الرقم الجامعي"><Input dir="ltr" value={edit.student_no} onChange={(e) => setEdit({ ...edit, student_no: e.target.value })} required /></Field>
            <Field label="الباركود" hint="اتركه فارغاً ليُولَّد تلقائياً"><Input dir="ltr" value={edit.barcode} onChange={(e) => setEdit({ ...edit, barcode: e.target.value })} /></Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="المرحلة">
                <Select value={edit.stage_id} onChange={(e) => setEdit({ ...edit, stage_id: e.target.value })}>
                  <option value="">—</option>
                  {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </Select>
              </Field>
              <Field label="الشعبة"><Input value={edit.group_name} onChange={(e) => setEdit({ ...edit, group_name: e.target.value })} /></Field>
            </div>
            <Field label="الهاتف (لإرسال رابط واتساب)"><Input dir="ltr" value={edit.phone} onChange={(e) => setEdit({ ...edit, phone: e.target.value })} placeholder="9647xxxxxxxxx" /></Field>
            <Checkbox label="فعّال" checked={edit.is_active} onChange={(e) => setEdit({ ...edit, is_active: e.target.checked })} />
            <Button className="w-full" loading={busy}>حفظ</Button>
          </form>
        )}
      </Modal>

      <Modal open={!!move} onClose={() => setMove(null)} title={`نقل ${selected.length} طالب`}>
        {move && (
          <form onSubmit={doMove}>
            <Field label="إلى المرحلة">
              <Select value={move.stage_id} onChange={(e) => setMove({ ...move, stage_id: e.target.value })}>
                {stages.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
              </Select>
            </Field>
            <Field label="الشعبة الجديدة (اختياري)"><Input value={move.group} onChange={(e) => setMove({ ...move, group: e.target.value })} /></Field>
            <Button className="w-full" loading={busy}>نقل</Button>
          </form>
        )}
      </Modal>

      {importing && <ImportWizard stages={stages} onClose={() => setImporting(false)} onDone={() => { setImporting(false); reload() }} />}
    </div>
  )
}
