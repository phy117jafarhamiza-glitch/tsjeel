"""لوحة المطوّر (Super Admin): إدارة الكليات وإحصاءات عامة فقط — بدون تفاصيل الطلبة."""
import datetime as dt
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..audit import audit
from ..config import get_settings, public_base_url
from ..deps import Ctx, superadmin
from ..models import (
    AttendanceRecord, AuditLog, College, CollegeSettings, FaceTemplate, LectureSession, Role, SetupToken,
    Student, Subject, User, utcnow,
)
from ..security import gen_password, hash_password, random_token, sha256
from ..tenancy import set_tenant

router = APIRouter(prefix="/api/super", tags=["superadmin"])
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")


class CollegeIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str
    max_students: int = 5000
    admin_username: str = "admin"
    admin_full_name: str = "مدير الكلية"


class CollegeUpdate(BaseModel):
    name: str | None = None
    is_active: bool | None = None
    max_students: int | None = None


def _setup_link(db, user: User, college: College) -> str:
    raw = random_token(32)
    db.add(SetupToken(user_id=user.id, token_hash=sha256(raw), expires_at=utcnow() + dt.timedelta(days=7)))
    return f"{public_base_url()}/c/{college.slug}/setup?token={raw}"


@router.get("/colleges")
def list_colleges(ctx: Ctx = Depends(superadmin)):
    db = ctx.db
    set_tenant(db, None, system=True)  # إحصاءات عامة عبر الكليات (أعداد فقط)
    colleges = db.scalars(select(College).order_by(College.id)).all()

    def counts(model):
        return dict(db.execute(select(model.college_id, func.count()).group_by(model.college_id)).all())

    st, sb, ss, ft, ar = (counts(m) for m in (Student, Subject, LectureSession, FaceTemplate, AttendanceRecord))
    users = dict(db.execute(select(User.college_id, func.count()).where(User.college_id.is_not(None))
                            .group_by(User.college_id)).all())
    base = public_base_url()
    return [{
        "id": c.id, "name": c.name, "slug": c.slug, "is_active": c.is_active, "max_students": c.max_students,
        "created_at": c.created_at, "link": f"{base}/c/{c.slug}",
        "stats": {"students": st.get(c.id, 0), "subjects": sb.get(c.id, 0), "sessions": ss.get(c.id, 0),
                  "face_enrolled": ft.get(c.id, 0), "attendance_records": ar.get(c.id, 0),
                  "users": users.get(c.id, 0)},
    } for c in colleges]


@router.post("/colleges")
def create_college(body: CollegeIn, ctx: Ctx = Depends(superadmin)):
    db = ctx.db
    set_tenant(db, None, system=True)
    slug = body.slug.strip().lower()
    if not SLUG_RE.match(slug):
        raise HTTPException(400, "المعرّف (slug) يجب أن يكون أحرفاً إنكليزية صغيرة وأرقاماً وشرطات فقط")
    if db.scalar(select(College).where(College.slug == slug)):
        raise HTTPException(409, "المعرّف مستخدم لكلية أخرى")
    college = College(name=body.name.strip(), slug=slug, max_students=body.max_students)
    db.add(college)
    db.flush()
    db.add(CollegeSettings(college_id=college.id))
    temp_pw = gen_password()
    admin = User(college_id=college.id, username=body.admin_username.strip(), full_name=body.admin_full_name,
                 role=Role.college_admin.value, password_hash=hash_password(temp_pw), must_change_password=True)
    db.add(admin)
    db.flush()
    link = _setup_link(db, admin, college)
    audit(db, "college_created", user=ctx.user, college_id=None, entity="college", entity_id=college.id,
          details={"slug": slug}, ip=ctx.ip)
    db.commit()
    base = public_base_url()
    return {
        "college": {"id": college.id, "name": college.name, "slug": college.slug},
        "login_url": f"{base}/c/{college.slug}",
        "admin_username": admin.username,
        "temporary_password": temp_pw,  # يُعرض مرة واحدة فقط، ويُطلب تغييره عند أول دخول
        "setup_link": link,
    }


@router.patch("/colleges/{college_id}")
def update_college(college_id: int, body: CollegeUpdate, ctx: Ctx = Depends(superadmin)):
    db = ctx.db
    set_tenant(db, None, system=True)
    c = db.get(College, college_id)
    if not c:
        raise HTTPException(404, "الكلية غير موجودة")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(c, k, v)
    audit(db, "college_updated", user=ctx.user, entity="college", entity_id=c.id, details=changes, ip=ctx.ip)
    db.commit()
    return {"ok": True}


@router.post("/colleges/{college_id}/reset-admin")
def reset_admin(college_id: int, ctx: Ctx = Depends(superadmin)):
    """يولّد رابط تفعيل جديد لمدير الكلية (عند نسيان كلمة المرور)."""
    db = ctx.db
    set_tenant(db, None, system=True)
    c = db.get(College, college_id)
    if not c:
        raise HTTPException(404, "الكلية غير موجودة")
    admin = db.scalar(select(User).where(User.college_id == c.id, User.role == Role.college_admin.value)
                      .order_by(User.id))
    if not admin:
        raise HTTPException(404, "لا يوجد مدير لهذه الكلية")
    temp_pw = gen_password()
    admin.password_hash = hash_password(temp_pw)
    admin.must_change_password = True
    admin.is_active = True
    link = _setup_link(db, admin, c)
    audit(db, "college_admin_reset", user=ctx.user, entity="college", entity_id=c.id, ip=ctx.ip)
    db.commit()
    return {"admin_username": admin.username, "temporary_password": temp_pw, "setup_link": link}


@router.get("/stats")
def global_stats(ctx: Ctx = Depends(superadmin)):
    db = ctx.db
    set_tenant(db, None, system=True)
    cnt = lambda m: db.scalar(select(func.count()).select_from(m))  # noqa: E731
    return {"colleges": cnt(College), "active_colleges": db.scalar(
        select(func.count()).select_from(College).where(College.is_active)),
        "students": cnt(Student), "sessions": cnt(LectureSession), "attendance_records": cnt(AttendanceRecord),
        "face_enrolled": cnt(FaceTemplate)}


@router.get("/audit")
def super_audit(ctx: Ctx = Depends(superadmin), limit: int = 200):
    db = ctx.db
    rows = db.scalars(select(AuditLog).where(AuditLog.college_id.is_(None))
                      .order_by(AuditLog.id.desc()).limit(min(limit, 1000))).all()
    return [{"id": r.id, "actor": r.actor, "action": r.action, "entity": r.entity, "entity_id": r.entity_id,
             "details": r.details, "ip": r.ip, "created_at": r.created_at} for r in rows]
