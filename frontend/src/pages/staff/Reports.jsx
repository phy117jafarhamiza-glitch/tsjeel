import { useState } from 'react'
import { Badge, Button, Card, Field, Input, Modal, Select, Spinner, Checkbox, useAction, useLoad } from '../../components/ui'
import { api, download, get, qs } from '../../lib/api'

const CELL = { present: ['✓', 'bg-emerald-100 text-emerald-800'], late: ['م', 'bg-amber-100 text-amber-800'], excused: ['ع', 'bg-blue-100 text-blue-800'], absent: ['غ', 'bg-red-100 text-red-700'], pending: ['?', 'bg-amber-50'] }

export default function Reports() {
  const subjects = useLoad(() => get('/api/subjects')).data || []
  const [subjectId, setSubjectId] = useState('')
  const [range, setRange] = useState({ date_from: '', date_to: '' })
  const sid = subjectId || subjects[0]?.id
  const { data, loading, reload } = useLoad(() => (sid ? get(`/api/reports/subject/${sid}${qs(range)}`) : Promise.resolve(null)), [sid, range])
  const [run, busy] = useAction()
  const [onlyWarn, setOnlyWarn] = useState(false)
  const [sis, setSis] = useState(null)
  const exp = (fmt) => run(() => download(`/api/reports/subject/${sid}/export${qs({ fmt, ...range })}`))
  const subj = subjects.find((s) => s.id === Number(sid))
  const uploadSis = async (e) => {
    e.preventDefault()
    const fd = new FormData()
    fd.append('file', sis.file)
    const r = await run(() => api(`/api/subjects/${sid}/sis-template${qs({ import_students: sis.import })}`, { method: 'POST', body: fd }), 'تم رفع قالب SIS')
    if (r) { setSis(null); reload() }
  }
  const students = (data?.students || []).filter((s) => !onlyWarn || s.warning)

  return (
    <div className="space-y-4">
      <Card title="تقرير الحضور" actions={sid && <>
        <Button onClick={() => exp('sis')} loading={busy}>Excel (صيغة SIS)</Button>
        <Button variant="secondary" onClick={() => exp('pdf')}>PDF</Button>
        <Button variant="secondary" onClick={() => exp('csv')}>CSV</Button>
        <Button variant="ghost" onClick={() => setSis({ file: null, import: true })}>قالب SIS</Button>
      </>}>
        <div className="grid sm:grid-cols-4 gap-2 mb-3">
          <Select value={sid || ''} onChange={(e) => setSubjectId(e.target.value)}>
            {subjects.map((s) => <option key={s.id} value={s.id}>{s.name} — {s.stage_name}</option>)}
          </Select>
          <Input type="date" value={range.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} title="من" />
          <Input type="date" value={range.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} title="إلى" />
          <Checkbox label="المتجاوزون لحد الغياب فقط" checked={onlyWarn} onChange={(e) => setOnlyWarn(e.target.checked)} />
        </div>
        {subj?.has_sis_template && <p className="text-sm text-emerald-700 mb-2">يُصدَّر إلى قالب SIS المرفوع: {subj.sis_template_name}</p>}
        {data && <p className="text-sm text-slate-500 mb-2">حد الغياب: {data.limits.count} محاضرات أو {data.limits.percent}% · الصفوف الملوّنة بالأحمر تجاوزت الحد · م = متأخر، ع = بعذر، غ = غائب</p>}
        {loading ? <div className="flex justify-center py-8"><Spinner /></div> : data && (
          <div className="overflow-auto max-h-[70vh] border rounded-xl">
            <table className="text-sm border-collapse">
              <thead className="sticky top-0 bg-slate-100 z-10">
                <tr>
                  <th className="px-2 py-2 sticky right-0 bg-slate-100 text-right min-w-[12rem]">الطالب</th>
                  {data.sessions.map((s) => <th key={s.id} className="px-1 py-2 whitespace-nowrap font-normal text-xs">{s.date.slice(5)}<br />م{s.lecture_no}</th>)}
                  <th className="px-2">حضور</th><th className="px-2">غياب</th><th className="px-2">%</th>
                </tr>
              </thead>
              <tbody>
                {students.map((st) => (
                  <tr key={st.id} className={`border-t ${st.warning ? 'bg-red-50' : ''}`}>
                    <td className={`px-2 py-1 sticky right-0 ${st.warning ? 'bg-red-50' : 'bg-white'}`}>
                      <div className="font-semibold">{st.full_name}</div><div className="text-xs text-slate-500">{st.student_no}</div>
                    </td>
                    {data.sessions.map((s) => {
                      const r = st.records[s.id]
                      const [sym, cls] = CELL[r?.status || 'absent']
                      return <td key={s.id} className="p-0.5 text-center"><span className={`inline-block w-7 h-7 leading-7 rounded-lg ${cls}`} title={r ? new Date(r.scanned_at + 'Z').toLocaleTimeString('ar-IQ') : 'غائب'}>{sym}</span></td>
                    })}
                    <td className="text-center font-semibold">{st.present}</td>
                    <td className="text-center font-semibold text-red-700">{st.absent}</td>
                    <td className="text-center">{st.warning ? <Badge color="red">{st.percent}%</Badge> : `${st.percent}%`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!students.length && <p className="text-center text-slate-500 py-6">لا يوجد طلبة</p>}
          </div>
        )}
      </Card>
      <Modal open={!!sis} onClose={() => setSis(null)} title="قالب SIS للمادة">
        {sis && (
          <form onSubmit={uploadSis}>
            <p className="text-sm text-slate-600 mb-3">ارفع ملف Excel الخاص بالمادة من نظام SIS. سيُستورد منه الطلبة، وعند التصدير يُكتب وقت حضور كل محاضرة في نفس الملف.</p>
            <Field label="الملف"><Input type="file" accept=".xlsx" onChange={(e) => setSis({ ...sis, file: e.target.files[0] })} required /></Field>
            <Checkbox label="استيراد الطلبة وربطهم بالمادة" checked={sis.import} onChange={(e) => setSis({ ...sis, import: e.target.checked })} />
            <Button className="w-full" loading={busy}>رفع</Button>
          </form>
        )}
      </Modal>
    </div>
  )
}
