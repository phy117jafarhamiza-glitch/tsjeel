"""إعدادات التطبيق: كل الأسرار تُقرأ من متغيرات البيئة فقط."""
from contextvars import ContextVar
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "development"  # development | production | test
    database_url: str = "sqlite:///./attendance.db"

    # JWT
    jwt_secret: str = "dev-only-change-me-dev-only-change-me"
    access_token_minutes: int = 15
    refresh_token_days: int = 14

    # مفتاح تشفير بصمات الوجه AES-256-GCM (32 بايت بصيغة base64). إلزامي في الإنتاج.
    face_encryption_key: str = ""

    # حساب المطوّر (Super Admin) الأولي
    superadmin_username: str = "superadmin"
    superadmin_password: str = ""

    # عنوان الموقع في روابط الطلبة (التسجيل، الحضور الذاتي). فارغ = عنوان الطلب الحالي،
    # فتعمل الروابط تلقائياً سواء فُتح النظام محلياً أو عبر نفق/نطاق عام.
    public_base_url: str = ""
    cors_origins: str = "http://localhost:5173"

    # حدود محاولات الدخول (brute-force)
    login_rate_limit: int = 10  # محاولة
    login_rate_window_seconds: int = 300

    # خط عربي لتقارير PDF
    pdf_font_path: str = ""

    # صفحة "إنشاء حساب" العامة (تسجيل كلية جديدة مع مديرها).
    # غير مضبوط = مفعّلة محلياً ومعطّلة في الإنتاج؛ اضبطه true/false صراحةً للتحكم.
    allow_registration: bool | None = None

    @property
    def registration_enabled(self) -> bool:
        return self.allow_registration if self.allow_registration is not None else not self.is_production

    @field_validator("database_url")
    @classmethod
    def _normalize_db_url(cls, v: str) -> str:
        """روابط Neon/Render تأتي بصيغة postgres:// أو postgresql:// ؛ نستخدم مشغّل psycopg 3 المثبّت."""
        v = v.strip()
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.env == "production"


request_base_url: ContextVar[str] = ContextVar("request_base_url", default="http://localhost:8000")


def public_base_url() -> str:
    """العنوان العام للروابط: PUBLIC_BASE_URL إن ضُبط، وإلا عنوان الطلب الحالي (يضبطه وسيط في main)."""
    return (get_settings().public_base_url or request_base_url.get()).rstrip("/")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production:
        if len(s.jwt_secret) < 32 or "dev-only" in s.jwt_secret:
            raise RuntimeError("JWT_SECRET ضعيف أو غير مضبوط في الإنتاج")
        if not s.face_encryption_key:
            raise RuntimeError("FACE_ENCRYPTION_KEY مطلوب في الإنتاج")
    return s
