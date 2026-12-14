"""نموذج البيانات. كل جدول تابع لكلية يرث TenantMixin (عمود college_id مفهرس)،
ويُفرض الفلترة عليه مركزياً في app/tenancy.py."""
from __future__ import annotations

import datetime as dt
import enum

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, LargeBinary,
    String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from .db import Base


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Role(str, enum.Enum):
    superadmin = "superadmin"
    college_admin = "college_admin"
    instructor = "instructor"


class AttendanceStatus(str, enum.Enum):
    present = "present"
    late = "late"
    absent = "absent"
    excused = "excused"
    pending = "pending"  # تعرّف وجه بثقة منخفضة بانتظار مراجعة المدرّس


class AttendanceMethod(str, enum.Enum):
    barcode = "barcode"
    face_kiosk = "face_kiosk"
    face_self = "face_self"
    manual = "manual"


class TenantMixin:
    """أي نموذج يرث هذا الصنف يُفلتر تلقائياً حسب كلية المستخدم الحالي."""

    @declared_attr
    def college_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey("colleges.id", ondelete="CASCADE"), index=True, nullable=False)


class College(Base):
    __tablename__ = "colleges"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    max_students: Mapped[int] = mapped_column(Integer, default=5000)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class CollegeSettings(TenantMixin, Base):
    __tablename__ = "college_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    absence_limit_count: Mapped[int] = mapped_column(Integer, default=4)
    absence_limit_percent: Mapped[float] = mapped_column(Float, default=25.0)
    match_threshold: Mapped[float] = mapped_column(Float, default=0.60)   # قبول تلقائي
    review_threshold: Mapped[float] = mapped_column(Float, default=0.45)  # مراجعة يدوية
    late_after_minutes: Mapped[int] = mapped_column(Integer, default=0)   # 0 = معطّل
    require_gps: Mapped[bool] = mapped_column(Boolean, default=False)
    gps_radius_m: Mapped[int] = mapped_column(Integer, default=150)
    device_binding: Mapped[bool] = mapped_column(Boolean, default=False)
    store_thumbnails: Mapped[bool] = mapped_column(Boolean, default=False)
    liveness_required: Mapped[bool] = mapped_column(Boolean, default=True)
    qr_rotation_seconds: Mapped[int] = mapped_column(Integer, default=20)
    time_format: Mapped[str] = mapped_column(String(40), default="%H:%M")
    date_format: Mapped[str] = mapped_column(String(40), default="%Y-%m-%d")
    __table_args__ = (UniqueConstraint("college_id"),)


class User(Base):
    """المستخدمون. Super Admin ليس له college_id؛ بقية الأدوار مرتبطة بكلية واحدة."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int | None] = mapped_column(ForeignKey("colleges.id", ondelete="CASCADE"), index=True, nullable=True)
    username: Mapped[str] = mapped_column(String(80))
    full_name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(String(255))
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    __table_args__ = (UniqueConstraint("college_id", "username"),)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class SetupToken(Base):
    """رابط تفعيل لمرة واحدة لحساب مدير الكلية (طريقة ب: رابط/مفتاح خاص بالكلية)."""
    __tablename__ = "setup_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class Department(TenantMixin, Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    __table_args__ = (UniqueConstraint("college_id", "name"),)


class Stage(TenantMixin, Base):
    __tablename__ = "stages"
    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    level: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (UniqueConstraint("department_id", "name"),)


class Subject(TenantMixin, Base):
    __tablename__ = "subjects"
    id: Mapped[int] = mapped_column(primary_key=True)
    stage_id: Mapped[int] = mapped_column(ForeignKey("stages.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    semester: Mapped[int] = mapped_column(Integer, default=1)
    academic_year: Mapped[str] = mapped_column(String(20), default="")
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    # قالب Excel الأصلي من نظام SIS (إن رُفع) لنعيد التصدير بنفس الشكل بالضبط
    sis_template: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    sis_template_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sis_meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    instructors: Mapped[list["SubjectInstructor"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class SubjectInstructor(TenantMixin, Base):
    __tablename__ = "subject_instructors"
    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    __table_args__ = (UniqueConstraint("subject_id", "user_id"),)


class Student(TenantMixin, Base):
    __tablename__ = "students"
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200))
    student_no: Mapped[str] = mapped_column(String(50))
    barcode: Mapped[str] = mapped_column(String(100))
    stage_id: Mapped[int | None] = mapped_column(ForeignKey("stages.id", ondelete="SET NULL"), index=True, nullable=True)
    group_name: Mapped[str] = mapped_column(String(20), default="")
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    face_status: Mapped[str] = mapped_column(String(20), default="none")  # none | enrolled | needs_reenroll
    pin_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    device_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    thumbnail_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (
        UniqueConstraint("college_id", "student_no"),
        UniqueConstraint("college_id", "barcode"),
        Index("ix_students_college_name", "college_id", "full_name"),
    )


class StudentSubject(TenantMixin, Base):
    __tablename__ = "student_subjects"
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    __table_args__ = (UniqueConstraint("student_id", "subject_id"),)


class FaceTemplate(TenantMixin, Base):
    """بصمة الوجه: متجهات embeddings مشفّرة فقط — لا صور خام."""
    __tablename__ = "face_templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), unique=True)
    embedding_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    dim: Mapped[int] = mapped_column(Integer)
    samples: Mapped[int] = mapped_column(Integer)
    version: Mapped[str] = mapped_column(String(60))
    consent_at: Mapped[dt.datetime] = mapped_column(DateTime)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class EnrollmentLink(TenantMixin, Base):
    __tablename__ = "enrollment_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(10))  # student | group
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=True, index=True)
    stage_id: Mapped[int | None] = mapped_column(ForeignKey("stages.id", ondelete="CASCADE"), nullable=True)
    group_name: Mapped[str | None] = mapped_column(String(20), nullable=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class LectureSession(TenantMixin, Base):
    """جلسة حضور: مادة + تاريخ + محاضرة + مدرّس + حالة + مدة صلاحية."""
    __tablename__ = "attendance_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    instructor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    lecture_no: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | closed
    opened_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    closes_at: Mapped[dt.datetime] = mapped_column(DateTime)
    closed_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    qr_secret: Mapped[str] = mapped_column(String(64))
    self_checkin: Mapped[bool] = mapped_column(Boolean, default=False)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    __table_args__ = (Index("ix_sessions_subject_date", "subject_id", "date"),)


class AttendanceRecord(TenantMixin, Base):
    __tablename__ = "attendance_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("attendance_sessions.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="present")
    method: Mapped[str] = mapped_column(String(12))
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    device_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    client_uuid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    scanned_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    # منع تسجيل الحضور المكرر لنفس الطالب في نفس الجلسة على مستوى قاعدة البيانات
    __table_args__ = (UniqueConstraint("session_id", "student_id"),)


class LivenessChallenge(TenantMixin, Base):
    """تحدٍّ عشوائي يصدره السيرفر لكل محاولة حضور ذاتي (يمنع إعادة استخدام نتائج قديمة)."""
    __tablename__ = "liveness_challenges"
    id: Mapped[int] = mapped_column(primary_key=True)
    nonce: Mapped[str] = mapped_column(String(64), unique=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("attendance_sessions.id", ondelete="CASCADE"))
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"))
    steps: Mapped[list] = mapped_column(JSON)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class ImportJob(TenantMixin, Base):
    __tablename__ = "import_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    committed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class AuditLog(Base):
    """سجل التدقيق. college_id قابل لأن يكون فارغاً لعمليات Super Admin."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int | None] = mapped_column(ForeignKey("colleges.id", ondelete="CASCADE"), index=True, nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor: Mapped[str] = mapped_column(String(120), default="")
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str] = mapped_column(String(60), default="")
    entity_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)


class LoginAttempt(Base):
    """لحماية brute-force بشكل يعمل عبر عدة عمليات (workers)."""
    __tablename__ = "login_attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)


TENANT_MODELS = [m for m in Base.registry.mappers if issubclass(m.class_, TenantMixin)]
