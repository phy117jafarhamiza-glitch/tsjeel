"""نقطة دخول FastAPI."""
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select

from . import tenancy  # noqa: F401  (تسجيل مستمعي العزل بين الكليات)
from .config import get_settings, request_base_url
from .db import Base, SessionLocal, engine
from .models import Role, User
from .routers import academic, auth, face, reports, sessions, students, superadmin
from .security import hash_password
from .tenancy import TenantViolation, set_tenant

log = logging.getLogger("attendance")


def bootstrap_superadmin():
    s = get_settings()
    if not s.superadmin_password:
        return
    db = SessionLocal()
    try:
        set_tenant(db, None, system=True)
        exists = db.scalar(select(User).where(User.role == Role.superadmin.value, User.username == s.superadmin_username))
        if not exists:
            db.add(User(username=s.superadmin_username, full_name="مطوّر النظام", role=Role.superadmin.value,
                        password_hash=hash_password(s.superadmin_password), must_change_password=False))
            db.commit()
            log.info("superadmin created")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("AUTO_CREATE_TABLES", "1" if not get_settings().is_production else "0") == "1":
        Base.metadata.create_all(engine)  # التطوير فقط؛ الإنتاج يستخدم Alembic
    bootstrap_superadmin()
    yield


app = FastAPI(title="نظام حضور الطلبة", version="1.0.0", lifespan=lifespan,
              docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)

app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_list, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition", "X-Count", "X-Link"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    request_base_url.set(str(request.base_url))  # لبناء روابط الطلبة عند عدم ضبط PUBLIC_BASE_URL
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Permissions-Policy", "camera=(self), geolocation=(self), microphone=()")
    if get_settings().is_production:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if not request.url.path.startswith("/api/docs"):
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
            "script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
            "connect-src 'self' data: blob:; worker-src 'self' blob:; font-src 'self' data:")
    return resp


@app.exception_handler(TenantViolation)
async def tenant_violation(_req, exc):
    log.warning("tenant violation: %s", exc)
    return JSONResponse({"detail": "غير مسموح"}, status_code=403)


for r in (auth, superadmin, academic, students, sessions, reports, face):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    return {"ok": True}


# ---------- مسح نسخة الواجهة المخزّنة في المتصفح ----------
# تحت /api حتى لا يعترضها الـService Worker القديم (الملاحة إلى /api مستثناة منه).
# تمسح الـService Worker والذاكرة المؤقتة فقط، ولا تمس IndexedDB (طابور المسح دون اتصال).
_REFRESH_HTML = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>تحديث التطبيق</title></head>
<body style="font-family:sans-serif;text-align:center;padding:3rem;background:#1F4E78;color:#fff">
<h2>جارٍ تحديث التطبيق…</h2><p>ستنتقل إلى صفحة الدخول خلال ثوانٍ.</p>
<script src="/api/refresh-app.js"></script></body></html>"""

_REFRESH_JS = """(async () => {
  try {
    if ('serviceWorker' in navigator) {
      for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister();
    }
    if (window.caches) for (const k of await caches.keys()) await caches.delete(k);
  } catch (e) { console.warn(e); }
  location.replace('/login');
})();"""


@app.get("/api/refresh-app", include_in_schema=False)
def refresh_app():
    from fastapi.responses import HTMLResponse
    return HTMLResponse(_REFRESH_HTML, headers={"Cache-Control": "no-store"})


@app.get("/api/refresh-app.js", include_in_schema=False)
def refresh_app_js():
    from fastapi.responses import Response
    return Response(_REFRESH_JS, media_type="application/javascript", headers={"Cache-Control": "no-store"})


# ---------- تقديم واجهة React المبنية (PWA) ----------
STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parent.parent / "static"))
if STATIC_DIR.exists():
    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        target = (STATIC_DIR / full_path).resolve()
        if full_path and target.is_file() and STATIC_DIR.resolve() in target.parents:
            headers = {}
            if "/assets/" in f"/{full_path}" or full_path.startswith("models/"):
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            elif full_path in ("sw.js", "registerSW.js", "manifest.webmanifest") or full_path.startswith("workbox-"):
                headers["Cache-Control"] = "no-cache"  # ليصل التحديث فوراً
            return FileResponse(target, headers=headers)
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})
