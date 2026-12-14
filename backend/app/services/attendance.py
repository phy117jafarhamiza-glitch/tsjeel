"""منطق تسجيل الحضور المشترك بين كل الطرق (باركود، وجه-مدرّس، وجه-ذاتي، يدوي)."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import AttendanceRecord, CollegeSettings, LectureSession, Student, StudentSubject, utcnow

OFFLINE_GRACE = dt.timedelta(hours=12)  # مدة قبول المزامنة المتأخرة لمسح تم أثناء انقطاع الإنترنت


@dataclass
class RecordResult:
    result: str  # recorded | duplicate | not_enrolled | unknown | closed | pending | upgraded
    student: Student | None = None
    record: AttendanceRecord | None = None
    message: str = ""

    def as_dict(self) -> dict:
        d = {"result": self.result, "message": self.message}
        if self.student:
            d["student"] = {"id": self.student.id, "full_name": self.student.full_name,
                            "student_no": self.student.student_no, "has_photo": self.student.thumbnail_enc is not None}
        if self.record:
            d["record"] = {"status": self.record.status, "method": self.record.method,
                           "scanned_at": self.record.scanned_at.isoformat(), "confidence": self.record.confidence}
        return d


MESSAGES = {
    "recorded": "تم الحضور", "duplicate": "مسجّل مسبقاً", "not_enrolled": "غير مسجّل بالمادة",
    "unknown": "رمز غير معروف", "closed": "الجلسة مغلقة", "pending": "بانتظار تأكيد المدرّس",
    "upgraded": "تم تأكيد الحضور",
}


def session_accepts(session: LectureSession, at: dt.datetime, offline: bool = False) -> bool:
    if session.status == "open" and at <= session.closes_at:
        return True
    # مسح تم أثناء انقطاع الإنترنت قبل إغلاق الجلسة ويُزامن لاحقاً
    if offline and session.opened_at - dt.timedelta(minutes=5) <= at <= session.closes_at and \
            utcnow() - at <= OFFLINE_GRACE:
        return True
    return False


def is_enrolled(db: Session, session: LectureSession, student_id: int) -> bool:
    return db.scalar(select(StudentSubject.id).where(
        StudentSubject.subject_id == session.subject_id, StudentSubject.student_id == student_id)) is not None


def find_student_by_code(db: Session, code: str) -> Student | None:
    code = (code or "").strip()
    if not code:
        return None
    s = db.scalar(select(Student).where(Student.barcode == code))
    return s or db.scalar(select(Student).where(Student.student_no == code))


def record_attendance(db: Session, session: LectureSession, student: Student | None, *, method: str,
                      settings: CollegeSettings, created_by: int | None = None, confidence: float | None = None,
                      device_id: str | None = None, client_uuid: str | None = None,
                      scanned_at: dt.datetime | None = None, pending: bool = False,
                      offline: bool = False) -> RecordResult:
    now = utcnow()
    at = scanned_at or now
    if at > now:
        at = now  # لا نثق بساعة جهاز متقدمة
    if student is None:
        return RecordResult("unknown", message=MESSAGES["unknown"])
    if not student.is_active or not is_enrolled(db, session, student.id):
        return RecordResult("not_enrolled", student, message=MESSAGES["not_enrolled"])
    if not session_accepts(session, at, offline=offline):
        return RecordResult("closed", student, message=MESSAGES["closed"])

    existing = db.scalar(select(AttendanceRecord).where(
        AttendanceRecord.session_id == session.id, AttendanceRecord.student_id == student.id))
    if existing:
        if existing.status == "pending" and not pending:  # تأكيد لاحق بثقة أعلى/بطريقة أخرى
            existing.status = _status_for(session, at, settings)
            existing.method, existing.confidence, existing.scanned_at = method, confidence, at
            return RecordResult("upgraded", student, existing, MESSAGES["upgraded"])
        return RecordResult("duplicate", student, existing, MESSAGES["duplicate"])

    rec = AttendanceRecord(session_id=session.id, student_id=student.id, method=method, confidence=confidence,
                           device_id=device_id, client_uuid=client_uuid, created_by=created_by, scanned_at=at,
                           status="pending" if pending else _status_for(session, at, settings))
    try:
        with db.begin_nested():  # حماية من سباق تسجيلين متزامنين (قيد UNIQUE في القاعدة)
            db.add(rec)
    except IntegrityError:
        existing = db.scalar(select(AttendanceRecord).where(
            AttendanceRecord.session_id == session.id, AttendanceRecord.student_id == student.id))
        return RecordResult("duplicate", student, existing, MESSAGES["duplicate"])
    return RecordResult("pending" if pending else "recorded", student, rec,
                        MESSAGES["pending" if pending else "recorded"])


def _status_for(session: LectureSession, at: dt.datetime, settings: CollegeSettings) -> str:
    if settings.late_after_minutes and at > session.opened_at + dt.timedelta(minutes=settings.late_after_minutes):
        return "late"
    return "present"
