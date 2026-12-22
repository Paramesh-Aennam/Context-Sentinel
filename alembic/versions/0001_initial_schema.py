"""Initial Context Sentinel schema with audit_logs immutability trigger.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=128), nullable=False),
        sa.Column("full_name", sa.String(length=128), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("username"),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)
    op.create_index("ix_users_role", "users", ["role"], unique=False)

    op.create_table(
        "customers",
        sa.Column("customer_id", sa.String(length=32), nullable=False),
        sa.Column("full_name", sa.String(length=128), nullable=False),
        sa.Column("email", sa.String(length=128), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column("segment", sa.String(length=32), nullable=False),
        sa.Column("home_country", sa.String(length=8), nullable=False, server_default="IN"),
        sa.Column("home_city", sa.String(length=64), nullable=False),
        sa.Column("kyc_tier", sa.String(length=16), nullable=False, server_default="tier_2"),
        sa.Column("risk_segment_prior", sa.Float(), nullable=False, server_default="0.05"),
        sa.Column("scenario_tag", sa.String(length=64), nullable=False, server_default="baseline"),
        sa.Column("is_planted_fraud", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("customer_id"),
    )
    op.create_index("ix_customers_segment", "customers", ["segment"], unique=False)

    op.create_table(
        "accounts",
        sa.Column("account_id", sa.String(length=32), nullable=False),
        sa.Column("customer_id", sa.String(length=32), nullable=False),
        sa.Column("account_number_masked", sa.String(length=32), nullable=False),
        sa.Column("account_number_full", sa.String(length=32), nullable=False),
        sa.Column("account_type", sa.String(length=32), nullable=False, server_default="savings"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="INR"),
        sa.Column("balance", sa.Float(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.customer_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_index("ix_accounts_customer_id", "accounts", ["customer_id"], unique=False)

    op.create_table(
        "devices",
        sa.Column("device_id", sa.String(length=32), nullable=False),
        sa.Column("device_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("os_type", sa.String(length=32), nullable=False),
        sa.Column("device_model", sa.String(length=64), nullable=False),
        sa.Column("is_emulator", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("device_id"),
        sa.UniqueConstraint("device_fingerprint"),
    )

    op.create_table(
        "ips",
        sa.Column("ip_id", sa.String(length=32), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=False),
        sa.Column("country_code", sa.String(length=8), nullable=False),
        sa.Column("city", sa.String(length=64), nullable=False),
        sa.Column("asn", sa.String(length=32), nullable=False),
        sa.Column("is_vpn", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_datacenter", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("ip_id"),
    )
    op.create_index("ix_ips_country_code", "ips", ["country_code"], unique=False)

    op.create_table(
        "counterparties",
        sa.Column("counterparty_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("counterparty_type", sa.String(length=32), nullable=False),
        sa.Column("country_code", sa.String(length=8), nullable=False, server_default="IN"),
        sa.Column("bank_code", sa.String(length=32), nullable=False),
        sa.Column("is_super_node_candidate", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("counterparty_id"),
    )
    op.create_index("ix_counterparties_counterparty_type", "counterparties", ["counterparty_type"], unique=False)

    op.create_table(
        "flagged_entities",
        sa.Column("flagged_id", sa.String(length=32), nullable=False),
        sa.Column("entity_type", sa.String(length=24), nullable=False),
        sa.Column("entity_id", sa.String(length=32), nullable=False),
        sa.Column("flag_reason", sa.String(length=128), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="high"),
        sa.Column("source", sa.String(length=64), nullable=False, server_default="internal_intel"),
        sa.Column("flagged_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("flagged_id"),
    )
    op.create_index("ix_flagged_entities_type_id", "flagged_entities", ["entity_type", "entity_id"], unique=False)

    op.create_table(
        "events",
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("customer_id", sa.String(length=32), nullable=False),
        sa.Column("account_id", sa.String(length=32), nullable=False),
        sa.Column("device_id", sa.String(length=32), nullable=True),
        sa.Column("ip_id", sa.String(length=32), nullable=True),
        sa.Column("counterparty_id", sa.String(length=32), nullable=True),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="INR"),
        sa.Column("channel", sa.String(length=24), nullable=False, server_default="mobile_app"),
        sa.Column("country_code", sa.String(length=8), nullable=False, server_default="IN"),
        sa.Column("city", sa.String(length=64), nullable=False, server_default="Bengaluru"),
        sa.Column("is_new_device", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_new_ip", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_new_counterparty", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_vpn", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", JSONType, nullable=False),
        sa.Column("is_fraud_signal_gt", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.account_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["counterparty_id"], ["counterparties.counterparty_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.customer_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["devices.device_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["ip_id"], ["ips.ip_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index("ix_events_customer_id", "events", ["customer_id"], unique=False)
    op.create_index("ix_events_account_id", "events", ["account_id"], unique=False)
    op.create_index("ix_events_device_id", "events", ["device_id"], unique=False)
    op.create_index("ix_events_ip_id", "events", ["ip_id"], unique=False)
    op.create_index("ix_events_counterparty_id", "events", ["counterparty_id"], unique=False)
    op.create_index("ix_events_customer_time", "events", ["customer_id", "event_time"], unique=False)
    op.create_index("ix_events_event_type", "events", ["event_type"], unique=False)
    op.create_index("ix_events_observed_at", "events", ["observed_at"], unique=False)

    op.create_table(
        "cases",
        sa.Column("case_id", sa.String(length=32), nullable=False),
        sa.Column("customer_id", sa.String(length=32), nullable=False),
        sa.Column("account_id", sa.String(length=32), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
        sa.Column("risk_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("risk_tier", sa.String(length=16), nullable=False, server_default="Low"),
        sa.Column("rule_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("behavior_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("graph_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("isolation_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("pattern_tags", JSONType, nullable=False),
        sa.Column("top_reasons", JSONType, nullable=False),
        sa.Column("feature_vector", JSONType, nullable=False),
        sa.Column("subgraph_json", JSONType, nullable=False),
        sa.Column("copilot_summary", JSONType, nullable=True),
        sa.Column("model_version", sa.String(length=32), nullable=False, server_default="v1.0.0"),
        sa.Column("event_count_48h", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_outbound_48h", sa.Float(), nullable=False, server_default="0"),
        sa.Column("last_decision", sa.String(length=24), nullable=True),
        sa.Column("last_decision_reason", sa.Text(), nullable=True),
        sa.Column("last_decision_by", sa.String(length=64), nullable=True),
        sa.Column("last_decision_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.account_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.customer_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("case_id"),
        sa.UniqueConstraint("customer_id"),
    )
    op.create_index("ix_cases_customer_id", "cases", ["customer_id"], unique=True)
    op.create_index("ix_cases_status", "cases", ["status"], unique=False)
    op.create_index("ix_cases_risk_score", "cases", ["risk_score"], unique=False)
    op.create_index("ix_cases_risk_tier", "cases", ["risk_tier"], unique=False)

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("case_id", sa.String(length=32), nullable=True),
        sa.Column("actor_username", sa.String(length=64), nullable=False),
        sa.Column("actor_role", sa.String(length=24), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("before_state", JSONType, nullable=True),
        sa.Column("after_state", JSONType, nullable=True),
        sa.Column("metadata_json", JSONType, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["case_id"], ["cases.case_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_case_id", "audit_logs", ["case_id"], unique=False)
    op.create_index("ix_audit_logs_actor_username", "audit_logs", ["actor_username"], unique=False)
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)
    op.create_index(
        "uq_audit_logs_idempotency_key",
        "audit_logs",
        ["idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "model_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("model_version", sa.String(length=32), nullable=False),
        sa.Column("run_type", sa.String(length=32), nullable=False, server_default="initial_pipeline"),
        sa.Column("triggered_by", sa.String(length=64), nullable=False, server_default="system"),
        sa.Column("params_json", JSONType, nullable=False),
        sa.Column("metrics_json", JSONType, nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_version"),
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
            RETURNS TRIGGER AS $$
            BEGIN
                RAISE EXCEPTION 'audit_logs is strictly append-only: % operations are prohibited', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;")
        op.execute(
            """
            CREATE TRIGGER trg_audit_logs_immutable
            BEFORE UPDATE OR DELETE ON audit_logs
            FOR EACH ROW
            EXECUTE FUNCTION prevent_audit_log_mutation();
            """
        )
    elif bind.dialect.name == "sqlite":
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
            BEFORE UPDATE ON audit_logs
            BEGIN
                SELECT RAISE(ABORT, 'audit_logs is strictly append-only: UPDATE operations are prohibited');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
            BEFORE DELETE ON audit_logs
            BEGIN
                SELECT RAISE(ABORT, 'audit_logs is strictly append-only: DELETE operations are prohibited');
            END;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;")
        op.execute("DROP FUNCTION IF EXISTS prevent_audit_log_mutation();")
    elif bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_update;")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_delete;")

    op.drop_table("model_runs")
    op.drop_index("uq_audit_logs_idempotency_key", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_username", table_name="audit_logs")
    op.drop_index("ix_audit_logs_case_id", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("ix_cases_risk_tier", table_name="cases")
    op.drop_index("ix_cases_risk_score", table_name="cases")
    op.drop_index("ix_cases_status", table_name="cases")
    op.drop_index("ix_cases_customer_id", table_name="cases")
    op.drop_table("cases")
    op.drop_index("ix_events_observed_at", table_name="events")
    op.drop_index("ix_events_event_type", table_name="events")
    op.drop_index("ix_events_customer_time", table_name="events")
    op.drop_index("ix_events_counterparty_id", table_name="events")
    op.drop_index("ix_events_ip_id", table_name="events")
    op.drop_index("ix_events_device_id", table_name="events")
    op.drop_index("ix_events_account_id", table_name="events")
    op.drop_index("ix_events_customer_id", table_name="events")
    op.drop_table("events")
    op.drop_index("ix_flagged_entities_type_id", table_name="flagged_entities")
    op.drop_table("flagged_entities")
    op.drop_index("ix_counterparties_counterparty_type", table_name="counterparties")
    op.drop_table("counterparties")
    op.drop_index("ix_ips_country_code", table_name="ips")
    op.drop_table("ips")
    op.drop_table("devices")
    op.drop_index("ix_accounts_customer_id", table_name="accounts")
    op.drop_table("accounts")
    op.drop_index("ix_customers_segment", table_name="customers")
    op.drop_table("customers")
    op.drop_index("ix_users_role", table_name="users")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_table("users")
