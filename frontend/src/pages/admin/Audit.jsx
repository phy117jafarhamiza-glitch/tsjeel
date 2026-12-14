import { useState } from 'react'
import { Button, Card, Select, Table, fmtDateTime, useLoad } from '../../components/ui'
import { get, qs } from '../../lib/api'

const ACTIONS = {
  login: 'دخول', login_failed: 'دخول فاشل', password_changed: 'تغيير كلمة مرور', attendance_changed: 'تعديل حضور',
  student_deleted: 'حذف طالب', biometrics_deleted: 'حذف بصمة', biometrics_reset: 'إلغاء بصمة', export: 'تصدير',
  export_cards: 'طباعة بطاقات', students_imported: 'استيراد طلبة', session_opened: 'فتح جلسة', session_closed: 'إغلاق جلسة',
  session_deleted: 'حذف جلسة', face_enrolled: 'تسجيل بصمة', self_checkin: 'حضور ذاتي', self_checkin_failed: 'حضور ذاتي مرفوض',
  face_review: 'مراجعة وجه', settings_updated: 'تعديل الإعدادات', user_created: 'إضافة مستخدم', subject_deleted: 'حذف مادة',
  enroll_links_created: 'توليد روابط', offline_sync: 'مزامنة دون اتصال', sis_template_uploaded: 'رفع قالب SIS',
}

export default function Audit() {
  const [action, setAction] = useState('')
  const [page, setPage] = useState(1)
  const { data } = useLoad(() => get(`/api/audit${qs({ action, page, page_size: 100 })}`), [action, page])
  const pages = data ? Math.max(1, Math.ceil(data.total / 100)) : 1
  return (
    <Card title="سجل التدقيق" actions={
      <Select value={action} onChange={(e) => { setAction(e.target.value); setPage(1) }} className="w-52">
        <option value="">كل العمليات</option>
        {Object.entries(ACTIONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </Select>}>
      <Table rows={data?.items || []} columns={[
        { label: 'الوقت', render: (r) => <span className="whitespace-nowrap">{fmtDateTime(r.created_at)}</span> },
        { label: 'المستخدم', key: 'actor' },
        { label: 'العملية', render: (r) => ACTIONS[r.action] || r.action },
        { label: 'العنصر', render: (r) => `${r.entity || ''} ${r.entity_id || ''}` },
        { label: 'التفاصيل', render: (r) => <code className="text-xs break-all">{r.details ? JSON.stringify(r.details) : ''}</code> },
        { label: 'IP', render: (r) => <code dir="ltr" className="text-xs">{r.ip}</code> },
      ]} />
      <div className="flex items-center justify-center gap-3 mt-3">
        <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>السابق</Button>
        <span>{page} / {pages}</span>
        <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>التالي</Button>
      </div>
    </Card>
  )
}
