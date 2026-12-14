"""جلسات الحضور: فتح/إغلاق، المسح بالباركود (مع مزامنة Offline)، التصحيح اليدوي، QR ديناميكي،
والتعرّف الجماعي على الوجوه (وضع المدرّس Kiosk) مع شاشة مراجعة."""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..audit import audit
from ..config import get_settings, public_base_url
from ..deps import Ctx, ensure_subject_access, get_or_404, staff
from ..models import (
    AttendanceRecord, AttendanceStatus, FaceTemplate, LectureSession, Student, StudentSubject, Subject, utcnow,
)
from ..security import current_window, random_token, session_qr_code
from ..services import face as face_svc
from ..services.attendance import MESSAGES, find_student_by_code, record_attendance
from .academic import get_college_settings

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


class SessionIn(BaseModel):
    subject_id: int
    date: dt.date | None = None
    lecture_no: int = Field(1, ge=1, le=20)
    title: str = ""
    duration_minutes: int = Field(90, ge=5, le=600)
    self_checkin: bool = False
    lat: float | None = None
    lng: float | None = None


def session_out(s: LectureSession, subject: Subject | None = None, counts: dict | None = None) -> dict:
    return {"id": s.id, "public_id": s.public_id, "subject_id": s.subject_id,
            "subject_name": subject.name if subject else None, "instructor_id": s.instructor_id,
            "date": s.date.isoformat(), "lecture_no": s.lecture_no, "title": s.title, "status": s.status,
            "opened_at": s.opened_at.isoformat(), "closes_at": s.closes_at.isoformat(),
            "self_checkin": s.self_checkin, "has_location": s.lat is not None,
            "present_count": (counts or {}).get(s.id, 0)}


def load_session(ctx: Ctx, session_id: int) -> LectureSession:
    s = get_or_404(ctx.db, LectureSession, session_id, "الجلسة غير موجودة")
    ensure_subject_access(ctx, s.subject_id)
    return s


def _auto_close(db, s: LectureSession):
    if s.status == "open" and s.closes_at < utcnow():
        s.status, s.closed_at = "closed", s.closes_at


@router.get("")
def list_sessions(ctx: Ctx = Depends(staff), subject_id: int | None = None, status: str | None = None,
                  limit: int = 100):
    q = select(LectureSession)
    if subject_id:
        ensure_subject_access(ctx, subject_id)
        q = q.where(LectureSession.subject_id == subject_id)
    elif not ctx.is_admin:
        from ..models import SubjectInstructor
        q = q.join(SubjectInstructor, SubjectInstructor.subject_id == LectureSession.subject_id).where(
            SubjectInstructor.user_id == ctx.user.id)
    rows = ctx.db.scalars(q.order_by(LectureSession.date.desc(), LectureSession.id.desc()).limit(min(limit, 500))).all()
    for s in rows:
        _auto_close(ctx.db, s)
    ctx.db.commit()
    if status:
        rows = [s for s in rows if s.status == status]
    subjects = {x.id: x for x in ctx.db.scalars(select(Subject).where(Subject.id.in_({s.subject_id for s in rows})))}
    counts = dict(ctx.db.execute(select(AttendanceRecord.session_id, func.count()).where(
        AttendanceRecord.session_id.in_([s.id for s in rows]),
        AttendanceRecord.status.in_(["present", "late"])).group_by(AttendanceRecord.session_id)).all())
    return [session_out(s, subjects.get(s.subject_id), counts) for s in rows]


@router.post("")
def open_session(body: SessionIn, ctx: Ctx = Depends(staff)):
    ensure_subject_access(ctx, body.subject_id)
    subject = get_or_404(ctx.db, Subject, body.subject_id, "المادة غير موجودة")
    if subject.archived:
        raise HTTPException(400, "المادة مؤرشفة")
    now = utcnow()
    s = LectureSession(public_id=random_token(12), subject_id=subject.id, instructor_id=ctx.user.id,
                       date=body.date or now.date(), lecture_no=body.lecture_no, title=body.title,
                       opened_at=now, closes_at=now + dt.timedelta(minutes=body.duration_minutes),
                       qr_secret=random_token(24), self_checkin=body.self_checkin, lat=body.lat, lng=body.lng)
    ctx.db.add(s)
    ctx.db.flush()
    audit(ctx.db, "session_opened", user=ctx.user, entity="session", entity_id=s.id,
          details={"subject_id": subject.id}, ip=ctx.ip)
    ctx.db.commit()
    return session_out(s, subject)


@router.get("/{session_id}")
def get_session(session_id: int, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    _auto_close(ctx.db, s)
    ctx.db.commit()
    subject = ctx.db.get(Subject, s.subject_id)
    return session_out(s, subject)


class SessionPatch(BaseModel):
    extend_minutes: int | None = Field(None, ge=1, le=600)
    self_checkin: bool | None = None
    title: str | None = None


@router.patch("/{session_id}")
def patch_session(session_id: int, body: SessionPatch, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    if body.extend_minutes:
        s.closes_at = max(s.closes_at, utcnow()) + dt.timedelta(minutes=body.extend_minutes)
        s.status, s.closed_at = "open", None
    if body.self_checkin is not None:
        s.self_checkin = body.self_checkin
    if body.title is not None:
        s.title = body.title
    audit(ctx.db, "session_updated", user=ctx.user, entity="session", entity_id=s.id,
          details=body.model_dump(exclude_none=True), ip=ctx.ip)
    ctx.db.commit()
    return session_out(s)


@router.post("/{session_id}/close")
def close_session(session_id: int, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    s.status, s.closed_at = "closed", utcnow()
    s.closes_at = min(s.closes_at, s.closed_at)
    audit(ctx.db, "session_closed", user=ctx.user, entity="session", entity_id=s.id, ip=ctx.ip)
    ctx.db.commit()
    return session_out(s)


@router.delete("/{session_id}")
def delete_session(session_id: int, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    ctx.db.delete(s)
    audit(ctx.db, "session_deleted", user=ctx.user, entity="session", entity_id=session_id,
          details={"subject_id": s.subject_id, "date": s.date.isoformat()}, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


@router.get("/{session_id}/roster")
def roster(session_id: int, ctx: Ctx = Depends(staff)):
    """قائمة طلبة المادة مع حالتهم — تُخزّن في IndexedDB للعمل بدون إنترنت."""
    s = load_session(ctx, session_id)
    students = ctx.db.scalars(select(Student).join(StudentSubject, StudentSubject.student_id == Student.id)
                              .where(StudentSubject.subject_id == s.subject_id).order_by(Student.full_name)).all()
    recs = {r.student_id: r for r in ctx.db.scalars(
        select(AttendanceRecord).where(AttendanceRecord.session_id == s.id))}
    out = []
    for st in students:
        r = recs.get(st.id)
        out.append({"id": st.id, "full_name": st.full_name, "student_no": st.student_no, "barcode": st.barcode,
                    "group_name": st.group_name, "face_status": st.face_status, "is_active": st.is_active,
                    "status": r.status if r else None, "method": r.method if r else None,
                    "confidence": r.confidence if r else None,
                    "scanned_at": r.scanned_at.isoformat() if r else None})
    return {"session": session_out(s, ctx.db.get(Subject, s.subject_id)), "students": out}


# ---------------- المسح بالباركود ----------------
class ScanIn(BaseModel):
    code: str = Field(min_length=1, max_length=200)
    client_uuid: str | None = Field(None, max_length=64)
    scanned_at: dt.datetime | None = None
    device_id: str | None = Field(None, max_length=80)


def _naive_utc(t: dt.datetime | None) -> dt.datetime | None:
    if t is None:
        return None
    if t.tzinfo:
        t = t.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return t


def _scan(ctx: Ctx, s: LectureSession, item: ScanIn, offline: bool) -> dict:
    if item.client_uuid:  # idempotency: إعادة إرسال نفس المسح لا تُنشئ سجلاً جديداً
        prev = ctx.db.scalar(select(AttendanceRecord).where(AttendanceRecord.client_uuid == item.client_uuid))
        if prev:
            st = ctx.db.get(Student, prev.student_id)
            return {"result": "duplicate", "message": MESSAGES["duplicate"], "client_uuid": item.client_uuid,
                    "student": {"id": st.id, "full_name": st.full_name, "student_no": st.student_no}}
    settings = get_college_settings(ctx.db)
    student = find_student_by_code(ctx.db, item.code)
    res = record_attendance(ctx.db, s, student, method="barcode", settings=settings, created_by=ctx.user.id,
                            device_id=item.device_id, client_uuid=item.client_uuid,
                            scanned_at=_naive_utc(item.scanned_at), offline=offline)
    d = res.as_dict()
    d["client_uuid"] = item.client_uuid
    return d


@router.post("/{session_id}/scan")
def scan(session_id: int, body: ScanIn, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    out = _scan(ctx, s, body, offline=False)
    ctx.db.commit()
    return out


class SyncIn(BaseModel):
    items: list[ScanIn] = Field(max_length=2000)


@router.post("/{session_id}/sync")
def sync_offline(session_id: int, body: SyncIn, ctx: Ctx = Depends(staff)):
    """مزامنة عمليات المسح المخزنة محلياً أثناء انقطاع الإنترنت."""
    s = load_session(ctx, session_id)
    results = [_scan(ctx, s, item, offline=True) for item in body.items]
    audit(ctx.db, "offline_sync", user=ctx.user, entity="session", entity_id=s.id,
          details={"count": len(results)}, ip=ctx.ip)
    ctx.db.commit()
    return {"results": results}


# ---------------- التصحيح اليدوي ----------------
class ManualIn(BaseModel):
    status: AttendanceStatus | None  # None = حذف السجل
    note: str | None = None


@router.put("/{session_id}/records/{student_id}")
def manual_set(session_id: int, student_id: int, body: ManualIn, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    st = get_or_404(ctx.db, Student, student_id, "الطالب غير موجود")
    if not ctx.db.scalar(select(StudentSubject.id).where(StudentSubject.subject_id == s.subject_id,
                                                         StudentSubject.student_id == st.id)):
        raise HTTPException(400, "الطالب غير مسجّل بالمادة")
    rec = ctx.db.scalar(select(AttendanceRecord).where(AttendanceRecord.session_id == s.id,
                                                       AttendanceRecord.student_id == st.id))
    old = rec.status if rec else None
    new = body.status.value if body.status else None
    if rec and new is None:
        ctx.db.delete(rec)
    elif rec:
        rec.status = new
        rec.created_by = ctx.user.id
    elif new:
        ctx.db.add(AttendanceRecord(session_id=s.id, student_id=st.id, status=new, method="manual",
                                    created_by=ctx.user.id, scanned_at=utcnow()))
    # سجل تدقيق: من غيّر ماذا ومتى
    audit(ctx.db, "attendance_changed", user=ctx.user, entity="attendance", entity_id=f"{s.id}:{st.id}",
          details={"from": old, "to": new, "note": body.note, "student_no": st.student_no}, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True, "status": new}


# ---------------- QR ديناميكي للحضور الذاتي ----------------
@router.get("/{session_id}/qr")
def session_qr(session_id: int, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    if not s.self_checkin or s.status != "open":
        raise HTTPException(400, "الحضور الذاتي غير مفعّل لهذه الجلسة أو الجلسة مغلقة")
    settings = get_college_settings(ctx.db)
    rot = settings.qr_rotation_seconds
    code = session_qr_code(s.qr_secret, current_window(rot))
    url = f"{public_base_url()}/checkin/{s.public_id}?t={code}"
    import time
    return {"code": code, "url": url, "rotation_seconds": rot,
            "expires_in": rot - int(time.time()) % rot}


# ---------------- وضع المدرّس (Kiosk) للتعرف الجماعي ----------------
class KioskFace(BaseModel):
    embedding: list[float] = Field(min_length=128, max_length=1024)
    real: float | None = None  # درجة anti-spoof
    client_uuid: str | None = Field(None, max_length=64)
    captured_at: dt.datetime | None = None


class KioskIn(BaseModel):
    faces: list[KioskFace] = Field(max_length=50)
    device_id: str | None = None


@router.post("/{session_id}/kiosk/identify")
def kiosk_identify(session_id: int, body: KioskIn, ctx: Ctx = Depends(staff)):
    """التعرف 1:N ضمن طلبة المادة فقط. فوق عتبة القبول → حضور تلقائي، بين العتبتين → مراجعة."""
    s = load_session(ctx, session_id)
    settings = get_college_settings(ctx.db)
    candidates = list(ctx.db.scalars(select(StudentSubject.student_id).where(
        StudentSubject.subject_id == s.subject_id)))
    results = []
    for f in body.faces:
        if f.client_uuid:
            prev = ctx.db.scalar(select(AttendanceRecord).where(AttendanceRecord.client_uuid == f.client_uuid))
            if prev:
                results.append({"result": "duplicate", "client_uuid": f.client_uuid})
                continue
        if f.real is not None and f.real < 0.3:
            results.append({"result": "spoof", "message": "وجه غير حقيقي (صورة/شاشة)", "client_uuid": f.client_uuid})
            continue
        probe = face_svc.to_vector(f.embedding)
        ranked = face_svc.identify(ctx.db, probe, candidates)
        if not ranked or ranked[0][1] < settings.review_threshold:
            results.append({"result": "unknown", "message": "غير معروف", "client_uuid": f.client_uuid,
                            "score": round(ranked[0][1], 3) if ranked else None})
            continue
        sid, score = ranked[0]
        # هامش أمان: إن كان المرشح الثاني قريباً جداً من الأول نحيل للمراجعة
        ambiguous = len(ranked) > 1 and ranked[0][1] - ranked[1][1] < 0.05
        pending = score < settings.match_threshold or ambiguous
        student = ctx.db.get(Student, sid)
        res = record_attendance(ctx.db, s, student, method="face_kiosk", settings=settings, created_by=ctx.user.id,
                                confidence=round(score, 4), device_id=body.device_id, client_uuid=f.client_uuid,
                                scanned_at=_naive_utc(f.captured_at), pending=pending, offline=True)
        d = res.as_dict()
        d.update({"score": round(score, 3), "client_uuid": f.client_uuid})
        results.append(d)
    ctx.db.commit()
    return {"results": results}


@router.get("/{session_id}/reviews")
def pending_reviews(session_id: int, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    rows = ctx.db.execute(select(AttendanceRecord, Student).join(Student, Student.id == AttendanceRecord.student_id)
                          .where(AttendanceRecord.session_id == s.id, AttendanceRecord.status == "pending")).all()
    return [{"student_id": st.id, "full_name": st.full_name, "student_no": st.student_no,
             "confidence": r.confidence, "has_photo": st.thumbnail_enc is not None,
             "scanned_at": r.scanned_at.isoformat()} for r, st in rows]


class ReviewIn(BaseModel):
    accept: bool


@router.post("/{session_id}/reviews/{student_id}")
def resolve_review(session_id: int, student_id: int, body: ReviewIn, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    rec = ctx.db.scalar(select(AttendanceRecord).where(AttendanceRecord.session_id == s.id,
                                                       AttendanceRecord.student_id == student_id,
                                                       AttendanceRecord.status == "pending"))
    if not rec:
        raise HTTPException(404, "لا توجد حالة بانتظار المراجعة")
    if body.accept:
        rec.status = "present"
        rec.created_by = ctx.user.id
    else:
        ctx.db.delete(rec)
    audit(ctx.db, "face_review", user=ctx.user, entity="attendance", entity_id=f"{s.id}:{student_id}",
          details={"accept": body.accept, "confidence": rec.confidence}, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


@router.get("/{session_id}/face-coverage")
def face_coverage(session_id: int, ctx: Ctx = Depends(staff)):
    s = load_session(ctx, session_id)
    total = ctx.db.scalar(select(func.count()).select_from(StudentSubject).where(StudentSubject.subject_id == s.subject_id))
    enrolled = ctx.db.scalar(select(func.count()).select_from(FaceTemplate).join(
        StudentSubject, StudentSubject.student_id == FaceTemplate.student_id).where(
        StudentSubject.subject_id == s.subject_id))
    return {"students": total, "face_enrolled": enrolled}
