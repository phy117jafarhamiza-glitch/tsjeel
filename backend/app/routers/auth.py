"""تسجيل الدخول، تجديد الرمز، تغيير كلمة المرور، وتفعيل حساب الكلية برابط خاص."""
import datetime as dt
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import Ctx, client_ip, get_ctx, rate_limit
from ..models import College, CollegeSettings, RefreshToken, Role, SetupToken, User, utcnow
from ..security import (
    create_access_token, hash_password, random_token, sha256, validate_password_strength, verify_password,
)
from ..tenancy import set_tenant

router = APIRouter(prefix="/api/auth", tags=["auth"])
REFRESH_COOKIE = "att_refresh"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,60}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9._@+-]{3,80}$")


class LoginIn(BaseModel):
    username: str
    password: str
    college_slug: str | None = None  # فارغ = دخول Super Admin


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str


class SetupIn(BaseModel):
    token: str
    new_password: str


def user_out(u: User, college: College | None) -> dict:
    return {
        "id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role,
        "must_change_password": u.must_change_password,
        "college": {"id": college.id, "name": college.name, "slug": college.slug} if college else None,
    }


def _issue_tokens(db: Session, response: Response, user: User) -> str:
    s = get_settings()
    raw = random_token(48)
    db.add(RefreshToken(user_id=user.id, token_hash=sha256(raw),
                        expires_at=utcnow() + dt.timedelta(days=s.refresh_token_days)))
    # httpOnly + SameSite=strict => لا يمكن لجافاسكربت قراءته، ولا يُرسل من مواقع أخرى (حماية CSRF)
    response.set_cookie(REFRESH_COOKIE, raw, httponly=True, secure=s.is_production, samesite="strict",
                        max_age=s.refresh_token_days * 86400, path="/api/auth")
    return create_access_token(user.id, user.role, user.college_id)


@router.get("/college/{slug}")
def college_public_info(slug: str, db: Session = Depends(get_db)):
    """معلومات عامة لصفحة دخول الكلية https://domain/c/<slug>."""
    set_tenant(db, None, system=True)
    c = db.scalar(select(College).where(College.slug == slug))
    if not c:
        raise HTTPException(404, "رابط الكلية غير صحيح")
    return {"name": c.name, "slug": c.slug, "is_active": c.is_active}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    ip = client_ip(request) or "?"
    rate_limit(db, f"login:{ip}:{body.username.lower()}", s.login_rate_limit, s.login_rate_window_seconds)
    set_tenant(db, None, system=True)
    college = None
    if body.college_slug:
        college = db.scalar(select(College).where(College.slug == body.college_slug))
        if not college:
            raise HTTPException(401, "بيانات الدخول غير صحيحة")
        user = db.scalar(select(User).where(User.college_id == college.id, User.username == body.username))
    else:
        user = db.scalar(select(User).where(User.college_id.is_(None), User.username == body.username,
                                            User.role == Role.superadmin.value))
        if not user:
            # بدون رمز كلية: نبحث عن اسم المستخدم (أو البريد) في كل الكليات؛ يكفي إن كان فريداً
            matches = db.scalars(select(User).where(User.college_id.is_not(None),
                                                    func.lower(User.username) == body.username.strip().lower())
                                 .limit(2)).all()
            if len(matches) > 1:
                raise HTTPException(400, "يوجد أكثر من حساب بهذا الاسم. اكتب رمز الكلية أيضاً")
            if matches:
                user = matches[0]
                college = db.get(College, user.college_id)
    if not user or not verify_password(body.password, user.password_hash) or not user.is_active:
        audit(db, "login_failed", college_id=college.id if college else None, actor=body.username, ip=ip)
        db.commit()
        raise HTTPException(401, "بيانات الدخول غير صحيحة")
    if college and not college.is_active:
        raise HTTPException(403, "الكلية موقوفة. راجع إدارة النظام")
    user.last_login_at = utcnow()
    access = _issue_tokens(db, response, user)
    audit(db, "login", user=user, ip=ip)
    db.commit()
    return {"access_token": access, "user": user_out(user, college)}


class RegisterIn(BaseModel):
    college_name: str = Field(min_length=2, max_length=200)
    college_slug: str = ""  # اختياري: يُولَّد تلقائياً إن تُرك فارغاً
    full_name: str = Field(min_length=2, max_length=200)
    username: str = Field(min_length=3, max_length=80)  # اسم مستخدم أو بريد إلكتروني
    password: str


@router.get("/options")
def auth_options():
    return {"allow_registration": get_settings().registration_enabled}


@router.post("/register")
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """إنشاء حساب: كلية جديدة + مدير لها بكلمة مرور يختارها بنفسه، ثم الدخول مباشرة."""
    if not get_settings().registration_enabled:
        raise HTTPException(403, "التسجيل مغلق. اطلب حساباً من إدارة النظام")
    ip = client_ip(request) or "?"
    rate_limit(db, f"register:{ip}", 5, 3600)
    set_tenant(db, None, system=True)
    slug = body.college_slug.strip().lower()
    if not slug:
        slug = f"college-{secrets.token_hex(3)}"
        while db.scalar(select(College).where(College.slug == slug)):
            slug = f"college-{secrets.token_hex(3)}"
    if not SLUG_RE.match(slug):
        raise HTTPException(400, "رمز الكلية يجب أن يكون أحرفاً إنكليزية صغيرة وأرقاماً وشرطات (3 أحرف على الأقل)")
    if db.scalar(select(College).where(College.slug == slug)):
        raise HTTPException(409, "رمز الكلية مستخدم، اختر رمزاً آخر")
    username = body.username.strip()
    if "@" in username:
        username = username.lower()
    if not USERNAME_RE.match(username):
        raise HTTPException(400, "اسم المستخدم: أحرف إنكليزية وأرقام و . _ - أو بريد إلكتروني")
    # فريد على مستوى النظام كله، ليعمل الدخول باسم المستخدم وحده دون رمز الكلية
    if db.scalar(select(User.id).where(func.lower(User.username) == username.lower()).limit(1)):
        raise HTTPException(409, "اسم المستخدم مستخدم، اختر اسماً آخر")
    err = validate_password_strength(body.password)
    if err:
        raise HTTPException(400, err)
    college = College(name=body.college_name.strip(), slug=slug)
    db.add(college)
    db.flush()
    db.add(CollegeSettings(college_id=college.id))
    user = User(college_id=college.id, username=username, full_name=body.full_name.strip(),
                role=Role.college_admin.value, password_hash=hash_password(body.password),
                must_change_password=False, last_login_at=utcnow())
    db.add(user)
    db.flush()
    access = _issue_tokens(db, response, user)
    audit(db, "college_registered", user=user, entity="college", entity_id=college.id,
          details={"slug": slug}, ip=ip)
    db.commit()
    return {"access_token": access, "user": user_out(user, college)}


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(401, "لا توجد جلسة")
    set_tenant(db, None, system=True)
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == sha256(raw)))
    if not rt or rt.revoked or rt.expires_at < utcnow():
        raise HTTPException(401, "انتهت الجلسة")
    user = db.get(User, rt.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "الحساب غير فعّال")
    college = db.get(College, user.college_id) if user.college_id else None
    if college and not college.is_active:
        raise HTTPException(403, "الكلية موقوفة")
    rt.revoked = True  # تدوير الرمز (rotation)
    access = _issue_tokens(db, response, user)
    db.commit()
    return {"access_token": access, "user": user_out(user, college)}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        set_tenant(db, None, system=True)
        rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == sha256(raw)))
        if rt:
            rt.revoked = True
            db.commit()
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")
    return {"ok": True}


@router.get("/me")
def me(ctx: Ctx = Depends(get_ctx)):
    college = ctx.db.get(College, ctx.user.college_id) if ctx.user.college_id else None
    return user_out(ctx.user, college)


@router.post("/change-password")
def change_password(body: ChangePasswordIn, ctx: Ctx = Depends(get_ctx)):
    if not verify_password(body.old_password, ctx.user.password_hash):
        raise HTTPException(400, "كلمة المرور الحالية غير صحيحة")
    err = validate_password_strength(body.new_password)
    if err:
        raise HTTPException(400, err)
    if body.new_password == body.old_password:
        raise HTTPException(400, "اختر كلمة مرور مختلفة")
    ctx.user.password_hash = hash_password(body.new_password)
    ctx.user.must_change_password = False
    audit(ctx.db, "password_changed", user=ctx.user, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


@router.post("/setup")
def redeem_setup_link(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """رابط التفعيل الخاص بالكلية: مدير الكلية يضع كلمة مروره ويدخل مباشرة."""
    rate_limit(db, f"setup:{client_ip(request)}", 20, 600)
    set_tenant(db, None, system=True)
    st = db.scalar(select(SetupToken).where(SetupToken.token_hash == sha256(body.token)))
    if not st or st.used_at or st.expires_at < utcnow():
        raise HTTPException(400, "رابط التفعيل غير صالح أو منتهي")
    err = validate_password_strength(body.new_password)
    if err:
        raise HTTPException(400, err)
    user = db.get(User, st.user_id)
    college = db.get(College, user.college_id) if user.college_id else None
    if not user.is_active or (college and not college.is_active):
        raise HTTPException(403, "الحساب أو الكلية موقوفة")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    st.used_at = utcnow()
    access = _issue_tokens(db, response, user)
    audit(db, "setup_link_used", user=user, ip=client_ip(request))
    db.commit()
    return {"access_token": access, "user": user_out(user, college)}
