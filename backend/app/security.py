"""كلمات المرور (Argon2)، JWT، الرموز العشوائية، وتشفير بصمات الوجه (AES-256-GCM)."""
import base64
import datetime as dt
import hashlib
import hmac
import os
import secrets
import struct

import jwt
import numpy as np
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import get_settings

_ph = PasswordHasher()


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerificationError, InvalidHashError):
        return False


def validate_password_strength(pw: str) -> str | None:
    if len(pw) < 8:
        return "كلمة المرور يجب ألا تقل عن 8 أحرف"
    if pw.isdigit() or pw.isalpha():
        return "كلمة المرور يجب أن تحتوي على أحرف وأرقام"
    return None


def random_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def gen_password(n: int = 12) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(n))
        if validate_password_strength(pw) is None:
            return pw


# ---------------- JWT ----------------
def create_access_token(user_id: int, role: str, college_id: int | None) -> str:
    s = get_settings()
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": str(user_id), "role": role, "cid": college_id, "type": "access",
        "iat": now, "exp": now + dt.timedelta(minutes=s.access_token_minutes),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    payload = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return payload


# ---------------- QR ديناميكي للجلسة ----------------
def session_qr_code(secret: str, window: int) -> str:
    """رمز قصير يتغير كل نافذة زمنية (20–30 ث). HMAC(secret, window)."""
    mac = hmac.new(secret.encode(), struct.pack(">Q", window), hashlib.sha256).digest()
    return base64.b32encode(mac[:10]).decode().rstrip("=")


def current_window(rotation_seconds: int, at: float | None = None) -> int:
    import time
    return int((at if at is not None else time.time()) // max(5, rotation_seconds))


def verify_session_qr(secret: str, code: str, rotation_seconds: int) -> bool:
    w = current_window(rotation_seconds)
    # نقبل النافذة الحالية والسابقة لتعويض تأخر الشبكة
    return any(hmac.compare_digest(session_qr_code(secret, x), (code or "").upper()) for x in (w, w - 1))


# ---------------- تشفير البصمات ----------------
def _face_key() -> bytes:
    raw = get_settings().face_encryption_key
    if not raw:
        # بيئة التطوير فقط: مفتاح مشتق ثابت. الإنتاج يرفض التشغيل بدون مفتاح (config.py).
        return hashlib.sha256(b"dev-face-key-not-for-production").digest()
    key = base64.b64decode(raw)
    if len(key) != 32:
        raise RuntimeError("FACE_ENCRYPTION_KEY يجب أن يكون 32 بايت بصيغة base64")
    return key


def encrypt_bytes(data: bytes, aad: bytes = b"") -> bytes:
    nonce = os.urandom(12)
    return b"v1" + nonce + AESGCM(_face_key()).encrypt(nonce, data, aad)


def decrypt_bytes(blob: bytes, aad: bytes = b"") -> bytes:
    if blob[:2] != b"v1":
        raise ValueError("unknown blob version")
    return AESGCM(_face_key()).decrypt(blob[2:14], blob[14:], aad)


def encrypt_embeddings(vectors: np.ndarray, student_id: int) -> bytes:
    """vectors: مصفوفة (n, dim) float32. الـ AAD يربط النص المشفر بالطالب (يمنع نقله لطالب آخر)."""
    arr = np.asarray(vectors, dtype=np.float32)
    header = struct.pack(">II", arr.shape[0], arr.shape[1])
    return encrypt_bytes(header + arr.tobytes(), aad=f"student:{student_id}".encode())


def decrypt_embeddings(blob: bytes, student_id: int) -> np.ndarray:
    raw = decrypt_bytes(blob, aad=f"student:{student_id}".encode())
    n, d = struct.unpack(">II", raw[:8])
    return np.frombuffer(raw[8:], dtype=np.float32).reshape(n, d)
