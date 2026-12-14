"""التقارير والتصدير (SIS Excel / CSV / PDF)، قالب SIS للمادة، لوحة الإحصاءات، وسجل التدقيق."""
import datetime as dt
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select

from ..audit import audit
from ..deps import Ctx, college_admin, ensure_subject_access, get_or_404, staff
from ..models import (
    AttendanceRecord, AuditLog, College, Department, LectureSession, Stage, Student, StudentSubject, Subject,
    SubjectInstructor,
)
from ..services import excel_io, pdf
from ..services.reports import build_matrix, matrix_json
from .academic import get_college_settings

router = APIRouter(prefix="/api", tags=["reports"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _file(data: bytes, media: str, name: str) -> Response:
    return Response(data, media_type=media,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.get("/reports/subject/{subject_id}")
def subject_matrix(subject_id: int, ctx: Ctx = Depends(staff), date_from: dt.date | None = None,
                   date_to: dt.date | None = None):
    ensure_subject_access(ctx, subject_id)
    subject = get_or_404(ctx.db, Subject, subject_id, "المادة غير موجودة")
    settings = get_college_settings(ctx.db)
    m = build_matrix(ctx.db, subject_id, settings, date_from, date_to)
    return {"subject": {"id": subject.id, "name": subject.name},
            "limits": {"count": settings.absence_limit_count, "percent": settings.absence_limit_percent},
            **matrix_json(m)}


@router.get("/reports/subject/{subject_id}/export")
def export_subject(subject_id: int, fmt: str = "sis", ctx: Ctx = Depends(staff),
                   date_from: dt.date | None = None, date_to: dt.date | None = None):
    """fmt: sis (Excel بصيغة SIS) | xlsx (الصيغة الافتراضية) | csv | pdf"""
    ensure_subject_access(ctx, subject_id)
    subject = ctx.db.scalar(select(Subject).where(Subject.id == subject_id).execution_options(populate_existing=True))
    if not subject:
        raise HTTPException(404, "المادة غير موجودة")
    settings = get_college_settings(ctx.db)
    m = build_matrix(ctx.db, subject_id, settings, date_from, date_to)
    base = f"attendance_{subject.name}_{dt.date.today().isoformat()}"
    audit(ctx.db, "export", user=ctx.user, entity="subject", entity_id=subject_id, details={"format": fmt}, ip=ctx.ip)
    ctx.db.commit()
    if fmt == "sis":
        if subject.sis_template and subject.sis_meta:
            data = excel_io.export_into_sis_template(subject.sis_template, subject.sis_meta, m, settings)
        else:
            data = excel_io.export_default(m, settings)
        return _file(data, XLSX, base + ".xlsx")
    if fmt == "xlsx":
        return _file(excel_io.export_default(m, settings), XLSX, base + ".xlsx")
    if fmt == "csv":
        return _file(excel_io.export_csv(m, settings), "text/csv; charset=utf-8", base + ".csv")
    if fmt == "pdf":
        college = ctx.db.get(College, ctx.college_id)
        stage = ctx.db.get(Stage, subject.stage_id)
        period = f"{date_from or 'البداية'} ← {date_to or 'اليوم'}"
        data = pdf.attendance_report(f"{college.name} — {subject.name}",
                                     # ‪…‬: تضمين LTR يمنع انعكاس "2026-2027" داخل نص عربي
                                     f"{stage.name if stage else ''} | ‪{subject.academic_year}‬ | الفترة: {period} | "
                                     f"حد الغياب: {settings.absence_limit_count} أو {settings.absence_limit_percent}%",
                                     m, settings)
        return _file(data, "application/pdf", base + ".pdf")
    raise HTTPException(400, "صيغة غير مدعومة")


@router.post("/subjects/{subject_id}/sis-template")
async def upload_sis_template(subject_id: int, import_students: bool = True, file: UploadFile = File(...),
                              ctx: Ctx = Depends(staff)):
    """رفع ملف Excel الأصلي من SIS للمادة (نفس سلوك التطبيق القديم): يُحفظ كقالب للتصدير،
    ويُستورد منه الطلبة ويُربطون بالمادة تلقائياً."""
    ensure_subject_access(ctx, subject_id)
    subject = get_or_404(ctx.db, Subject, subject_id, "المادة غير موجودة")
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "الملف كبير جداً")
    try:
        meta = excel_io.analyse_sis_template(data)
        parsed, _ = excel_io.parse_students(data) if import_students else ([], {})
    except ValueError as e:
        raise HTTPException(400, str(e))
    subject.sis_template, subject.sis_template_name, subject.sis_meta = data, file.filename, meta
    created = enrolled = 0
    errors = []
    if import_students:
        college = ctx.db.get(College, ctx.college_id)
        count = ctx.db.scalar(select(func.count()).select_from(Student))
        by_no = {s.student_no: s for s in ctx.db.scalars(select(Student))}
        by_bc = {s.barcode: s for s in by_no.values()}
        have = set(ctx.db.scalars(select(StudentSubject.student_id).where(StudentSubject.subject_id == subject.id)))
        for p in parsed:
            if p.errors:
                errors.append({"row": p.row, "errors": p.errors})
                continue
            st = by_bc.get(p.barcode) if p.barcode else None
            st = st or by_no.get(p.student_no)
            if st is None:
                if count + created >= college.max_students:
                    errors.append({"row": p.row, "errors": ["تجاوز الحد المسموح لعدد الطلبة"]})
                    continue
                from .students import _new_barcode
                st = Student(full_name=p.full_name, student_no=p.student_no,
                             barcode=p.barcode or _new_barcode(ctx.db), stage_id=subject.stage_id,
                             group_name=p.group or "", phone=p.phone or None)
                ctx.db.add(st)
                ctx.db.flush()
                by_no[st.student_no], by_bc[st.barcode] = st, st
                created += 1
            if st.id not in have:
                ctx.db.add(StudentSubject(student_id=st.id, subject_id=subject.id))
                have.add(st.id)
                enrolled += 1
    audit(ctx.db, "sis_template_uploaded", user=ctx.user, entity="subject", entity_id=subject.id,
          details={"file": file.filename, "created": created, "enrolled": enrolled}, ip=ctx.ip)
    ctx.db.commit()
    return {"template": file.filename, "meta": meta, "students_created": created, "students_enrolled": enrolled,
            "errors": errors}


@router.delete("/subjects/{subject_id}/sis-template")
def delete_sis_template(subject_id: int, ctx: Ctx = Depends(staff)):
    ensure_subject_access(ctx, subject_id)
    subject = get_or_404(ctx.db, Subject, subject_id, "المادة غير موجودة")
    subject.sis_template = subject.sis_template_name = subject.sis_meta = None
    ctx.db.commit()
    return {"ok": True}


# ---------------- لوحة الإحصاءات ----------------
@router.get("/stats/dashboard")
def dashboard(ctx: Ctx = Depends(staff), date_from: dt.date | None = None, date_to: dt.date | None = None):
    db = ctx.db
    settings = get_college_settings(db)
    sq = select(Subject).where(Subject.archived.is_(False))
    if not ctx.is_admin:
        sq = sq.join(SubjectInstructor, SubjectInstructor.subject_id == Subject.id).where(
            SubjectInstructor.user_id == ctx.user.id)
    subjects = db.scalars(sq).unique().all()
    stages = {s.id: s for s in db.scalars(select(Stage))}
    by_subject, by_stage, all_absent = [], {}, {}
    by_date: dict[str, list[int]] = {}
    session_rates = []
    for subj in subjects:
        m = build_matrix(db, subj.id, settings, date_from, date_to)
        n_st, n_se = len(m["students"]), len(m["sessions"])
        if n_st == 0:
            continue
        pres = sum(st["present"] for st in m["students"])
        rate = round(100 * pres / (n_st * n_se), 1) if n_se else None
        by_subject.append({"id": subj.id, "name": subj.name, "rate": rate, "sessions": n_se, "students": n_st,
                           "warnings": sum(st["warning"] for st in m["students"])})
        stg = stages.get(subj.stage_id)
        agg = by_stage.setdefault(subj.stage_id, {"name": stg.name if stg else "-", "p": 0, "t": 0})
        agg["p"] += pres
        agg["t"] += n_st * n_se
        for st in m["students"]:
            a = all_absent.setdefault(st["id"], {"id": st["id"], "full_name": st["full_name"],
                                                 "student_no": st["student_no"], "absent": 0, "warnings": 0})
            a["absent"] += st["absent"]
            a["warnings"] += int(st["warning"])
        for se in m["sessions"]:
            cnt = sum(1 for st in m["students"] if st["records"].get(se["id"], {}).get("status") in ("present", "late"))
            r = round(100 * cnt / n_st, 1)
            session_rates.append({"id": se["id"], "subject": subj.name, "date": se["date"].isoformat(),
                                  "lecture_no": se["lecture_no"], "rate": r, "present": cnt, "students": n_st})
            d = by_date.setdefault(se["date"].isoformat(), [0, 0])
            d[0] += cnt
            d[1] += n_st
    ranked_sessions = sorted(session_rates, key=lambda x: x["rate"])
    return {
        "totals": {"students": db.scalar(select(func.count()).select_from(Student)),
                   "subjects": len(subjects),
                   "sessions": len(session_rates),
                   "records": db.scalar(select(func.count()).select_from(AttendanceRecord)),
                   "face_enrolled": db.scalar(select(func.count()).select_from(Student).where(
                       Student.face_status == "enrolled"))},
        "by_subject": sorted(by_subject, key=lambda x: (x["rate"] is None, x["rate"] or 0)),
        "by_stage": [{"stage_id": k, "name": v["name"], "rate": round(100 * v["p"] / v["t"], 1) if v["t"] else None}
                     for k, v in by_stage.items()],
        "by_date": [{"date": k, "rate": round(100 * v[0] / v[1], 1) if v[1] else None}
                    for k, v in sorted(by_date.items())][-60:],
        "top_absent": sorted(all_absent.values(), key=lambda x: -x["absent"])[:15],
        "worst_sessions": ranked_sessions[:5],
        "best_sessions": ranked_sessions[::-1][:5],
    }


@router.get("/audit")
def college_audit(ctx: Ctx = Depends(college_admin), action: str | None = None, page: int = 1, page_size: int = 100):
    q = select(AuditLog).where(AuditLog.college_id == ctx.college_id)
    if action:
        q = q.where(AuditLog.action == action)
    total = ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    rows = ctx.db.scalars(q.order_by(AuditLog.id.desc()).offset((max(page, 1) - 1) * page_size)
                          .limit(min(page_size, 500))).all()
    return {"total": total, "items": [{"id": r.id, "actor": r.actor, "action": r.action, "entity": r.entity,
                                       "entity_id": r.entity_id, "details": r.details, "ip": r.ip,
                                       "created_at": r.created_at.isoformat()} for r in rows]}


@router.get("/college/overview")
def college_overview(ctx: Ctx = Depends(staff)):
    college = ctx.db.get(College, ctx.college_id)
    return {"name": college.name, "slug": college.slug, "max_students": college.max_students,
            "departments": ctx.db.scalar(select(func.count()).select_from(Department)),
            "students": ctx.db.scalar(select(func.count()).select_from(Student)),
            "open_sessions": ctx.db.scalar(select(func.count()).select_from(LectureSession).where(
                LectureSession.status == "open"))}
