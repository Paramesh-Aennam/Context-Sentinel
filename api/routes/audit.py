"""Read-only append-only audit log query routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.auth import get_current_user
from api.database import get_db
from api.models import AuditLog, User
from api.schemas import AuditLogItem, AuditLogListResponse

router = APIRouter(prefix="/api/v1/audit-logs", tags=["audit"])


@router.get("", response_model=AuditLogListResponse)
def list_audit_logs(
    case_id: str | None = Query(default=None),
    action: str | None = Query(default=None),
    actor_username: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    """Return immutable audit log entries ordered newest first."""
    stmt = select(AuditLog)
    count_stmt = select(func.count(AuditLog.id))

    filters = []
    if case_id:
        filters.append(AuditLog.case_id == case_id)
    if action:
        filters.append(AuditLog.action == action)
    if actor_username:
        filters.append(AuditLog.actor_username == actor_username)

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(
        stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)
    ).all()

    items = [
        AuditLogItem(
            id=row.id,
            case_id=row.case_id,
            actor_username=row.actor_username,
            actor_role=row.actor_role,
            action=row.action,
            reason=row.reason,
            idempotency_key=row.idempotency_key,
            before_state=row.before_state,
            after_state=row.after_state,
            metadata=row.metadata_json,
            created_at=row.created_at,
        )
        for row in rows
    ]
    return AuditLogListResponse(items=items, total=total)
