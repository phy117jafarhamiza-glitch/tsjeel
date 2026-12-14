"""بصمة الوجه: روابط التسجيل (لكل طالب أو لكل مرحلة/شعبة)، صفحة التسجيل العامة، والحضور الذاتي."""
import base64
import datetime as dt
import math
import random
import secrets

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings, public_base_url
from ..db import get_db
from ..deps import Ctx, client_ip, college_admin, get_or_404, rate_limit, staff
from ..models import (
    College, EnrollmentLink, FaceTemplate, LectureSession, LivenessChallenge, Stage, Student, StudentSubject,
    Subject, utcnow,
)
from ..security import (
    encrypt_bytes, encrypt_embeddings, hash_password, random_token, sha256, verify_password, verify_session_qr,
)
from ..services import excel_io
from ..services import face as face_svc
from ..services.attendance import record_attendance
from ..tenancy import set_tenant
from .academic import get_college_settings

router = APIRouter(tags=["face"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DEFAULT_MESSAGE = ("عزيزي الطالب {name}، لتسجيل بصمة وجهك لنظام الحضور في {college} افتح الرابط التالي من "
                   "موبايلك واتبع التعليمات (أقل من دقيقة): {link}")
GROUP_MESSAGE = ("عزيزي الطالب {name}، لتسجيل بصمة وجهك لنظام الحضور في {college} افتح الرابط: {link} "
                 "وأدخل رقمك الجامعي {student_no} ورمز التحقق {pin}")


# ======================= توليد الروابط (مدير/مدرّس) =======================
class StudentLinksIn(BaseModel):
    student_ids: list[int] | None = None
    stage_id: int | None = None
    group_name: str | None = None
    only_missing: bool = True       # فقط من لم يسجل بصمته بعد
    expires_days: int = Field(7, ge=1, le=90)
    max_uses: int = Field(1, ge=1, le=10)
    message: str = DEFAULT_MESSAGE


class GroupLinkIn(BaseModel):
    stage_id: int
    group_name: str | None = None
    expires_days: int = Field(7, ge=1, le=90)
    max_uses: int = Field(500, ge=1, le=5000)
    message: str = GROUP_MESSAGE


def _wa(phone: str | None, text: str) -> str:
    if not phone:
        return ""
    from urllib.parse import quote
    digits = "".join(ch for ch in phone if ch.isdigit())
    return f"https://wa.me/{digits}?text={quote(text)}" if digits else ""


def _format_message(template: str, s: Student, college: College, link: str, pin: str) -> str:
    """نص الرسالة يكتبه المستخدم: متغير مجهول أو قوس ناقص لا يُسقط العملية كلها."""
    values = {"name": s.full_name, "college": college.name, "link": link, "student_no": s.student_no, "pin": pin}
    try:
        msg = template.format(**values)
    except (KeyError, IndexError, ValueError):
        msg = template
        for k, v in values.items():
            msg = msg.replace("{" + k + "}", str(v or ""))
    return msg if link in msg else f"{msg}\n{link}"  # الرابط موجود دائماً حتى لو حُذف {link} من النص


def _wa_share(text: str) -> str:
    """رابط واتساب بدون رقم: يفتح واتساب ليختار المستخدم المحادثة أو المجموعة."""
    from urllib.parse import quote
    return f"https://wa.me/?text={quote(text)}"


def _links_response(fmt: str, headers: list[str], rows: list[list], items: list[dict], sheet: str,
                    filename: str, link: str | None = None):
    """xlsx (افتراضي، للتوافق) أو json: الروابط للعرض على الشاشة + ملف Excel نفسه مضمّناً (base64)."""
    data = excel_io.simple_xlsx(headers, rows, sheet)
    if fmt == "json":
        import base64
        return {"link": link, "count": len(items), "items": items, "filename": filename,
                "xlsx_base64": base64.b64encode(data).decode()}
    h = {"Content-Disposition": f"attachment; filename={filename}", "X-Count": str(len(rows))}
    if link:
        h["X-Link"] = link
    return Response(data, media_type=XLSX, headers=h)


def _select_students(ctx: Ctx, ids, stage_id, group, only_missing):
    q = select(Student).where(Student.is_active)
    if ids:
        q = q.where(Student.id.in_(ids))
    elif stage_id:
        q = q.where(Student.stage_id == stage_id)
        if group:
            q = q.where(Student.group_name == group)
    else:
        raise HTTPException(400, "حدد الطلبة أو المرحلة")
    if only_missing:
        q = q.where(Student.face_status != "enrolled")
    return ctx.db.scalars(q.order_by(Student.full_name)).all()


@router.post("/api/enroll-links/students")
def create_student_links(body: StudentLinksIn, format: str = "xlsx", ctx: Ctx = Depends(college_admin)):
    """رابط خاص لكل طالب (token عشوائي طويل). الروابط تُعرض مرة واحدة ولا تُخزّن إلا مُجزّأة."""
    students = _select_students(ctx, body.student_ids, body.stage_id, body.group_name, body.only_missing)
    if not students:
        raise HTTPException(400, "لا يوجد طلبة بحاجة لرابط (ربما سجّلوا جميعاً، أو المرحلة/الشعبة فارغة)")
    college = ctx.db.get(College, ctx.college_id)
    base = public_base_url()
    exp = utcnow() + dt.timedelta(days=body.expires_days)
    rows, items = [], []
    for s in students:
        raw = random_token(32)
        ctx.db.add(EnrollmentLink(token_hash=sha256(raw), kind="student", student_id=s.id, expires_at=exp,
                                  max_uses=body.max_uses, created_by=ctx.user.id))
        link = f"{base}/enroll/{raw}"
        msg = _format_message(body.message, s, college, link, "")
        wa = _wa(s.phone, msg)
        rows.append([s.full_name, s.student_no, s.group_name, s.phone or "", link, msg, wa])
        items.append({"name": s.full_name, "student_no": s.student_no, "group": s.group_name, "phone": s.phone,
                      "link": link, "message": msg, "whatsapp": wa or _wa_share(msg)})
    audit(ctx.db, "enroll_links_created", user=ctx.user, details={"count": len(rows), "kind": "student"}, ip=ctx.ip)
    ctx.db.commit()
    return _links_response(format, ["الاسم", "الرقم الجامعي", "الشعبة", "الهاتف", "الرابط", "الرسالة", "رابط واتساب"],
                           rows, items, "روابط التسجيل", "enroll_links.xlsx")


@router.post("/api/enroll-links/group")
def create_group_link(body: GroupLinkIn, format: str = "xlsx", ctx: Ctx = Depends(college_admin)):
    """رابط واحد للمرحلة/الشعبة: يدخل منه الطالب برقمه الجامعي + رمز تحقق (PIN) يُولَّد لكل طالب."""
    stage = get_or_404(ctx.db, Stage, body.stage_id, "المرحلة غير موجودة")
    students = _select_students(ctx, None, stage.id, body.group_name, False)
    if not students:
        raise HTTPException(400, "لا يوجد طلبة في هذه المرحلة/الشعبة")
    college = ctx.db.get(College, ctx.college_id)
    raw = random_token(24)
    ctx.db.add(EnrollmentLink(token_hash=sha256(raw), kind="group", stage_id=stage.id, group_name=body.group_name,
                              expires_at=utcnow() + dt.timedelta(days=body.expires_days), max_uses=body.max_uses,
                              created_by=ctx.user.id))
    link = f"{public_base_url()}/enroll/{raw}"
    rows, items = [], []
    for s in students:
        pin = f"{secrets.randbelow(10**6):06d}"
        s.pin_hash = hash_password(pin)
        msg = _format_message(body.message, s, college, link, pin)
        wa = _wa(s.phone, msg)
        rows.append([s.full_name, s.student_no, s.group_name, pin, s.phone or "", link, msg, wa])
        items.append({"name": s.full_name, "student_no": s.student_no, "group": s.group_name, "phone": s.phone,
                      "pin": pin, "link": link, "message": msg, "whatsapp": wa or _wa_share(msg)})
    audit(ctx.db, "enroll_links_created", user=ctx.user,
          details={"count": len(rows), "kind": "group", "stage_id": stage.id}, ip=ctx.ip)
    ctx.db.commit()
    return _links_response(format, ["الاسم", "الرقم الجامعي", "الشعبة", "رمز التحقق", "الهاتف", "الرابط", "الرسالة",
                                    "رابط واتساب"], rows, items, "رابط المرحلة", "group_link.xlsx", link=link)


@router.get("/api/enroll-links")
def list_links(ctx: Ctx = Depends(college_admin)):
    rows = ctx.db.scalars(select(EnrollmentLink).order_by(EnrollmentLink.id.desc()).limit(500)).all()
    names = {s.id: s.full_name for s in ctx.db.scalars(
        select(Student).where(Student.id.in_({r.student_id for r in rows if r.student_id})))}
    now = utcnow()
    return [{"id": r.id, "kind": r.kind, "student": names.get(r.student_id), "stage_id": r.stage_id,
             "group_name": r.group_name, "expires_at": r.expires_at.isoformat(), "uses": r.uses,
             "max_uses": r.max_uses, "active": not r.revoked and r.expires_at > now and r.uses < r.max_uses}
            for r in rows]


@router.delete("/api/enroll-links/{link_id}")
def revoke_link(link_id: int, ctx: Ctx = Depends(college_admin)):
    link = get_or_404(ctx.db, EnrollmentLink, link_id, "الرابط غير موجود")
    link.revoked = True
    audit(ctx.db, "enroll_link_revoked", user=ctx.user, entity="enroll_link", entity_id=link.id, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


# ======================= صفحة تسجيل الوجه (عامة للطالب) =======================
def _resolve_link(db: Session, token: str) -> EnrollmentLink:
    set_tenant(db, None, system=True)
    link = db.scalar(select(EnrollmentLink).where(EnrollmentLink.token_hash == sha256(token)))
    if not link or link.revoked or link.expires_at < utcnow() or link.uses >= link.max_uses:
        raise HTTPException(404, "الرابط غير صالح أو منتهي الصلاحية. اطلب رابطاً جديداً من الكلية")
    college = db.get(College, link.college_id)
    if not college or not college.is_active:
        raise HTTPException(403, "الكلية موقوفة")
    set_tenant(db, link.college_id)  # كل ما بعده مقيد بكلية الرابط
    return link


def _ticket(student_id: int, college_id: int, link_id: int) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    return jwt.encode({"sid": student_id, "cid": college_id, "lid": link_id, "type": "enroll",
                       "exp": now + dt.timedelta(minutes=20)}, get_settings().jwt_secret, algorithm="HS256")


@router.get("/api/public/enroll/{token}")
def enroll_info(token: str, request: Request, db: Session = Depends(get_db)):
    rate_limit(db, f"enroll-info:{client_ip(request)}", 60, 300)
    link = _resolve_link(db, token)
    college = db.get(College, link.college_id)
    settings = get_college_settings(db)
    out = {"college": college.name, "kind": link.kind, "store_thumbnails": settings.store_thumbnails,
           "liveness_required": settings.liveness_required}
    if link.kind == "student":
        st = db.scalar(select(Student).where(Student.id == link.student_id))
        out["student"] = {"full_name": st.full_name, "student_no": st.student_no, "face_status": st.face_status}
        out["ticket"] = _ticket(st.id, college.id, link.id)
    db.commit()
    return out


class IdentifyIn(BaseModel):
    student_no: str
    pin: str


@router.post("/api/public/enroll/{token}/identify")
def enroll_identify(token: str, body: IdentifyIn, request: Request, db: Session = Depends(get_db)):
    """رابط المرحلة: الطالب يدخل رقمه الجامعي + رمز التحقق."""
    rate_limit(db, f"enroll-id:{client_ip(request)}", 10, 600)
    link = _resolve_link(db, token)
    if link.kind != "group":
        raise HTTPException(400, "رابط غير صحيح")
    q = select(Student).where(Student.student_no == body.student_no.strip(), Student.stage_id == link.stage_id)
    if link.group_name:
        q = q.where(Student.group_name == link.group_name)
    st = db.scalar(q)
    if not st or not st.pin_hash or not verify_password(body.pin.strip(), st.pin_hash):
        raise HTTPException(401, "الرقم الجامعي أو رمز التحقق غير صحيح")
    return {"student": {"full_name": st.full_name, "student_no": st.student_no, "face_status": st.face_status},
            "ticket": _ticket(st.id, link.college_id, link.id)}


class EnrollSubmit(BaseModel):
    ticket: str
    consent: bool
    samples: list[list[float]] = Field(min_length=3, max_length=8)
    liveness: dict | None = None
    thumbnail_jpeg_b64: str | None = Field(None, max_length=60_000)
    device_id: str | None = Field(None, max_length=80)


@router.post("/api/public/enroll/{token}/submit")
def enroll_submit(token: str, body: EnrollSubmit, request: Request, db: Session = Depends(get_db)):
    rate_limit(db, f"enroll-submit:{client_ip(request)}", 15, 600)
    link = _resolve_link(db, token)
    try:
        t = jwt.decode(body.ticket, get_settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "انتهت مهلة التسجيل، افتح الرابط من جديد")
    if t.get("type") != "enroll" or t.get("lid") != link.id or t.get("cid") != link.college_id:
        raise HTTPException(401, "بيانات غير صالحة")
    if not body.consent:
        raise HTTPException(400, "يجب الموافقة على معالجة البيانات البيومترية")
    settings = get_college_settings(db)
    ok, why = face_svc.check_liveness(body.liveness, None, settings.liveness_required)
    if not ok:
        raise HTTPException(400, why)
    vecs = face_svc.validate_enrollment(body.samples)
    st = db.scalar(select(Student).where(Student.id == t["sid"]))
    if not st:
        raise HTTPException(404, "الطالب غير موجود")
    ft = db.scalar(select(FaceTemplate).where(FaceTemplate.student_id == st.id))
    if ft is None:
        ft = FaceTemplate(student_id=st.id, embedding_encrypted=b"", dim=0, samples=0, version="",
                          consent_at=utcnow())
        db.add(ft)
    ft.embedding_encrypted = encrypt_embeddings(vecs, st.id)
    ft.dim, ft.samples, ft.version, ft.consent_at = vecs.shape[1], vecs.shape[0], face_svc.MODEL_VERSION, utcnow()
    st.face_status = "enrolled"
    if body.device_id:
        st.device_id = body.device_id
    if settings.store_thumbnails and body.thumbnail_jpeg_b64:
        try:
            img = base64.b64decode(body.thumbnail_jpeg_b64.split(",")[-1])
            if img[:3] == b"\xff\xd8\xff" and len(img) < 40_000:
                st.thumbnail_enc = encrypt_bytes(img, aad=f"thumb:{st.id}".encode())
        except ValueError:
            pass
    link.uses += 1
    audit(db, "face_enrolled", college_id=link.college_id, actor=f"student:{st.student_no}",
          entity="student", entity_id=st.id, details={"samples": int(vecs.shape[0])}, ip=client_ip(request))
    db.commit()
    return {"ok": True, "message": "تم تسجيل بصمة وجهك بنجاح"}


# ======================= الحضور الذاتي للطالب =======================
STEPS = ["turn_left", "turn_right", "blink"]


def _resolve_session(db: Session, public_id: str) -> LectureSession:
    set_tenant(db, None, system=True)
    s = db.scalar(select(LectureSession).where(LectureSession.public_id == public_id))
    if not s:
        raise HTTPException(404, "الجلسة غير موجودة")
    college = db.get(College, s.college_id)
    if not college or not college.is_active:
        raise HTTPException(403, "الكلية موقوفة")
    set_tenant(db, s.college_id)
    if s.status != "open" or s.closes_at < utcnow():
        raise HTTPException(410, "الجلسة مغلقة")
    if not s.self_checkin:
        raise HTTPException(403, "الحضور الذاتي غير مفعّل لهذه الجلسة")
    return s


def _haversine_m(lat1, lng1, lat2, lng2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


@router.get("/api/public/checkin/{public_id}")
def checkin_info(public_id: str, t: str, request: Request, db: Session = Depends(get_db)):
    rate_limit(db, f"checkin-info:{client_ip(request)}", 60, 300)
    s = _resolve_session(db, public_id)
    settings = get_college_settings(db)
    if not verify_session_qr(s.qr_secret, t, settings.qr_rotation_seconds):
        raise HTTPException(403, "رمز QR منتهي. امسح الرمز المعروض حالياً على الشاشة")
    subj = db.scalar(select(Subject).where(Subject.id == s.subject_id))
    college = db.get(College, s.college_id)
    db.commit()
    return {"college": college.name, "subject": subj.name, "date": s.date.isoformat(), "lecture_no": s.lecture_no,
            "require_gps": settings.require_gps and s.lat is not None, "liveness_required": settings.liveness_required}


class ChallengeIn(BaseModel):
    t: str
    student_no: str = Field(min_length=1, max_length=50)
    device_id: str | None = Field(None, max_length=80)


@router.post("/api/public/checkin/{public_id}/challenge")
def checkin_challenge(public_id: str, body: ChallengeIn, request: Request, db: Session = Depends(get_db)):
    rate_limit(db, f"checkin-ch:{client_ip(request)}", 20, 300)
    s = _resolve_session(db, public_id)
    settings = get_college_settings(db)
    if not verify_session_qr(s.qr_secret, body.t, settings.qr_rotation_seconds):
        raise HTTPException(403, "رمز QR منتهي. امسح الرمز المعروض حالياً على الشاشة")
    st = db.scalar(select(Student).where(Student.student_no == body.student_no.strip()))
    if not st or not db.scalar(select(StudentSubject.id).where(StudentSubject.student_id == st.id,
                                                               StudentSubject.subject_id == s.subject_id)):
        raise HTTPException(404, "رقمك غير مسجّل في هذه المادة")
    if st.face_status != "enrolled":
        raise HTTPException(400, "لم تسجّل بصمة وجهك بعد. راجع الكلية للحصول على رابط التسجيل")
    if settings.device_binding and st.device_id and body.device_id != st.device_id:
        raise HTTPException(403, "هذا الجهاز غير مرتبط بحسابك. استخدم جهازك المسجّل أو راجع المدرّس")
    steps = random.sample(STEPS, 2) if settings.liveness_required else []
    nonce = random_token(24)
    db.add(LivenessChallenge(nonce=nonce, session_id=s.id, student_id=st.id, steps=steps,
                             expires_at=utcnow() + dt.timedelta(seconds=120)))
    db.commit()
    return {"nonce": nonce, "steps": steps, "student": {"full_name": st.full_name}, "expires_in": 120}


class VerifyIn(BaseModel):
    nonce: str
    embedding: list[float] = Field(min_length=128, max_length=1024)
    liveness: dict | None = None
    lat: float | None = None
    lng: float | None = None
    device_id: str | None = Field(None, max_length=80)


@router.post("/api/public/checkin/{public_id}/verify")
def checkin_verify(public_id: str, body: VerifyIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    rate_limit(db, f"checkin-v:{ip}", 20, 300)
    s = _resolve_session(db, public_id)
    settings = get_college_settings(db)
    ch = db.scalar(select(LivenessChallenge).where(LivenessChallenge.nonce == body.nonce,
                                                   LivenessChallenge.session_id == s.id))
    if not ch or ch.used or ch.expires_at < utcnow():
        raise HTTPException(403, "انتهت مهلة التحقق، أعد المحاولة")
    ch.used = True  # استخدام مرة واحدة
    st = db.scalar(select(Student).where(Student.id == ch.student_id))

    def fail(msg, code=403):
        audit(db, "self_checkin_failed", college_id=s.college_id, actor=f"student:{st.student_no}",
              entity="session", entity_id=s.id, details={"reason": msg}, ip=ip)
        db.commit()
        raise HTTPException(code, msg)

    ok, why = face_svc.check_liveness(body.liveness, ch.steps, settings.liveness_required)
    if not ok:
        fail(why)
    if settings.require_gps and s.lat is not None:
        if body.lat is None or body.lng is None:
            fail("يجب السماح بالوصول للموقع الجغرافي")
        if _haversine_m(s.lat, s.lng, body.lat, body.lng) > settings.gps_radius_m:
            fail("موقعك خارج نطاق القاعة")
    if settings.device_binding:
        if st.device_id and body.device_id != st.device_id:
            fail("هذا الجهاز غير مرتبط بحسابك")
        if not st.device_id and body.device_id:
            st.device_id = body.device_id
    tmpl = face_svc.load_template(db, st.id)
    if tmpl is None:
        fail("لا توجد بصمة وجه مسجلة", 400)
    probe = face_svc.to_vector(body.embedding)
    if tmpl.shape[1] != probe.shape[0]:
        fail("إصدار البصمة غير متوافق، أعد تسجيل وجهك", 400)
    score = face_svc.similarity(probe, tmpl)
    if score < settings.match_threshold:
        fail("لم يتطابق الوجه مع البصمة المسجلة")
    res = record_attendance(db, s, st, method="face_self", settings=settings, confidence=round(score, 4),
                            device_id=body.device_id)
    audit(db, "self_checkin", college_id=s.college_id, actor=f"student:{st.student_no}", entity="session",
          entity_id=s.id, details={"result": res.result, "score": round(score, 3)}, ip=ip)
    db.commit()
    return {"result": res.result, "message": res.message, "student": st.full_name}
