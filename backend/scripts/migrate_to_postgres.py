"""نقل بيانات كلياتك من قاعدة الحاسبة (SQLite) إلى قاعدة الإنترنت (Neon Postgres).

- يُنشئ الجداول في القاعدة الجديدة (alembic upgrade head) إن لم تكن موجودة.
- ينقل كلياتك فقط مع كل بياناتها، بالمعرّفات نفسها (ضروري لفك تشفير بصمات الوجه).
- الكليتان التجريبيتان (engineering, science) لا تُنقلان إلا إن طلبتهما صراحةً.
- لا يكتب شيئاً إن كانت القاعدة الجديدة تحتوي كليات مسبقاً.

الاستخدام (من مجلد backend):
    python -m scripts.migrate_to_postgres --target "postgresql://..."
    python -m scripts.migrate_to_postgres --target "..." --slugs college-abc123 another-college
"""
import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, select, text

BACKEND = Path(__file__).resolve().parent.parent
DEMO_SLUGS = {"engineering", "science"}
SKIP_TABLES = {"login_attempts", "refresh_tokens", "setup_tokens", "liveness_challenges", "alembic_version"}


def normalize(url: str) -> str:
    url = url.strip().strip('"').strip("'")
    for p in ("postgres://", "postgresql://"):
        if url.startswith(p):
            return "postgresql+psycopg://" + url[len(p):]
    return url


def upgrade_schema(target_url: str) -> None:
    from alembic import command
    from alembic.config import Config
    os.environ["DATABASE_URL"] = target_url  # يقرؤه alembic/env.py عبر get_settings()
    from app.config import get_settings
    get_settings.cache_clear()
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", required=True, help="رابط قاعدة Postgres (Neon)")
    ap.add_argument("--source", default=str(BACKEND / "attendance.db"), help="ملف SQLite المحلي")
    ap.add_argument("--slugs", nargs="*", help="رموز الكليات المطلوب نقلها (الافتراضي: كل الكليات غير التجريبية)")
    a = ap.parse_args(argv)

    if not Path(a.source).exists():
        print(f"لم أجد قاعدة البيانات المحلية: {a.source}")
        return 1
    target_url = normalize(a.target)
    src = create_engine(f"sqlite:///{a.source}")

    with src.connect() as s:
        colleges = s.execute(text("select id, slug, name from colleges")).all()
    wanted = set(a.slugs) if a.slugs else {c.slug for c in colleges} - DEMO_SLUGS
    chosen = [c for c in colleges if c.slug in wanted]
    if not chosen:
        print("لا توجد كليات للنقل. الكليات الموجودة:", ", ".join(c.slug for c in colleges))
        return 1
    ids = [c.id for c in chosen]
    print("الكليات التي ستُنقل:")
    for c in chosen:
        print(f"  - {c.name} ({c.slug})")

    print("تجهيز الجداول في القاعدة الجديدة…")
    upgrade_schema(target_url)

    sys.path.insert(0, str(BACKEND))
    from app.db import Base
    import app.models  # noqa: F401  (تسجيل الجداول)

    dst = create_engine(target_url, pool_pre_ping=True)
    with dst.connect() as d:
        if d.execute(select(func.count()).select_from(Base.metadata.tables["colleges"])).scalar():
            print("القاعدة الجديدة تحتوي كليات مسبقاً؛ لم يُنقل شيء (لتجنّب التكرار).")
            return 1

    src_tables = set(inspect(src).get_table_names())
    total = 0
    with src.connect() as s, dst.begin() as d:
        user_ids: set[int] = set()
        for table in Base.metadata.sorted_tables:
            if table.name in SKIP_TABLES or table.name not in src_tables:
                continue
            if table.name == "colleges":
                q = select(table).where(table.c.id.in_(ids))
            elif "college_id" in table.c:
                q = select(table).where(table.c.college_id.in_(ids))
            else:
                continue
            rows = [dict(r._mapping) for r in s.execute(q)]
            if table.name == "users":
                user_ids = {r["id"] for r in rows}
            if table.name == "audit_logs":  # سجلات قد تشير لمطوّر النظام في القاعدة القديمة
                for r in rows:
                    if r.get("user_id") not in user_ids:
                        r["user_id"] = None
            if rows:
                d.execute(table.insert(), rows)
            print(f"  {table.name}: {len(rows)}")
            total += len(rows)

        if dst.dialect.name == "postgresql":  # ضبط العدّادات بعد إدخال معرّفات صريحة
            for table in Base.metadata.sorted_tables:
                if "id" in table.c and table.c.id.autoincrement and table.name not in SKIP_TABLES:
                    d.execute(text(
                        f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM {table.name}), 0) + 1, false)"))
    print(f"تم النقل: {total} سجلاً.")
    print("مهم: استخدم في Render قيمة FACE_ENCRYPTION_KEY نفسها الموجودة في backend\\.env وإلا تعذّر قراءة بصمات الوجه.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
