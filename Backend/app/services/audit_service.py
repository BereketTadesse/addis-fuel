import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload
from app.config import settings
from app.models import AuditLog, Profile


def record_audit_log(
    db: Session,
    *,
    admin_profile: Profile | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    previous_values: dict | None = None,
    new_values: dict | None = None,
    reason: str | None = None,
    actor_type: str | None = None,
) -> AuditLog:
    """Record an administrative action in the same transaction as the underlying mutation.

    Admin endpoints receive admin_profile=None only when the caller used X-Admin-Key, so that is
    the default actor for a missing profile; scheduled scripts should pass actor_type="system".
    """
    if actor_type is None:
        actor_type = "admin" if admin_profile is not None else "api_key"
    entry = AuditLog(
        admin_id=admin_profile.id if admin_profile is not None else None,
        actor_type=actor_type,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        previous_values=previous_values,
        new_values=new_values,
        reason=reason,
    )
    db.add(entry)
    return entry


def list_audit_logs(
    db: Session,
    *,
    action: str | None = None,
    entity_type: str | None = None,
    limit: int = 30,
    offset: int = 0,
) -> tuple[list[dict], int]:
    safe_limit = min(max(1, limit), 100)
    safe_offset = max(0, offset)
    filters = []
    if action:
        filters.append(AuditLog.action == action)
    if entity_type:
        filters.append(AuditLog.entity_type == entity_type)

    total = db.scalar(select(func.count(AuditLog.id)).where(*filters)) or 0
    rows = db.scalars(
        select(AuditLog)
        .options(selectinload(AuditLog.admin_profile))
        .where(*filters)
        .order_by(AuditLog.created_at.desc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    items = [
        {
            "id": str(r.id),
            "admin_id": str(r.admin_id) if r.admin_id else None,
            "admin_name": (
                r.admin_profile.display_name
                if r.admin_profile
                else ("Admin API key" if r.actor_type == "api_key" else "system")
            ),
            "actor_type": r.actor_type,
            "action": r.action,
            "entity_type": r.entity_type,
            "entity_id": str(r.entity_id) if r.entity_id else None,
            "previous_values": r.previous_values,
            "new_values": r.new_values,
            "reason": r.reason,
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return items, int(total)


def cleanup_old_audit_logs(db: Session, retention_days: int | None = None) -> int:
    days = retention_days if retention_days is not None else settings.audit_retention_days
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    res = db.execute(delete(AuditLog).where(AuditLog.created_at < cutoff))
    return int(res.rowcount or 0)

