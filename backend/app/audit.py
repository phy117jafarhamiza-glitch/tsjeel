"""سجل التدقيق لكل عملية حساسة. لا تُمرَّر إليه أبداً بيانات بيومترية."""
from sqlalchemy.orm import Session

from .models import AuditLog, User

_FORBIDDEN_KEYS = {"embedding", "embeddings", "password", "token", "thumbnail"}


def audit(db: Session, action: str, *, user: User | None = None, college_id: int | None = None,
          entity: str = "", entity_id=None, details: dict | None = None, ip: str | None = None,
          actor: str | None = None) -> None:
    clean = {k: v for k, v in (details or {}).items() if k.lower() not in _FORBIDDEN_KEYS}
    db.add(AuditLog(
        college_id=college_id if college_id is not None else (user.college_id if user else None),
        user_id=user.id if user else None,
        actor=actor or (user.username if user else ""),
        action=action, entity=entity,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=clean or None, ip=ip,
    ))
