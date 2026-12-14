"""مطابقة بصمات الوجه على السيرفر.

الواجهة (المتصفح) تستخرج متجه الـ embedding بمكتبة @vladmandic/human (نموذج faceres، 1024 بُعداً)
وترسل المتجه فقط. السيرفر يحتفظ بالبصمات مشفّرة ويجري المقارنة النهائية هنا (cosine similarity)،
فلا تخرج بصمات الطلبة المخزنة من السيرفر أبداً.
"""
from __future__ import annotations

import numpy as np
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FaceTemplate
from ..security import decrypt_embeddings

MODEL_VERSION = "human-faceres-v1"
ALLOWED_DIMS = {128, 192, 512, 1024}
MIN_SAMPLES, MAX_SAMPLES = 3, 8
SAME_PERSON_MIN = 0.40  # حد أدنى للتشابه بين لقطات التسجيل نفسها (تشمل لقطات بزاوية التفات)


def to_vector(raw: list[float]) -> np.ndarray:
    v = np.asarray(raw, dtype=np.float32)
    if v.ndim != 1 or v.shape[0] not in ALLOWED_DIMS or not np.all(np.isfinite(v)):
        raise HTTPException(400, "بصمة وجه غير صالحة")
    n = float(np.linalg.norm(v))
    if n < 1e-6:
        raise HTTPException(400, "بصمة وجه غير صالحة")
    return v / n


def validate_enrollment(samples: list[list[float]]) -> np.ndarray:
    if not (MIN_SAMPLES <= len(samples) <= MAX_SAMPLES):
        raise HTTPException(400, f"المطلوب من {MIN_SAMPLES} إلى {MAX_SAMPLES} لقطات")
    vecs = np.stack([to_vector(s) for s in samples])
    if len({v.shape[0] for v in vecs}) != 1:
        raise HTTPException(400, "أبعاد البصمات غير متطابقة")
    sims = vecs @ vecs.T
    iu = np.triu_indices(len(vecs), 1)
    if float(sims[iu].min()) < SAME_PERSON_MIN:
        raise HTTPException(400, "اللقطات لا تبدو لنفس الشخص. أعد التسجيل بإضاءة جيدة ووجه واحد فقط")
    if float(sims[iu].max()) > 0.9999:
        raise HTTPException(400, "اللقطات متطابقة تماماً (صورة ثابتة؟). حرّك رأسك حسب التوجيهات")
    return vecs


def similarity(probe: np.ndarray, templates: np.ndarray) -> float:
    """أعلى تشابه cosine بين المتجه وأي من لقطات الطالب المسجلة، ومتوسطها المُطبّع."""
    centroid = templates.mean(axis=0)
    centroid /= np.linalg.norm(centroid) + 1e-9
    return float(max((templates @ probe).max(), centroid @ probe))


def load_template(db: Session, student_id: int) -> np.ndarray | None:
    ft = db.scalar(select(FaceTemplate).where(FaceTemplate.student_id == student_id))
    if not ft:
        return None
    return decrypt_embeddings(ft.embedding_encrypted, student_id)


def identify(db: Session, probe: np.ndarray, candidate_ids: list[int]) -> list[tuple[int, float]]:
    """1:N ضمن طلبة المادة فقط. يعيد قائمة (student_id, score) مرتبة تنازلياً."""
    if not candidate_ids:
        return []
    fts = db.scalars(select(FaceTemplate).where(FaceTemplate.student_id.in_(candidate_ids))).all()
    scores = []
    for ft in fts:
        t = decrypt_embeddings(ft.embedding_encrypted, ft.student_id)
        if t.shape[1] != probe.shape[0]:
            continue
        scores.append((ft.student_id, similarity(probe, t)))
    scores.sort(key=lambda x: -x[1])
    return scores


def check_liveness(evidence: dict | None, required_steps: list[str] | None, enforce: bool) -> tuple[bool, str]:
    """فحص أدلة الحيوية القادمة من المتصفح:
    - real: درجة نموذج anti-spoof (صورة مطبوعة/شاشة) ≥ 0.5
    - live: درجة نموذج liveness ≥ 0.5
    - steps: الحركات المطلوبة (يحددها السيرفر عشوائياً) يجب أن تُنفّذ بالترتيب
    """
    if not enforce:
        return True, ""
    if not evidence:
        return False, "لم يتم إجراء فحص الحيوية"
    real, live = float(evidence.get("real", 0)), float(evidence.get("live", 0))
    if real < 0.5:
        return False, "يبدو أن الصورة من شاشة أو ورقة مطبوعة"
    if live < 0.5:
        return False, "فشل فحص الحيوية، حاول مجدداً بإضاءة أفضل"
    if required_steps:
        done = [s.get("step") for s in evidence.get("steps", []) if isinstance(s, dict)]
        it = iter(done)
        if not all(any(x == step for x in it) for step in required_steps):
            return False, "لم تُنفّذ حركات التحقق المطلوبة"
    return True, ""
