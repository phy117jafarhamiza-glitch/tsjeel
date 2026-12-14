"""بيانات تجريبية (وهمية بالكامل): كليتان، مادتان، عشرون طالباً، وعدة محاضرات سابقة.

التشغيل:  python -m app.seed
لا تشغّله على قاعدة إنتاج فيها بيانات حقيقية.
"""
import datetime as dt
import random

from sqlalchemy import select

from .db import Base, SessionLocal, engine
from .main import bootstrap_superadmin
from .models import (
    AttendanceRecord, College, CollegeSettings, Department, LectureSession, Role, Stage, Student, StudentSubject,
    Subject, SubjectInstructor, User, utcnow,
)
from .security import hash_password, random_token
from .tenancy import set_tenant

DEMO_ADMIN_PW = "Admin12345"
DEMO_TEACHER_PW = "Teacher12345"
FIRST = ["أحمد", "محمد", "علي", "حسين", "زينب", "فاطمة", "مريم", "سارة", "يوسف", "نور", "حسن", "رقية",
         "عباس", "هدى", "كرار", "آية", "مصطفى", "زهراء", "عمر", "ليلى"]
LAST = ["كاظم", "جاسم", "حسن", "عبد الله", "الربيعي", "التميمي", "الجبوري", "العبيدي", "الموسوي", "الساعدي"]

COLLEGES = [
    ("كلية الهندسة (تجريبية)", "engineering", "قسم هندسة الحاسوب", "برمجة الحاسوب", "CS101"),
    ("كلية العلوم (تجريبية)", "science", "قسم الفيزياء", "الفيزياء العامة", "PHY101"),
]


def run():
    Base.metadata.create_all(engine)
    bootstrap_superadmin()
    db = SessionLocal()
    set_tenant(db, None, system=True)
    rnd = random.Random(7)
    names = iter(FIRST)
    if db.scalar(select(College).where(College.slug == "engineering")):
        print("البيانات التجريبية موجودة مسبقاً")
        return
    for c_name, slug, dep_name, subj_name, code in COLLEGES:
        c = College(name=c_name, slug=slug, max_students=1000)
        db.add(c)
        db.flush()
        db.add(CollegeSettings(college_id=c.id))
        admin = User(college_id=c.id, username="admin", full_name="مدير الكلية", role=Role.college_admin.value,
                     password_hash=hash_password(DEMO_ADMIN_PW), must_change_password=False)
        teacher = User(college_id=c.id, username="teacher", full_name="د. مدرّس المادة", role=Role.instructor.value,
                       password_hash=hash_password(DEMO_TEACHER_PW), must_change_password=False)
        db.add_all([admin, teacher])
        dep = Department(college_id=c.id, name=dep_name)
        db.add(dep)
        db.flush()
        stage = Stage(college_id=c.id, department_id=dep.id, name="المرحلة الأولى", level=1)
        db.add(stage)
        db.add(Stage(college_id=c.id, department_id=dep.id, name="المرحلة الثانية", level=2))
        db.flush()
        subj = Subject(college_id=c.id, stage_id=stage.id, name=subj_name, code=code, semester=1,
                       academic_year="2026-2027")
        db.add(subj)
        db.flush()
        db.add(SubjectInstructor(college_id=c.id, subject_id=subj.id, user_id=teacher.id))
        students = []
        for i in range(10):
            st = Student(college_id=c.id, full_name=f"{next(names)} {rnd.choice(LAST)} {rnd.choice(LAST)}",
                         student_no=f"{slug[:3].upper()}2026{i + 1:03d}", barcode=f"{c.id}{1000 + i}",
                         stage_id=stage.id, group_name="A" if i < 5 else "B")
            db.add(st)
            students.append(st)
        db.flush()
        for st in students:
            db.add(StudentSubject(college_id=c.id, student_id=st.id, subject_id=subj.id))
        # خمس محاضرات سابقة بحضور عشوائي (بعض الطلبة يتجاوزون حد الغياب)
        today = utcnow().replace(hour=8, minute=30, second=0, microsecond=0)
        for k in range(5, 0, -1):
            day = today - dt.timedelta(days=7 * k)
            s = LectureSession(college_id=c.id, public_id=random_token(12), subject_id=subj.id,
                               instructor_id=teacher.id, date=day.date(), lecture_no=1, status="closed",
                               opened_at=day, closes_at=day + dt.timedelta(minutes=90),
                               closed_at=day + dt.timedelta(minutes=90), qr_secret=random_token(24))
            db.add(s)
            db.flush()
            for idx, st in enumerate(students):
                p = 0.95 if idx < 6 else (0.6 if idx < 8 else 0.2)
                if rnd.random() < p:
                    db.add(AttendanceRecord(college_id=c.id, session_id=s.id, student_id=st.id, status="present",
                                            method="barcode", created_by=teacher.id,
                                            scanned_at=day + dt.timedelta(minutes=rnd.randint(0, 15))))
    db.commit()
    db.close()
    print("تم إنشاء البيانات التجريبية:")
    for _, slug, *_ in COLLEGES:
        print(f"  /c/{slug}  ->  admin / {DEMO_ADMIN_PW}   |   teacher / {DEMO_TEACHER_PW}")


if __name__ == "__main__":
    run()
