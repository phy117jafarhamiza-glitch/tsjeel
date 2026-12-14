import { useState } from 'react'
import { Bars, Card, Input, LineChart, Table, useLoad } from '../../components/ui'
import { get, qs } from '../../lib/api'

export default function Dashboard() {
  const [range, setRange] = useState({ date_from: '', date_to: '' })
  const { data } = useLoad(() => get(`/api/stats/dashboard${qs(range)}`), [range])
  const t = data?.totals || {}
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 items-center">
        <span className="font-semibold">الفترة:</span>
        <Input type="date" className="w-44" value={range.date_from} onChange={(e) => setRange({ ...range, date_from: e.target.value })} />
        <span>إلى</span>
        <Input type="date" className="w-44" value={range.date_to} onChange={(e) => setRange({ ...range, date_to: e.target.value })} />
      </div>
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        {[['الطلبة', t.students], ['المواد', t.subjects], ['المحاضرات', t.sessions], ['سجلات الحضور', t.records], ['بصمات مسجّلة', t.face_enrolled]].map(([l, v]) => (
          <div key={l} className="bg-white rounded-2xl border p-4 text-center">
            <div className="text-3xl font-bold text-brand-600">{v ?? '—'}</div>
            <div className="text-sm text-slate-500">{l}</div>
          </div>
        ))}
      </div>
      <div className="grid lg:grid-cols-2 gap-4">
        <Card title="نسبة الحضور لكل مادة"><Bars data={data?.by_subject} /></Card>
        <Card title="نسبة الحضور لكل مرحلة"><Bars data={data?.by_stage} /></Card>
      </div>
      <Card title="نسبة الحضور حسب التاريخ"><LineChart data={data?.by_date} /></Card>
      <div className="grid lg:grid-cols-2 gap-4">
        <Card title="أكثر الطلبة غياباً">
          <Table rows={data?.top_absent || []} columns={[
            { label: 'الطالب', key: 'full_name' }, { label: 'الرقم', key: 'student_no' },
            { label: 'الغيابات', render: (r) => <b className="text-red-600">{r.absent}</b> },
            { label: 'مواد متجاوزة', key: 'warnings' },
          ]} />
        </Card>
        <Card title="أسوأ وأفضل المحاضرات حضوراً">
          <h4 className="font-semibold mb-1 text-red-700">الأقل حضوراً</h4>
          <Bars data={(data?.worst_sessions || []).map((s) => ({ ...s, name: `${s.subject} ${s.date}` }))} />
          <h4 className="font-semibold mt-4 mb-1 text-emerald-700">الأعلى حضوراً</h4>
          <Bars data={(data?.best_sessions || []).map((s) => ({ ...s, name: `${s.subject} ${s.date}` }))} />
        </Card>
      </div>
    </div>
  )
}
