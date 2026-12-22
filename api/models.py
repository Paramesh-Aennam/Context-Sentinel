"""SQLAlchemy 2.0 ORM models and audit_logs immutability enforcement."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    DDL,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    event,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.database import Base

JSONVariant = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class User(Base):
    """Platform operator user with RBAC role."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class Customer(Base):
    """Synthetic customer entity with PII fields and evaluation-only scenario metadata."""

    __tablename__ = "customers"

    customer_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str] = mapped_column(String(128), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    segment: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    home_country: Mapped[str] = mapped_column(String(8), nullable=False, default="IN")
    home_city: Mapped[str] = mapped_column(String(64), nullable=False)
    kyc_tier: Mapped[str] = mapped_column(String(16), nullable=False, default="tier_2")
    risk_segment_prior: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    # Evaluation-only fields: feature/graph/ML inference must NEVER inspect these columns.
    scenario_tag: Mapped[str] = mapped_column(String(64), nullable=False, default="baseline")
    is_planted_fraud: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    accounts: Mapped[list[Account]] = relationship(back_populates="customer")
    events: Mapped[list[Event]] = relationship(back_populates="customer")
    case: Mapped[Case | None] = relationship(back_populates="customer", uselist=False)


class Account(Base):
    """Customer bank or wallet account."""

    __tablename__ = "accounts"

    account_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_number_masked: Mapped[str] = mapped_column(String(32), nullable=False)
    account_number_full: Mapped[str] = mapped_column(String(32), nullable=False)
    account_type: Mapped[str] = mapped_column(String(32), nullable=False, default="savings")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    balance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    customer: Mapped[Customer] = relationship(back_populates="accounts")


class Device(Base):
    """Observed device fingerprint."""

    __tablename__ = "devices"

    device_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    device_fingerprint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    os_type: Mapped[str] = mapped_column(String(32), nullable=False)
    device_model: Mapped[str] = mapped_column(String(64), nullable=False)
    is_emulator: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class IPAddress(Base):
    """Observed IP endpoint with geo and anonymizer metadata."""

    __tablename__ = "ips"

    ip_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False)
    country_code: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(64), nullable=False)
    asn: Mapped[str] = mapped_column(String(32), nullable=False)
    is_vpn: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_datacenter: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Counterparty(Base):
    """Beneficiary, merchant, or super-node hub entity."""

    __tablename__ = "counterparties"

    counterparty_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    counterparty_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    country_code: Mapped[str] = mapped_column(String(8), nullable=False, default="IN")
    bank_code: Mapped[str] = mapped_column(String(32), nullable=False)
    is_super_node_candidate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class FlaggedEntity(Base):
    """Threat intelligence or prior-confirmed entity watchlist record."""

    __tablename__ = "flagged_entities"
    __table_args__ = (Index("ix_flagged_entities_type_id", "entity_type", "entity_id"),)

    flagged_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(32), nullable=False)
    flag_reason: Mapped[str] = mapped_column(String(128), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="high")
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="internal_intel")
    flagged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Event(Base):
    """Chronological behavioral or payment telemetry event."""

    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_customer_time", "customer_id", "event_time"),
        Index("ix_events_event_type", "event_type"),
        Index("ix_events_observed_at", "observed_at"),
    )

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("customers.customer_id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("accounts.account_id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("devices.device_id", ondelete="SET NULL"), nullable=True, index=True
    )
    ip_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("ips.ip_id", ondelete="SET NULL"), nullable=True, index=True
    )
    counterparty_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("counterparties.counterparty_id", ondelete="SET NULL"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    channel: Mapped[str] = mapped_column(String(24), nullable=False, default="mobile_app")
    country_code: Mapped[str] = mapped_column(String(8), nullable=False, default="IN")
    city: Mapped[str] = mapped_column(String(64), nullable=False, default="Bengaluru")
    is_new_device: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_new_ip: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_new_counterparty: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_vpn: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    # Evaluation-only flag: never accessed by detection or ML scoring modules.
    is_fraud_signal_gt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    customer: Mapped[Customer] = relationship(back_populates="events")


class Case(Base):
    """Aggregated 48-hour customer investigation case with deterministic/ML scores and SHAP reasons."""

    __tablename__ = "cases"

    case_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("customers.customer_id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    account_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("accounts.account_id", ondelete="CASCADE"), nullable=False
    )
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open", index=True)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0, index=True)
    risk_tier: Mapped[str] = mapped_column(String(16), nullable=False, default="Low", index=True)
    rule_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    behavior_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    graph_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    isolation_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    pattern_tags: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    top_reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, nullable=False, default=list)
    feature_vector: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    subgraph_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    copilot_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant, nullable=True, default=None)
    model_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0.0")
    event_count_48h: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_outbound_48h: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    last_decision: Mapped[str | None] = mapped_column(String(24), nullable=True)
    last_decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_decision_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_decision_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now(), onupdate=utcnow
    )

    customer: Mapped[Customer] = relationship(back_populates="case")
    audit_logs: Mapped[list[AuditLog]] = relationship(back_populates="case")


class AuditLog(Base):
    """Strictly append-only compliance and analyst audit trail."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_case_id", "case_id"),
        Index("ix_audit_logs_actor_username", "actor_username"),
        Index("ix_audit_logs_action", "action"),
        Index("ix_audit_logs_created_at", "created_at"),
        Index(
            "uq_audit_logs_idempotency_key",
            "idempotency_key",
            unique=True,
            sqlite_where=text("idempotency_key IS NOT NULL"),
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("cases.case_id", ondelete="RESTRICT"), nullable=True
    )
    actor_username: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(24), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    before_state: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant, nullable=True)
    after_state: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant, nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    case: Mapped[Case | None] = relationship(back_populates="audit_logs")


class ModelRun(Base):
    """Versioned model training, ablation, and FDE feedback tuning record."""

    __tablename__ = "model_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_version: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    run_type: Mapped[str] = mapped_column(String(32), nullable=False, default="initial_pipeline")
    triggered_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    params_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# --- Defense-in-depth immutability enforcement for audit_logs ---

_PG_TRIGGER_FN_DDL = DDL(
    """
    CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
    RETURNS TRIGGER AS $$
    BEGIN
        RAISE EXCEPTION 'audit_logs is strictly append-only: % operations are prohibited', TG_OP;
    END;
    $$ LANGUAGE plpgsql;
    """
)

_PG_DROP_TRIGGER_DDL = DDL("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;")

_PG_CREATE_TRIGGER_DDL = DDL(
    """
    CREATE TRIGGER trg_audit_logs_immutable
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW
    EXECUTE FUNCTION prevent_audit_log_mutation();
    """
)

_SQLITE_UPDATE_TRIGGER_DDL = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
    BEFORE UPDATE ON audit_logs
    BEGIN
        SELECT RAISE(ABORT, 'audit_logs is strictly append-only: UPDATE operations are prohibited');
    END;
    """
)

_SQLITE_DELETE_TRIGGER_DDL = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
    BEFORE DELETE ON audit_logs
    BEGIN
        SELECT RAISE(ABORT, 'audit_logs is strictly append-only: DELETE operations are prohibited');
    END;
    """
)

event.listen(AuditLog.__table__, "after_create", _PG_TRIGGER_FN_DDL.execute_if(dialect="postgresql"))
event.listen(AuditLog.__table__, "after_create", _PG_DROP_TRIGGER_DDL.execute_if(dialect="postgresql"))
event.listen(AuditLog.__table__, "after_create", _PG_CREATE_TRIGGER_DDL.execute_if(dialect="postgresql"))
event.listen(AuditLog.__table__, "after_create", _SQLITE_UPDATE_TRIGGER_DDL.execute_if(dialect="sqlite"))
event.listen(AuditLog.__table__, "after_create", _SQLITE_DELETE_TRIGGER_DDL.execute_if(dialect="sqlite"))


@event.listens_for(AuditLog, "before_update")
def _forbid_audit_log_orm_update(_mapper, _connection, _target) -> None:
    raise RuntimeError("audit_logs is strictly append-only: ORM updates are prohibited")


@event.listens_for(AuditLog, "before_delete")
def _forbid_audit_log_orm_delete(_mapper, _connection, _target) -> None:
    raise RuntimeError("audit_logs is strictly append-only: ORM deletes are prohibited")
