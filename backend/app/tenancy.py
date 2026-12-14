"""العزل بين الكليات (Multi-tenancy) مفروض مركزياً على مستوى ORM:

1) عند كل استعلام (SELECT/UPDATE/DELETE عبر ORM) تُضاف تلقائياً شرط
   `college_id = <كلية الجلسة>` لكل نموذج يرث TenantMixin.
2) عند الحفظ (flush) يُرفض أي كائن تابع لكلية أخرى، ويُملأ college_id تلقائياً إن كان فارغاً.

الكلية الحالية تُحدد في db.info["college_id"] داخل الـ dependency بعد التحقق من المستخدم
(أو من رمز الطالب في الصفحات العامة). إذا لم تُحدد كلية والجلسة ليست "نظامية"
(system=True) فإن أي استعلام على جدول تابع لكلية يُرفض بالكامل — فشل آمن (fail-closed).
"""
from sqlalchemy import event, false
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from .models import TenantMixin


class TenantViolation(Exception):
    pass


def set_tenant(db: Session, college_id: int | None, *, system: bool = False) -> None:
    db.info["college_id"] = college_id
    db.info["tenant_system"] = system


@event.listens_for(Session, "do_orm_execute")
def _add_tenant_criteria(state: ORMExecuteState):
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.execution_options.get("skip_tenant_filter"):
        return
    info = state.session.info
    cid = info.get("college_id")
    if cid is None:
        if info.get("tenant_system"):
            return  # جلسة نظامية (Super Admin للإحصاءات العامة، المهام الخلفية، seed)
        crit = with_loader_criteria(TenantMixin, lambda cls: false(), include_aliases=True)
    else:
        crit = with_loader_criteria(TenantMixin, lambda cls: cls.college_id == cid, include_aliases=True)
    state.statement = state.statement.options(crit)


@event.listens_for(Session, "before_flush")
def _check_tenant_on_write(session: Session, flush_context, instances):
    cid = session.info.get("college_id")
    system = session.info.get("tenant_system")
    for obj in list(session.new) + list(session.dirty):
        if not isinstance(obj, TenantMixin):
            continue
        if cid is None:
            if system:
                continue
            raise TenantViolation("لا يمكن الكتابة على بيانات كلية بدون سياق كلية")
        if obj.college_id is None:
            obj.college_id = cid
        elif obj.college_id != cid:
            raise TenantViolation("محاولة كتابة بيانات تابعة لكلية أخرى")
