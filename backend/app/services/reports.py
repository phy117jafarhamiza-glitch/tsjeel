"""بناء مصفوفة الحضور (الطلبة × المحاضرات) وحساب النسب والغيابات والتحذيرات."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AttendanceRecord, CollegeSettings, LectureSession, Student, StudentSubject


def build_matrix(db: Session, subject_id: int, settings: CollegeSettings,
                 date_from: dt.date | None = None, date_to: dt.date | None = None) -> dict:
    q = select(LectureSession).where(LectureSession.subject_id == subject_id)
    if date_from:
        q = q.where(LectureSession.date >= date_from)
    if date_to:
        q = q.where(LectureSession.date <= date_to)
    sessions = db.scalars(q.order_by(LectureSession.date, LectureSession.lecture_no, LectureSession.id)).all()
    students = db.scalars(select(Student).join(StudentSubject, StudentSubject.student_id == Student.id)
                          .where(StudentSubject.subject_id == subject_id).order_by(Student.full_name)).all()
    sids = [s.id for s in sessions]
    recs = db.scalars(select(AttendanceRecord).where(AttendanceRecord.session_id.in_(sids))).all() if sids else []
    by_student: dict[int, dict[int, dict]] = {}
    for r in recs:
        by_student.setdefault(r.student_id, {})[r.session_id] = {
            "status": r.status, "scanned_at": r.scanned_at, "method": r.method, "confidence": r.confidence}

    out_students = []
    for st in students:
        records = by_student.get(st.id, {})
        present = sum(1 for r in records.values() if r["status"] in ("present", "late"))
        late = sum(1 for r in records.values() if r["status"] == "late")
        excused = sum(1 for r in records.values() if r["status"] == "excused")
        counted = len(sessions) - excused
        absent = counted - present
        percent = round(100.0 * present / counted, 1) if counted > 0 else 100.0
        absent_pct = 100.0 - percent if counted > 0 else 0.0
        warning = bool(counted) and (
            (settings.absence_limit_count and absent >= settings.absence_limit_count) or
            (settings.absence_limit_percent and absent_pct >= settings.absence_limit_percent))
        out_students.append({
            "id": st.id, "full_name": st.full_name, "student_no": st.student_no, "barcode": st.barcode,
            "group_name": st.group_name, "records": records, "present": present, "late": late, "excused": excused,
            "absent": absent, "percent": percent, "warning": bool(warning)})
    return {
        "sessions": [{"id": s.id, "date": s.date, "lecture_no": s.lecture_no, "title": s.title, "status": s.status}
                     for s in sessions],
        "students": out_students,
    }


def matrix_json(m: dict) -> dict:
    """تحويل التواريخ لنصوص لإرسالها للواجهة."""
    return {
        "sessions": [{**s, "date": s["date"].isoformat()} for s in m["sessions"]],
        "students": [{**st, "records": {str(k): {**v, "scanned_at": v["scanned_at"].isoformat()}
                                        for k, v in st["records"].items()}} for st in m["students"]],
    }
