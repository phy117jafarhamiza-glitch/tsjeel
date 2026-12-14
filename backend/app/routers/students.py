"""إدارة الطلبة: إضافة، استيراد Excel (معاينة ثم حفظ)، باركود، بطاقات PDF، ربط المواد، حذف البصمة."""
import secrets

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError

from ..audit import audit
from ..deps import Ctx, college_admin, ensure_subject_access, get_or_404, staff
from ..models import (
    College, Department, FaceTemplate, ImportJob, Stage, Student, StudentSubject, Subject,
)
from ..security import decrypt_bytes
from ..services import excel_io, pdf

router = APIRouter(prefix="/api/students", tags=["students"])


class StudentIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    student_no: str = Field(min_length=1, max_length=50)
    barcode: str | None = None
    stage_id: int | None = None
    group_name: str = ""
    phone: str | None = None
    is_active: bool = True


def student_out(s: Student, stages: dict | None = None) -> dict:
    st = (stages or {}).get(s.stage_id)
    return {"id": s.id, "full_name": s.full_name, "student_no": s.student_no, "barcode": s.barcode,
            "stage_id": s.stage_id, "stage_name": st.name if st else "", "group_name": s.group_name,
            "phone": s.phone, "is_active": s.is_active, "face_status": s.face_status}


def _new_barcode(db) -> str:
    while True:
        code = "".join(secrets.choice("0123456789") for _ in range(10))
        if not db.scalar(select(Student.id).where(Student.barcode == code)):
            return code


def _check_capacity(ctx: Ctx, adding: int):
    college = ctx.db.get(College, ctx.college_id)
    count = ctx.db.scalar(select(func.count()).select_from(Student))
    if count + adding > college.max_students:
        raise HTTPException(403, f"تجاوز الحد المسموح لعدد الطلبة ({college.max_students}). راجع إدارة النظام")


@router.get("")
def list_students(ctx: Ctx = Depends(staff), q: str = "", stage_id: int | None = None, group: str | None = None,
                  subject_id: int | None = None, face_status: str | None = None,
                  page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=500)):
    stmt = select(Student)
    if subject_id:
        ensure_subject_access(ctx, subject_id)
        stmt = stmt.join(StudentSubject, StudentSubject.student_id == Student.id).where(
            StudentSubject.subject_id == subject_id)
    elif not ctx.is_admin:
        raise HTTPException(403, "حدد المادة")
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Student.full_name.ilike(like), Student.student_no.ilike(like), Student.barcode.ilike(like)))
    if stage_id:
        stmt = stmt.where(Student.stage_id == stage_id)
    if group:
        stmt = stmt.where(Student.group_name == group)
    if face_status:
        stmt = stmt.where(Student.face_status == face_status)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = ctx.db.scalars(stmt.order_by(Student.full_name).offset((page - 1) * page_size).limit(page_size)).all()
    stages = {s.id: s for s in ctx.db.scalars(select(Stage))}
    return {"total": total, "page": page, "page_size": page_size, "items": [student_out(s, stages) for s in rows]}


@router.post("")
def create_student(body: StudentIn, ctx: Ctx = Depends(college_admin)):
    _check_capacity(ctx, 1)
    if body.stage_id:
        get_or_404(ctx.db, Stage, body.stage_id, "المرحلة غير موجودة")
    s = Student(full_name=body.full_name.strip(), student_no=body.student_no.strip(),
                barcode=(body.barcode or "").strip() or _new_barcode(ctx.db), stage_id=body.stage_id,
                group_name=body.group_name.strip(), phone=body.phone, is_active=body.is_active)
    ctx.db.add(s)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise HTTPException(409, "الرقم الجامعي أو الباركود مستخدم لطالب آخر")
    audit(ctx.db, "student_created", user=ctx.user, entity="student", entity_id=s.id, ip=ctx.ip)
    ctx.db.commit()
    return student_out(s)


@router.put("/{student_id}")
def update_student(student_id: int, body: StudentIn, ctx: Ctx = Depends(college_admin)):
    s = get_or_404(ctx.db, Student, student_id, "الطالب غير موجود")
    if body.stage_id:
        get_or_404(ctx.db, Stage, body.stage_id, "المرحلة غير موجودة")
    s.full_name, s.student_no = body.full_name.strip(), body.student_no.strip()
    s.barcode = (body.barcode or "").strip() or s.barcode
    s.stage_id, s.group_name, s.phone, s.is_active = body.stage_id, body.group_name.strip(), body.phone, body.is_active
    try:
        audit(ctx.db, "student_updated", user=ctx.user, entity="student", entity_id=s.id, ip=ctx.ip)
        ctx.db.commit()
    except IntegrityError:
        ctx.db.rollback()
        raise HTTPException(409, "الرقم الجامعي أو الباركود مستخدم لطالب آخر")
    return student_out(s)


@router.delete("/{student_id}")
def delete_student(student_id: int, ctx: Ctx = Depends(college_admin)):
    s = get_or_404(ctx.db, Student, student_id, "الطالب غير موجود")
    ctx.db.delete(s)
    audit(ctx.db, "student_deleted", user=ctx.user, entity="student", entity_id=student_id,
          details={"student_no": s.student_no}, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


class MoveIn(BaseModel):
    student_ids: list[int]
    stage_id: int
    group_name: str | None = None


@router.post("/move")
def move_students(body: MoveIn, ctx: Ctx = Depends(college_admin)):
    """نقل طلبة بين المراحل (مثلاً عند الترحيل للسنة التالية)."""
    get_or_404(ctx.db, Stage, body.stage_id, "المرحلة غير موجودة")
    rows = ctx.db.scalars(select(Student).where(Student.id.in_(body.student_ids))).all()
    for s in rows:
        s.stage_id = body.stage_id
        if body.group_name is not None:
            s.group_name = body.group_name
    audit(ctx.db, "students_moved", user=ctx.user, entity="student",
          details={"count": len(rows), "stage_id": body.stage_id}, ip=ctx.ip)
    ctx.db.commit()
    return {"moved": len(rows)}


@router.delete("/{student_id}/biometrics")
def delete_biometrics(student_id: int, ctx: Ctx = Depends(college_admin)):
    """حق الحذف: إزالة كل البيانات البيومترية للطالب نهائياً."""
    s = get_or_404(ctx.db, Student, student_id, "الطالب غير موجود")
    ctx.db.execute(delete(FaceTemplate).where(FaceTemplate.student_id == s.id))
    s.thumbnail_enc = None
    s.device_id = None
    s.face_status = "none"
    audit(ctx.db, "biometrics_deleted", user=ctx.user, entity="student", entity_id=s.id, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


@router.post("/{student_id}/request-reenroll")
def request_reenroll(student_id: int, ctx: Ctx = Depends(college_admin)):
    s = get_or_404(ctx.db, Student, student_id, "الطالب غير موجود")
    ctx.db.execute(delete(FaceTemplate).where(FaceTemplate.student_id == s.id))
    s.face_status = "needs_reenroll"
    audit(ctx.db, "biometrics_reset", user=ctx.user, entity="student", entity_id=s.id, ip=ctx.ip)
    ctx.db.commit()
    return {"ok": True}


@router.get("/{student_id}/photo")
def student_photo(student_id: int, ctx: Ctx = Depends(staff)):
    s = get_or_404(ctx.db, Student, student_id, "الطالب غير موجود")
    if not s.thumbnail_enc:
        raise HTTPException(404, "لا توجد صورة")
    img = decrypt_bytes(s.thumbnail_enc, aad=f"thumb:{s.id}".encode())
    return Response(img, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


# ---------------- ربط الطلبة بالمواد ----------------
class EnrollSubjectIn(BaseModel):
    subject_id: int
    student_ids: list[int] | None = None
    stage_id: int | None = None   # أو كل طلبة مرحلة/شعبة
    group_name: str | None = None
    remove: bool = False


@router.post("/subjects")
def enroll_subject(body: EnrollSubjectIn, ctx: Ctx = Depends(college_admin)):
    get_or_404(ctx.db, Subject, body.subject_id, "المادة غير موجودة")
    stmt = select(Student.id)
    if body.student_ids:
        stmt = stmt.where(Student.id.in_(body.student_ids))
    elif body.stage_id:
        stmt = stmt.where(Student.stage_id == body.stage_id)
        if body.group_name:
            stmt = stmt.where(Student.group_name == body.group_name)
    else:
        raise HTTPException(400, "حدد الطلبة أو المرحلة")
    ids = set(ctx.db.scalars(stmt))
    if body.remove:
        ctx.db.execute(delete(StudentSubject).where(StudentSubject.subject_id == body.subject_id,
                                                     StudentSubject.student_id.in_(ids)))
        n = len(ids)
    else:
        existing = set(ctx.db.scalars(select(StudentSubject.student_id).where(
            StudentSubject.subject_id == body.subject_id)))
        new = ids - existing
        ctx.db.add_all([StudentSubject(student_id=i, subject_id=body.subject_id) for i in new])
        n = len(new)
    audit(ctx.db, "subject_enrollment", user=ctx.user, entity="subject", entity_id=body.subject_id,
          details={"count": n, "remove": body.remove}, ip=ctx.ip)
    ctx.db.commit()
    return {"changed": n}


# ---------------- الاستيراد من Excel ----------------
@router.post("/import/preview")
async def import_preview(file: UploadFile = File(...), ctx: Ctx = Depends(college_admin),
                         default_stage_id: int | None = None):
    """الخطوة 1: قراءة الملف وعرض تقرير الأخطاء والتكرارات قبل الحفظ."""
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "الملف كبير جداً (الحد 15MB)")
    try:
        parsed, meta = excel_io.parse_students(data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    stages = ctx.db.scalars(select(Stage)).all()
    stage_by_name = {excel_io.norm(s.name): s.id for s in stages}
    existing_no = dict(ctx.db.execute(select(Student.student_no, Student.id)).all())
    existing_bc = dict(ctx.db.execute(select(Student.barcode, Student.id)).all())
    rows = []
    for p in parsed:
        stage_id = default_stage_id
        if p.stage:
            stage_id = stage_by_name.get(excel_io.norm(p.stage))
            if stage_id is None:
                p.errors.append(f"المرحلة '{p.stage}' غير معرّفة في الكلية")
        action = "create"
        if p.student_no in existing_no:
            action = "update"
            p.warnings.append("طالب موجود مسبقاً — سيتم تحديث بياناته")
        if p.barcode and p.barcode in existing_bc and existing_bc[p.barcode] != existing_no.get(p.student_no):
            p.errors.append("الباركود مستخدم لطالب آخر في الكلية")
        if not p.barcode:
            p.warnings.append("لا يوجد باركود — سيتم توليده تلقائياً")
        rows.append({"row": p.row, "full_name": p.full_name, "student_no": p.student_no, "barcode": p.barcode,
                     "stage_id": stage_id, "group_name": p.group, "phone": p.phone, "action": action,
                     "errors": p.errors, "warnings": p.warnings})
    job = ImportJob(kind="students", payload={"rows": rows, "file": file.filename}, created_by=ctx.user.id)
    ctx.db.add(job)
    ctx.db.commit()
    valid = [r for r in rows if not r["errors"]]
    return {"import_id": job.id, "total": len(rows), "valid": len(valid),
            "to_create": sum(r["action"] == "create" for r in valid),
            "to_update": sum(r["action"] == "update" for r in valid),
            "errors": len(rows) - len(valid), "rows": rows, "detected_columns": meta}


class ImportCommitIn(BaseModel):
    subject_ids: list[int] = []      # ربط كل الطلبة المستوردين بهذه المواد
    skip_invalid: bool = True
    update_existing: bool = True


@router.post("/import/{import_id}/commit")
def import_commit(import_id: int, body: ImportCommitIn, ctx: Ctx = Depends(college_admin)):
    """الخطوة 2: الحفظ الفعلي (إدراج دفعي)."""
    job = get_or_404(ctx.db, ImportJob, import_id, "عملية الاستيراد غير موجودة")
    if job.committed:
        raise HTTPException(409, "تم حفظ هذا الاستيراد مسبقاً")
    rows = job.payload["rows"]
    if not body.skip_invalid and any(r["errors"] for r in rows):
        raise HTTPException(400, "يوجد أخطاء في الملف")
    for sid in body.subject_ids:
        get_or_404(ctx.db, Subject, sid, "المادة غير موجودة")
    valid = [r for r in rows if not r["errors"]]
    _check_capacity(ctx, sum(r["action"] == "create" for r in valid))
    existing = {s.student_no: s for s in ctx.db.scalars(
        select(Student).where(Student.student_no.in_([r["student_no"] for r in valid])))}
    used_bc = set(ctx.db.scalars(select(Student.barcode)))
    created = updated = 0
    touched: list[Student] = []
    for r in valid:
        s = existing.get(r["student_no"])
        if s:
            if not body.update_existing:
                touched.append(s)
                continue
            s.full_name = r["full_name"]
            if r["stage_id"]:
                s.stage_id = r["stage_id"]
            if r["group_name"]:
                s.group_name = r["group_name"]
            if r["phone"]:
                s.phone = r["phone"]
            if r["barcode"] and r["barcode"] != s.barcode and r["barcode"] not in used_bc:
                s.barcode = r["barcode"]
            updated += 1
        else:
            bc = r["barcode"] or _new_barcode(ctx.db)
            while bc in used_bc:
                bc = _new_barcode(ctx.db)
            used_bc.add(bc)
            s = Student(full_name=r["full_name"], student_no=r["student_no"], barcode=bc, stage_id=r["stage_id"],
                        group_name=r["group_name"] or "", phone=r["phone"] or None)
            ctx.db.add(s)
            created += 1
        touched.append(s)
    ctx.db.flush()
    enrolled = 0
    for sid in body.subject_ids:
        have = set(ctx.db.scalars(select(StudentSubject.student_id).where(StudentSubject.subject_id == sid)))
        new = [StudentSubject(student_id=s.id, subject_id=sid) for s in touched if s.id not in have]
        ctx.db.add_all(new)
        enrolled += len(new)
    job.committed = True
    audit(ctx.db, "students_imported", user=ctx.user, entity="import", entity_id=job.id,
          details={"created": created, "updated": updated, "file": job.payload.get("file")}, ip=ctx.ip)
    ctx.db.commit()
    return {"created": created, "updated": updated, "enrolled": enrolled,
            "skipped": len(rows) - len(valid)}


@router.get("/import/template")
def import_template(ctx: Ctx = Depends(college_admin)):
    data = excel_io.simple_xlsx(["الاسم", "الرقم الجامعي", "المرحلة", "الشعبة", "الباركود", "الهاتف"],
                                [["مثال: أحمد علي حسن", "20230001", "الأولى", "A", "", "9647700000000"]],
                                "الطلبة")
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=students_template.xlsx"})


# ---------------- الباركود والبطاقات ----------------
@router.post("/generate-barcodes")
def generate_barcodes(ctx: Ctx = Depends(college_admin)):
    rows = ctx.db.scalars(select(Student).where(or_(Student.barcode == "", Student.barcode.is_(None)))).all()
    for s in rows:
        s.barcode = _new_barcode(ctx.db)
        ctx.db.flush()
    ctx.db.commit()
    return {"generated": len(rows)}


@router.get("/cards.pdf")
def cards_pdf(ctx: Ctx = Depends(college_admin), stage_id: int | None = None, group: str | None = None,
              subject_id: int | None = None, ids: str | None = None):
    stmt = select(Student).where(Student.is_active)
    if ids:
        stmt = stmt.where(Student.id.in_([int(x) for x in ids.split(",") if x.strip().isdigit()]))
    if stage_id:
        stmt = stmt.where(Student.stage_id == stage_id)
    if group:
        stmt = stmt.where(Student.group_name == group)
    if subject_id:
        stmt = stmt.join(StudentSubject, StudentSubject.student_id == Student.id).where(
            StudentSubject.subject_id == subject_id)
    students = ctx.db.scalars(stmt.order_by(Student.full_name).limit(2000)).all()
    stages = {s.id: s for s in ctx.db.scalars(select(Stage))}
    deps = {d.id: d for d in ctx.db.scalars(select(Department))}
    college = ctx.db.get(College, ctx.college_id)
    items = []
    for s in students:
        st = stages.get(s.stage_id)
        dep = deps.get(st.department_id) if st else None
        items.append({"full_name": s.full_name, "student_no": s.student_no, "barcode": s.barcode,
                      "stage": f"{dep.name + ' - ' if dep else ''}{st.name if st else ''}", "group": s.group_name})
    data = pdf.student_cards(college.name, items)
    audit(ctx.db, "export_cards", user=ctx.user, details={"count": len(items)}, ip=ctx.ip)
    ctx.db.commit()
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=student_cards.pdf"})
