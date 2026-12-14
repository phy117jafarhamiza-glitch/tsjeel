"""الهيكل الأكاديمي للكلية: الأقسام، المراحل، المواد، المدرّسون، والإعدادات."""
import io

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..audit import audit
from ..deps import Ctx, college_admin, ensure_subject_access, get_or_404, staff
from ..models import (
    CollegeSettings, Department, Role, Stage, StudentSubject, Subject, SubjectInstructor, User,
)
from ..security import gen_password, hash_password

router = APIRouter(prefix="/api", tags=["academic"])


# ---------------- الأقسام والمراحل ----------------
class DeptIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class StageIn(BaseModel):
    department_id: int
    name: str = Field(min_length=1, max_length=100)
    level: int = 1


def _commit(ctx: Ctx, dup_msg="البيانات مكررة"):
    try:
        ctx.db.commit()
    except IntegrityError:
        ctx.db.rollback()
        raise HTTPException(409, dup_msg)


@router.get("/departments")
def list_departments(ctx: Ctx = Depends(staff)):
    deps = ctx.db.scalars(select(Department).order_by(Department.name)).all()
    stages = ctx.db.scalars(select(Stage).order_by(Stage.level)).all()
    return [{"id": d.id, "name": d.name,
             "stages": [{"id": s.id, "name": s.name, "level": s.level} for s in stages if s.department_id == d.id]}
            for d in deps]


@router.post("/departments")
def create_department(body: DeptIn, ctx: Ctx = Depends(college_admin)):
    d = Department(name=body.name.strip())
    ctx.db.add(d)
    _commit(ctx, "القسم موجود مسبقاً")
    return {"id": d.id, "name": d.name}


@router.put("/departments/{dep_id}")
def update_department(dep_id: int, body: DeptIn, ctx: Ctx = Depends(college_admin)):
    d = get_or_404(ctx.db, Department, dep_id)
    d.name = body.name.strip()
    _commit(ctx, "القسم موجود مسبقاً")
    return {"ok": True}


@router.delete("/departments/{dep_id}")
def delete_department(dep_id: int, ctx: Ctx = Depends(college_admin)):
    d = get_or_404(ctx.db, Department, dep_id)
    ctx.db.delete(d)
    audit(ctx.db, "department_deleted", user=ctx.user, entity="department", entity_id=dep_id, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


@router.post("/stages")
def create_stage(body: StageIn, ctx: Ctx = Depends(college_admin)):
    get_or_404(ctx.db, Department, body.department_id, "القسم غير موجود")
    s = Stage(department_id=body.department_id, name=body.name.strip(), level=body.level)
    ctx.db.add(s)
    _commit(ctx, "المرحلة موجودة مسبقاً")
    return {"id": s.id, "name": s.name}


@router.put("/stages/{stage_id}")
def update_stage(stage_id: int, body: StageIn, ctx: Ctx = Depends(college_admin)):
    s = get_or_404(ctx.db, Stage, stage_id)
    get_or_404(ctx.db, Department, body.department_id, "القسم غير موجود")
    s.name, s.level, s.department_id = body.name.strip(), body.level, body.department_id
    _commit(ctx)
    return {"ok": True}


@router.delete("/stages/{stage_id}")
def delete_stage(stage_id: int, ctx: Ctx = Depends(college_admin)):
    s = get_or_404(ctx.db, Stage, stage_id)
    ctx.db.delete(s)
    audit(ctx.db, "stage_deleted", user=ctx.user, entity="stage", entity_id=stage_id, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


# ---------------- المدرّسون ----------------
class InstructorIn(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    full_name: str = Field(min_length=2, max_length=200)
    role: str = Role.instructor.value


class InstructorUpdate(BaseModel):
    full_name: str | None = None
    is_active: bool | None = None


def _college_users(ctx: Ctx):
    # جدول المستخدمين ليس TenantMixin (لأن Super Admin بلا كلية)، لذلك نفلتره صراحة هنا
    return select(User).where(User.college_id == ctx.college_id)


@router.get("/users")
def list_users(ctx: Ctx = Depends(college_admin)):
    rows = ctx.db.scalars(_college_users(ctx).order_by(User.full_name)).all()
    return [{"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role,
             "is_active": u.is_active, "last_login_at": u.last_login_at} for u in rows]


@router.get("/instructors")
def list_instructors(ctx: Ctx = Depends(staff)):
    rows = ctx.db.scalars(_college_users(ctx).where(User.is_active).order_by(User.full_name)).all()
    return [{"id": u.id, "full_name": u.full_name, "role": u.role} for u in rows]


@router.post("/users")
def create_user(body: InstructorIn, ctx: Ctx = Depends(college_admin)):
    if body.role not in (Role.instructor.value, Role.college_admin.value):
        raise HTTPException(400, "دور غير صالح")
    pw = gen_password()
    u = User(college_id=ctx.college_id, username=body.username.strip(), full_name=body.full_name.strip(),
             role=body.role, password_hash=hash_password(pw), must_change_password=True)
    ctx.db.add(u)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise HTTPException(409, "اسم المستخدم مستخدم")
    audit(ctx.db, "user_created", user=ctx.user, entity="user", entity_id=u.id,
          details={"username": u.username, "role": u.role}, ip=ctx.ip)
    ctx.db.commit()
    return {"id": u.id, "username": u.username, "temporary_password": pw}


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: InstructorUpdate, ctx: Ctx = Depends(college_admin)):
    u = ctx.db.scalar(_college_users(ctx).where(User.id == user_id))
    if not u:
        raise HTTPException(404, "المستخدم غير موجود")
    if u.id == ctx.user.id and body.is_active is False:
        raise HTTPException(400, "لا يمكنك إيقاف حسابك")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(u, k, v)
    audit(ctx.db, "user_updated", user=ctx.user, entity="user", entity_id=u.id,
          details=body.model_dump(exclude_none=True), ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/reset-password")
def reset_user_password(user_id: int, ctx: Ctx = Depends(college_admin)):
    u = ctx.db.scalar(_college_users(ctx).where(User.id == user_id))
    if not u:
        raise HTTPException(404, "المستخدم غير موجود")
    pw = gen_password()
    u.password_hash, u.must_change_password = hash_password(pw), True
    audit(ctx.db, "user_password_reset", user=ctx.user, entity="user", entity_id=u.id, ip=ctx.ip)
    ctx.db.commit()
    return {"temporary_password": pw}


# ---------------- المواد ----------------
class SubjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    stage_id: int
    code: str | None = None
    semester: int = Field(1, ge=1, le=3)
    academic_year: str = ""
    instructor_ids: list[int] = []
    archived: bool = False


class BulkSubjectsText(BaseModel):
    stage_id: int
    semester: int = 1
    academic_year: str = ""
    text: str  # سطر لكل مادة. اختيارياً: "اسم المادة | الرمز"


def subject_out(s: Subject, stages: dict, students_count: dict | None = None) -> dict:
    st = stages.get(s.stage_id)
    return {"id": s.id, "name": s.name, "code": s.code, "semester": s.semester,
            "academic_year": s.academic_year, "archived": s.archived, "stage_id": s.stage_id,
            "stage_name": st.name if st else "", "instructor_ids": [i.user_id for i in s.instructors],
            "has_sis_template": bool(s.sis_template_name), "sis_template_name": s.sis_template_name,
            "students_count": (students_count or {}).get(s.id, 0)}


def _set_instructors(ctx: Ctx, subj: Subject, ids: list[int]):
    if ids:
        valid = set(ctx.db.scalars(select(User.id).where(User.college_id == ctx.college_id, User.id.in_(ids))))
        if valid != set(ids):
            raise HTTPException(400, "مدرّس غير موجود في هذه الكلية")
    subj.instructors = [SubjectInstructor(user_id=i, college_id=ctx.college_id) for i in ids]


@router.get("/subjects")
def list_subjects(ctx: Ctx = Depends(staff), include_archived: bool = False, stage_id: int | None = None):
    q = select(Subject).order_by(Subject.stage_id, Subject.name)
    if not include_archived:
        q = q.where(Subject.archived.is_(False))
    if stage_id:
        q = q.where(Subject.stage_id == stage_id)
    if not ctx.is_admin:  # المدرّس: المواد المسندة له فقط
        q = q.join(SubjectInstructor, SubjectInstructor.subject_id == Subject.id).where(
            SubjectInstructor.user_id == ctx.user.id)
    subjects = ctx.db.scalars(q).unique().all()
    stages = {s.id: s for s in ctx.db.scalars(select(Stage))}
    counts = dict(ctx.db.execute(select(StudentSubject.subject_id, func.count()).group_by(StudentSubject.subject_id)).all())
    return [subject_out(s, stages, counts) for s in subjects]


@router.get("/subjects/{subject_id}")
def get_subject(subject_id: int, ctx: Ctx = Depends(staff)):
    ensure_subject_access(ctx, subject_id)
    s = get_or_404(ctx.db, Subject, subject_id, "المادة غير موجودة")
    stages = {st.id: st for st in ctx.db.scalars(select(Stage))}
    return subject_out(s, stages)


@router.post("/subjects")
def create_subject(body: SubjectIn, ctx: Ctx = Depends(college_admin)):
    get_or_404(ctx.db, Stage, body.stage_id, "المرحلة غير موجودة")
    s = Subject(name=body.name.strip(), stage_id=body.stage_id, code=(body.code or None), semester=body.semester,
                academic_year=body.academic_year, archived=body.archived)
    ctx.db.add(s)
    ctx.db.flush()
    _set_instructors(ctx, s, body.instructor_ids)
    audit(ctx.db, "subject_created", user=ctx.user, entity="subject", entity_id=s.id, ip=ctx.ip)
    ctx.db.commit()
    return {"id": s.id}


@router.put("/subjects/{subject_id}")
def update_subject(subject_id: int, body: SubjectIn, ctx: Ctx = Depends(college_admin)):
    s = get_or_404(ctx.db, Subject, subject_id, "المادة غير موجودة")
    get_or_404(ctx.db, Stage, body.stage_id, "المرحلة غير موجودة")
    s.name, s.stage_id, s.code = body.name.strip(), body.stage_id, body.code or None
    s.semester, s.academic_year, s.archived = body.semester, body.academic_year, body.archived
    _set_instructors(ctx, s, body.instructor_ids)
    audit(ctx.db, "subject_updated", user=ctx.user, entity="subject", entity_id=s.id, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


@router.delete("/subjects/{subject_id}")
def delete_subject(subject_id: int, ctx: Ctx = Depends(college_admin)):
    s = get_or_404(ctx.db, Subject, subject_id, "المادة غير موجودة")
    ctx.db.delete(s)
    audit(ctx.db, "subject_deleted", user=ctx.user, entity="subject", entity_id=subject_id,
          details={"name": s.name}, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


def _bulk_create(ctx: Ctx, items: list[tuple[str, str | None]], stage_id: int, semester: int, year: str):
    get_or_404(ctx.db, Stage, stage_id, "المرحلة غير موجودة")
    existing = {n for n in ctx.db.scalars(select(Subject.name).where(Subject.stage_id == stage_id))}
    created, skipped = 0, []
    for name, code in items:
        name = name.strip()
        if not name:
            continue
        if name in existing:
            skipped.append(name)
            continue
        existing.add(name)
        ctx.db.add(Subject(name=name, code=code or None, stage_id=stage_id, semester=semester, academic_year=year))
        created += 1
    audit(ctx.db, "subjects_bulk_created", user=ctx.user, entity="subject", details={"count": created}, ip=ctx.ip)
    ctx.db.commit()
    return {"created": created, "skipped_duplicates": skipped}


@router.post("/subjects/bulk-text")
def bulk_subjects_text(body: BulkSubjectsText, ctx: Ctx = Depends(college_admin)):
    items = []
    for line in body.text.splitlines():
        parts = [p.strip() for p in line.split("|")]
        if parts and parts[0]:
            items.append((parts[0], parts[1] if len(parts) > 1 else None))
    return _bulk_create(ctx, items, body.stage_id, body.semester, body.academic_year)


@router.post("/subjects/bulk-excel")
async def bulk_subjects_excel(stage_id: int, semester: int = 1, academic_year: str = "",
                              file: UploadFile = File(...), ctx: Ctx = Depends(college_admin)):
    from openpyxl import load_workbook
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "الملف كبير جداً")
    try:
        ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
    except Exception:
        raise HTTPException(400, "ملف Excel غير صالح")
    items = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if not row or row[0] is None:
            continue
        name = str(row[0]).strip()
        if i == 0 and name in ("اسم المادة", "المادة", "name", "Subject"):
            continue  # صف العناوين
        items.append((name, str(row[1]).strip() if len(row) > 1 and row[1] else None))
    return _bulk_create(ctx, items, stage_id, semester, academic_year)


# ---------------- إعدادات الكلية ----------------
class SettingsIn(BaseModel):
    absence_limit_count: int | None = Field(None, ge=0, le=100)
    absence_limit_percent: float | None = Field(None, ge=0, le=100)
    match_threshold: float | None = Field(None, ge=0.3, le=0.95)
    review_threshold: float | None = Field(None, ge=0.2, le=0.95)
    late_after_minutes: int | None = Field(None, ge=0, le=240)
    require_gps: bool | None = None
    gps_radius_m: int | None = Field(None, ge=20, le=5000)
    device_binding: bool | None = None
    store_thumbnails: bool | None = None
    liveness_required: bool | None = None
    qr_rotation_seconds: int | None = Field(None, ge=10, le=120)
    time_format: str | None = None
    date_format: str | None = None


SETTINGS_FIELDS = list(SettingsIn.model_fields)


def get_college_settings(db) -> CollegeSettings:
    s = db.scalar(select(CollegeSettings))
    if s is None:
        s = CollegeSettings()
        db.add(s)
        db.flush()
    return s


@router.get("/settings")
def read_settings(ctx: Ctx = Depends(staff)):
    s = get_college_settings(ctx.db)
    return {f: getattr(s, f) for f in SETTINGS_FIELDS}


@router.put("/settings")
def write_settings(body: SettingsIn, ctx: Ctx = Depends(college_admin)):
    s = get_college_settings(ctx.db)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(s, k, v)
    if s.review_threshold > s.match_threshold:
        raise HTTPException(400, "عتبة المراجعة يجب أن تكون أقل من عتبة القبول")
    audit(ctx.db, "settings_updated", user=ctx.user, entity="settings", details=changes, ip=ctx.ip)
    ctx.db.commit()
    return {f: getattr(s, f) for f in SETTINGS_FIELDS}
