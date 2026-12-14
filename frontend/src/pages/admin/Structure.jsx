import { useState } from 'react'
import { Button, Card, Empty, Input, useAction, useLoad } from '../../components/ui'
import { del, get, post, put } from '../../lib/api'

export default function Structure() {
  const { data, reload } = useLoad(() => get('/api/departments'))
  const [run, busy] = useAction()
  const [dep, setDep] = useState('')
  const [stageName, setStageName] = useState({})

  const addDep = async (e) => {
    e.preventDefault()
    await run(() => post('/api/departments', { name: dep }), 'تمت إضافة القسم')
    setDep('')
    reload()
  }
  const addStage = async (d) => {
    const name = (stageName[d.id] || '').trim()
    if (!name) return
    await run(() => post('/api/stages', { department_id: d.id, name, level: d.stages.length + 1 }), 'تمت إضافة المرحلة')
    setStageName({ ...stageName, [d.id]: '' })
    reload()
  }
  const renameDep = async (d) => {
    const name = prompt('اسم القسم', d.name)
    if (name) { await run(() => put(`/api/departments/${d.id}`, { name })); reload() }
  }
  const delDep = async (d) => {
    if (confirm(`حذف القسم "${d.name}" وكل مراحله وموادها؟`)) { await run(() => del(`/api/departments/${d.id}`), 'تم الحذف'); reload() }
  }
  const renameStage = async (d, s) => {
    const name = prompt('اسم المرحلة', s.name)
    if (name) { await run(() => put(`/api/stages/${s.id}`, { department_id: d.id, name, level: s.level })); reload() }
  }
  const delStage = async (s) => {
    if (confirm(`حذف المرحلة "${s.name}" وموادها؟`)) { await run(() => del(`/api/stages/${s.id}`), 'تم الحذف'); reload() }
  }

  return (
    <div className="space-y-4">
      <Card title="الأقسام والمراحل">
        <form onSubmit={addDep} className="flex gap-2 mb-4">
          <Input placeholder="اسم قسم جديد" value={dep} onChange={(e) => setDep(e.target.value)} required />
          <Button loading={busy}>إضافة قسم</Button>
        </form>
        {data?.length === 0 && <Empty>ابدأ بإضافة قسم، ثم المراحل (الأولى، الثانية…)</Empty>}
        <div className="grid md:grid-cols-2 gap-3">
          {data?.map((d) => (
            <div key={d.id} className="border rounded-2xl p-3">
              <div className="flex items-center justify-between mb-2">
                <h3 className="font-bold">{d.name}</h3>
                <div className="flex gap-1">
                  <Button size="sm" variant="ghost" onClick={() => renameDep(d)}>تعديل</Button>
                  <Button size="sm" variant="ghost" className="text-red-600" onClick={() => delDep(d)}>حذف</Button>
                </div>
              </div>
              <ul className="space-y-1 mb-2">
                {d.stages.map((s) => (
                  <li key={s.id} className="flex items-center justify-between bg-slate-50 rounded-xl px-3 py-1.5">
                    <span>{s.name}</span>
                    <span className="flex gap-1">
                      <button className="text-sm text-brand-600" onClick={() => renameStage(d, s)}>تعديل</button>
                      <button className="text-sm text-red-600" onClick={() => delStage(s)}>حذف</button>
                    </span>
                  </li>
                ))}
              </ul>
              <div className="flex gap-2">
                <Input placeholder="مرحلة جديدة (مثلاً: المرحلة الأولى)" value={stageName[d.id] || ''}
                  onChange={(e) => setStageName({ ...stageName, [d.id]: e.target.value })}
                  onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addStage(d))} />
                <Button size="sm" variant="secondary" onClick={() => addStage(d)}>إضافة</Button>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}
