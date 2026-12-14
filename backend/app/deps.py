"""Dependencies: المستخدم الحالي، الأدوار، وضبط سياق الكلية على جلسة قاعدة البيانات."""
import datetime as dt
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .db import get_db
from .models import College, LoginAttempt, Role, SubjectInstructor, User, utcnow
from .security import decode_access_token
from .tenancy import set_tenant

bearer = HTTPBearer(auto_error=False)


@dataclass
class Ctx:
    db: Session
    user: User
    ip: str | None

    @property
    def college_id(self) -> int | None:
        return self.user.college_id

    @property
    def is_admin(self) -> bool:
        return self.user.role == Role.college_admin.value


def client_ip(request: Request) -> str | None:
    # لا نقرأ X-Forwarded-For مباشرة (يمكن للعميل تزويرها لتجاوز حد المحاولات).
    # خلف Caddy يضبط uvicorn --proxy-headers قيمة request.client من الوكيل الموثوق فقط.
    return request.client.host if request.client else None


def get_ctx(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> Ctx:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "يلزم تسجيل الدخول")
    try:
        payload = decode_access_token(creds.credentials)
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "انتهت الجلسة، سجّل الدخول من جديد")
    set_tenant(db, None, system=True)  # لقراءة المستخدم والكلية نفسيهما (ليسا جداول تابعة)
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "الحساب غير فعّال")
    if user.college_id is not None:
        college = db.get(College, user.college_id)
        if not college or not college.is_active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "الكلية موقوفة. راجع إدارة النظام")
        set_tenant(db, user.college_id)  # من هنا فصاعداً كل الاستعلامات مقيدة بكلية المستخدم
    else:
        set_tenant(db, None, system=False)  # Super Admin: لا يرى جداول الكليات إلا عبر جلسة نظامية صريحة
    return Ctx(db=db, user=user, ip=client_ip(request))


def _password_ok(ctx: Ctx):
    if ctx.user.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "يجب تغيير كلمة المرور أولاً")
    return ctx


def require_roles(*roles: Role):
    allowed = {r.value for r in roles}

    def dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        if ctx.user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "ليست لديك صلاحية لهذه العملية")
        return _password_ok(ctx)

    return dep


superadmin = require_roles(Role.superadmin)
college_admin = require_roles(Role.college_admin)
staff = require_roles(Role.college_admin, Role.instructor)


def ensure_subject_access(ctx: Ctx, subject_id: int) -> None:
    """المدرّس يرى فقط المواد المسندة له؛ مدير الكلية يرى كل مواد كليته."""
    if ctx.is_admin:
        return
    ok = ctx.db.scalar(
        select(func.count()).select_from(SubjectInstructor).where(
            SubjectInstructor.subject_id == subject_id, SubjectInstructor.user_id == ctx.user.id
        )
    )
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "المادة غير موجودة")


def get_or_404(db: Session, model, obj_id: int, msg: str = "غير موجود"):
    # select() يمر عبر فلتر الكلية (بخلاف db.get الذي قد يعيد كائناً من الذاكرة)
    obj = db.scalar(select(model).where(model.id == obj_id))
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, msg)
    return obj


def rate_limit(db: Session, key: str, limit: int, window_s: int) -> None:
    """حد بسيط للمحاولات مخزّن في قاعدة البيانات (يعمل مع عدة workers)."""
    now = utcnow()
    since = now - dt.timedelta(seconds=window_s)
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < now - dt.timedelta(days=1)))
    n = db.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.key == key, LoginAttempt.created_at >= since))
    if n >= limit:
        db.commit()
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "محاولات كثيرة، حاول بعد قليل")
    db.add(LoginAttempt(key=key))
    db.commit()
