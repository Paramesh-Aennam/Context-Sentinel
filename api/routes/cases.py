"""Case queue, detail, atomic disposition, and authorized PII reveal routes."""

from __future__ import annotations

from datetime import timedelta, timezone
import os
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import (
    SentinelAPIError,
    get_current_user,
    mask_email,
    mask_name,
    require_roles,
)
from api.database import get_db
from api.limiter import limiter
from api.models import (
    Account,
    AuditLog,
    Case,
    Counterparty,
    Customer,
    Event,
    User,
    utcnow,
)
from api.schemas import (
    AuditLogItem,
    CaseDetailResponse,
    CaseEventItem,
    CaseListResponse,
    CaseSummary,
    CopilotSummary,
    DecisionRequest,
    DecisionResponse,
    RevealPIIRequest,
    RevealPIIResponse,
    SubgraphPayload,
    TopReason,
)
from engine.copilot_summary import generate_case_copilot_summary

router = APIRouter(prefix="/api/v1/cases", tags=["cases"])

ACTION_TO_STATUS = {
    "Confirm": ("confirmed", "DECISION_CONFIRM"),
    "Escalate": ("escalated", "DECISION_ESCALATE"),
    "Dismiss": ("dismissed", "DECISION_DISMISS"),
    "Need info": ("need_info", "DECISION_NEED_INFO"),
}


def _to_case_summary(case: Case, customer: Customer, account: Account) -> CaseSummary:
    return CaseSummary(
        case_id=case.case_id,
        customer_id=case.customer_id,
        customer_name_masked=mask_name(customer.full_name),
        customer_email_masked=mask_email(customer.email),
        account_number_masked=account.account_number_masked,
        segment=customer.segment,
        home_city=customer.home_city,
        window_start=case.window_start,
        window_end=case.window_end,
        status=case.status,
        risk_score=round(float(case.risk_score), 2),
        risk_tier=case.risk_tier,
        rule_score=round(float(case.rule_score), 2),
        behavior_score=round(float(case.behavior_score), 2),
        graph_score=round(float(case.graph_score), 2),
        isolation_score=round(float(case.isolation_score), 2),
        pattern_tags=list(case.pattern_tags or []),
        top_reasons=[TopReason(**r) for r in (case.top_reasons or [])],
        event_count_48h=case.event_count_48h,
        total_outbound_48h=round(float(case.total_outbound_48h), 2),
        model_version=case.model_version,
        source_tag="csv_import" if customer.scenario_tag == "csv_import" else "seeded",
        last_decision=case.last_decision,
        last_decision_at=case.last_decision_at,
        updated_at=case.updated_at,
    )


def _to_audit_item(log: AuditLog) -> AuditLogItem:
    return AuditLogItem(
        id=log.id,
        case_id=log.case_id,
        actor_username=log.actor_username,
        actor_role=log.actor_role,
        action=log.action,
        reason=log.reason,
        idempotency_key=log.idempotency_key,
        before_state=log.before_state,
        after_state=log.after_state,
        metadata=log.metadata_json,
        created_at=log.created_at,
    )


def _relative_label(evt_time, window_end) -> str:
    e_utc = evt_time if evt_time.tzinfo else evt_time.replace(tzinfo=timezone.utc)
    w_utc = window_end if window_end.tzinfo else window_end.replace(tzinfo=timezone.utc)
    delta_hrs = (w_utc - e_utc).total_seconds() / 3600.0
    if abs(delta_hrs) < 0.05:
        return "T-0h"
    return f"T-{delta_hrs:.1f}h"


@router.get("", response_model=CaseListResponse)
def list_cases(
    status: str | None = Query(default=None),
    risk_tier: str | None = Query(default=None),
    source: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseListResponse:
    """Return prioritized alert queue with default masked PII."""
    stmt = (
        select(Case, Customer, Account)
        .join(Customer, Case.customer_id == Customer.customer_id)
        .join(Account, Case.account_id == Account.account_id)
    )
    count_stmt = select(func.count(Case.case_id)).join(
        Customer, Case.customer_id == Customer.customer_id
    )

    filters = []
    if status:
        filters.append(Case.status == status)
    if risk_tier:
        filters.append(Case.risk_tier == risk_tier)
    if source == "csv_import":
        filters.append(Customer.scenario_tag == "csv_import")
    elif source == "seeded":
        filters.append(Customer.scenario_tag != "csv_import")
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                Case.case_id.ilike(term),
                Case.customer_id.ilike(term),
                Customer.home_city.ilike(term),
                Customer.segment.ilike(term),
            )
        )

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(
        stmt.order_by(Case.risk_score.desc(), Case.case_id.asc()).limit(limit).offset(offset)
    ).all()

    items = [_to_case_summary(c, cust, acct) for c, cust, acct in rows]
    return CaseListResponse(items=items, total=total, pii_masked=True)


@router.get("/{case_id}", response_model=CaseDetailResponse)
def get_case_detail(
    case_id: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaseDetailResponse:
    """Return full case details, SHAP reasons, chronological timeline, subgraph JSON, and audit history."""
    row = db.execute(
        select(Case, Customer, Account)
        .join(Customer, Case.customer_id == Customer.customer_id)
        .join(Account, Case.account_id == Account.account_id)
        .where(Case.case_id == case_id)
    ).first()
    if row is None:
        raise SentinelAPIError(
            status_code=404,
            code="CASE_NOT_FOUND",
            message=f"Case '{case_id}' was not found.",
            details={"case_id": case_id},
        )

    case, customer, account = row
    event_query = (
        select(Event, Counterparty.name)
        .outerjoin(Counterparty, Event.counterparty_id == Counterparty.counterparty_id)
        .where(Event.customer_id == case.customer_id)
    )
    if customer.scenario_tag != "csv_import":
        timeline_start = case.window_start - timedelta(hours=12)
        event_query = event_query.where(
            Event.event_time >= timeline_start,
            Event.event_time <= case.window_end,
        )
    events_rows = db.execute(
        event_query.order_by(Event.event_time.asc(), Event.event_id.asc())
    ).all()

    timeline = [
        CaseEventItem(
            event_id=e.event_id,
            event_type=e.event_type,
            amount=round(float(e.amount), 2),
            currency=e.currency,
            channel=e.channel,
            country_code=e.country_code,
            city=e.city,
            device_id=e.device_id,
            ip_id=e.ip_id,
            counterparty_id=e.counterparty_id,
            counterparty_name=cp_name,
            is_new_device=e.is_new_device,
            is_new_ip=e.is_new_ip,
            is_new_counterparty=e.is_new_counterparty,
            is_vpn=e.is_vpn,
            event_time=e.event_time,
            observed_at=e.observed_at,
            relative_label=_relative_label(e.event_time, case.window_end),
            metadata=dict(e.metadata_json or {}),
        )
        for e, cp_name in events_rows
    ]

    audit_rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.case_id == case_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    ).all()

    sub_raw = case.subgraph_json or {"nodes": [], "edges": [], "filtered_super_nodes": []}
    subgraph = SubgraphPayload(
        nodes=sub_raw.get("nodes", []),
        edges=sub_raw.get("edges", []),
        filtered_super_nodes=sub_raw.get("filtered_super_nodes", []),
    )

    timeline_dicts = [t.model_dump() for t in timeline]
    copilot_raw = generate_case_copilot_summary(
        case_id=case.case_id,
        customer_id=case.customer_id,
        segment=customer.segment,
        home_city=customer.home_city,
        risk_score=case.risk_score,
        risk_tier=case.risk_tier,
        rule_score=case.rule_score,
        behavior_score=case.behavior_score,
        graph_score=case.graph_score,
        isolation_score=case.isolation_score,
        pattern_tags=list(case.pattern_tags or []),
        top_reasons=list(case.top_reasons or []),
        feature_vector=dict(case.feature_vector or {}),
        timeline=timeline_dicts,
        subgraph=sub_raw,
    )

    return CaseDetailResponse(
        case=_to_case_summary(case, customer, account),
        feature_vector=dict(case.feature_vector or {}),
        timeline=timeline,
        subgraph=subgraph,
        audit_history=[_to_audit_item(a) for a in audit_rows],
        copilot_summary=CopilotSummary(**copilot_raw),
    )


@router.get("/{case_id}/copilot", response_model=CopilotSummary)
def get_case_copilot(
    case_id: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CopilotSummary:
    """Return read-only evidence-grounded copilot summary without mutating scores."""
    detail = get_case_detail(case_id=case_id, _user=_user, db=db)
    assert detail.copilot_summary is not None
    return detail.copilot_summary


@router.post("/{case_id}/reveal-pii", response_model=RevealPIIResponse)
@limiter.limit(lambda: os.getenv("RATE_LIMIT_MUTATION", "60/minute"))
def reveal_case_pii(
    request: Request,
    case_id: str,
    payload: RevealPIIRequest | None = None,
    current_user: User = Depends(require_roles("investigator", "risk_lead")),
    db: Session = Depends(get_db),
) -> RevealPIIResponse:
    """Reveal unmasked synthetic PII for authorized roles and append PII_REVEAL audit entry."""
    row = db.execute(
        select(Case, Customer, Account)
        .join(Customer, Case.customer_id == Customer.customer_id)
        .join(Account, Case.account_id == Account.account_id)
        .where(Case.case_id == case_id)
    ).first()
    if row is None:
        raise SentinelAPIError(
            status_code=404,
            code="CASE_NOT_FOUND",
            message=f"Case '{case_id}' was not found.",
            details={"case_id": case_id},
        )

    case, customer, account = row
    reason = payload.reason if payload is not None else "Investigator PII verification"
    now = utcnow()
    audit_entry = AuditLog(
        case_id=case.case_id,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="PII_REVEAL",
        reason=reason,
        before_state={"pii_masked": True},
        after_state={"pii_masked": False, "customer_id": customer.customer_id},
        metadata_json={"client_ip": request.client.host if request.client else "unknown"},
        created_at=now,
    )
    db.add(audit_entry)
    db.commit()
    db.refresh(audit_entry)

    return RevealPIIResponse(
        case_id=case.case_id,
        customer_id=customer.customer_id,
        full_name=customer.full_name,
        email=customer.email,
        phone=customer.phone,
        account_number_full=account.account_number_full,
        revealed_by=current_user.username,
        audit_log_id=audit_entry.id,
        revealed_at=now,
    )


@router.post("/{case_id}/decision", response_model=DecisionResponse)
@limiter.limit(lambda: os.getenv("RATE_LIMIT_MUTATION", "60/minute"))
def submit_case_decision(
    request: Request,
    case_id: str,
    payload: DecisionRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DecisionResponse:
    """Atomically record an analyst case disposition with row locking and Idempotency-Key deduplication."""
    clean_key = idempotency_key.strip() if idempotency_key else None
    if clean_key == "":
        clean_key = None

    new_status, audit_action = ACTION_TO_STATUS[payload.action]

    try:
        # Acquire row-level lock on PostgreSQL (SELECT ... FOR UPDATE) inside transaction
        case = db.scalar(
            select(Case).where(Case.case_id == case_id).with_for_update()
        )
        if case is None:
            db.rollback()
            raise SentinelAPIError(
                status_code=404,
                code="CASE_NOT_FOUND",
                message=f"Case '{case_id}' was not found.",
                details={"case_id": case_id},
            )

        if clean_key is not None:
            existing_log = db.scalar(
                select(AuditLog).where(AuditLog.idempotency_key == clean_key)
            )
            if existing_log is not None:
                prev_action = (existing_log.metadata_json or {}).get("action")
                if (
                    existing_log.case_id != case_id
                    or prev_action != payload.action
                    or existing_log.reason != payload.reason
                ):
                    db.rollback()
                    raise SentinelAPIError(
                        status_code=409,
                        code="IDEMPOTENCY_CONFLICT",
                        message="Idempotency-Key was already used with a different case or payload.",
                        details={"idempotency_key": clean_key, "existing_case_id": existing_log.case_id},
                    )
                db.rollback()
                return DecisionResponse(
                    case_id=case.case_id,
                    status=case.status,
                    action=payload.action,
                    reason=existing_log.reason,
                    actor_username=existing_log.actor_username,
                    actor_role=existing_log.actor_role,
                    audit_log_id=existing_log.id,
                    idempotency_key=clean_key,
                    idempotent_replay=True,
                    decided_at=existing_log.created_at,
                )

        now = utcnow()
        before_state = {
            "status": case.status,
            "last_decision": case.last_decision,
        }
        after_state = {
            "status": new_status,
            "last_decision": payload.action,
        }

        case.status = new_status
        case.last_decision = payload.action
        case.last_decision_reason = payload.reason
        case.last_decision_by = current_user.username
        case.last_decision_at = now
        case.updated_at = now

        audit_entry = AuditLog(
            case_id=case.case_id,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action=audit_action,
            reason=payload.reason,
            idempotency_key=clean_key,
            before_state=before_state,
            after_state=after_state,
            metadata_json={
                "action": payload.action,
                "advisory_only": True,
                "client_ip": request.client.host if request.client else "unknown",
            },
            created_at=now,
        )
        db.add(audit_entry)
        db.commit()
        db.refresh(audit_entry)

        return DecisionResponse(
            case_id=case.case_id,
            status=case.status,
            action=payload.action,
            reason=payload.reason,
            actor_username=current_user.username,
            actor_role=current_user.role,
            audit_log_id=audit_entry.id,
            idempotency_key=clean_key,
            idempotent_replay=False,
            decided_at=now,
        )

    except IntegrityError as exc:
        db.rollback()
        if clean_key is not None:
            existing_log = db.scalar(
                select(AuditLog).where(AuditLog.idempotency_key == clean_key)
            )
            if existing_log is not None:
                prev_action = (existing_log.metadata_json or {}).get("action")
                if (
                    existing_log.case_id == case_id
                    and prev_action == payload.action
                    and existing_log.reason == payload.reason
                ):
                    case_obj = db.get(Case, case_id)
                    return DecisionResponse(
                        case_id=case_id,
                        status=case_obj.status if case_obj else new_status,
                        action=payload.action,
                        reason=existing_log.reason,
                        actor_username=existing_log.actor_username,
                        actor_role=existing_log.actor_role,
                        audit_log_id=existing_log.id,
                        idempotency_key=clean_key,
                        idempotent_replay=True,
                        decided_at=existing_log.created_at,
                    )
                raise SentinelAPIError(
                    status_code=409,
                    code="IDEMPOTENCY_CONFLICT",
                    message="Idempotency-Key was already used with a different case or payload.",
                    details={"idempotency_key": clean_key},
                ) from exc
        raise
