#!/bin/sh
# يجهّز الأسرار تلقائياً عند أول تشغيل إن لم تُضبط في .env، ثم يطبّق الترحيلات ويشغّل الخادم.
set -e

# على المنصات ذات القرص المؤقت (Render وأمثالها) يُعاد توليد الملف عند كل نشر،
# وتغيّر مفتاح التشفير يعني فقدان كل بصمات الوجه. لذلك نشترط تمريرها صراحةً هناك.
if [ "${REQUIRE_SECRETS:-0}" = "1" ]; then
  for v in JWT_SECRET FACE_ENCRYPTION_KEY DATABASE_URL; do
    eval "val=\${$v:-}"
    if [ -z "$val" ]; then
      echo "ERROR: environment variable $v is required (set it in the hosting dashboard)." >&2
      exit 1
    fi
  done
fi

SECRETS=/data/secrets.env
if [ ! -f "$SECRETS" ]; then
  python - <<'PY' > "$SECRETS"
import base64, secrets
print("GEN_JWT_SECRET=" + secrets.token_urlsafe(48))
print("GEN_FACE_ENCRYPTION_KEY=" + base64.b64encode(secrets.token_bytes(32)).decode())
print("GEN_SUPERADMIN_PASSWORD=" + secrets.token_urlsafe(12))
PY
  chmod 600 "$SECRETS"
  FIRST_RUN=1
fi
. "$SECRETS"
[ -z "$JWT_SECRET" ] && export JWT_SECRET="$GEN_JWT_SECRET"
[ -z "$FACE_ENCRYPTION_KEY" ] && export FACE_ENCRYPTION_KEY="$GEN_FACE_ENCRYPTION_KEY"
if [ -z "$SUPERADMIN_PASSWORD" ]; then
  export SUPERADMIN_PASSWORD="$GEN_SUPERADMIN_PASSWORD"
  if [ -n "$FIRST_RUN" ]; then
    echo "================================================================"
    echo " Super Admin: ${SUPERADMIN_USERNAME:-superadmin} / $SUPERADMIN_PASSWORD"
    echo " (saved in volume at $SECRETS — change it or set SUPERADMIN_PASSWORD)"
    echo "================================================================"
  fi
fi

alembic upgrade head
if [ "${SEED_DEMO:-0}" = "1" ]; then python -m app.seed; fi

# PORT تضبطه منصات الاستضافة (Render: 10000)؛ محلياً/Docker Compose: 8000
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips="*" \
  --workers "${WORKERS:-2}"
