"""Pydantic v2 request/response schemas and standardized error envelope."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


class HealthResponse(BaseModel):
    status: str
    database: str
    service: str = "context-sentinel-api"


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class UserProfile(BaseModel):
    id: int
    username: str
    full_name: str
    role: Literal["analyst", "investigator", "risk_lead"]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfile


class TopReason(BaseModel):
    code: str
    feature: str
    label: str
    contribution: float
    value: Any
    category: str


class CaseSummary(BaseModel):
    case_id: str
    customer_id: str
    customer_name_masked: str
    customer_email_masked: str
    account_number_masked: str
    segment: str
    home_city: str
    window_start: datetime
    window_end: datetime
    status: str
    risk_score: float
    risk_tier: str
    rule_score: float
    behavior_score: float
    graph_score: float
    isolation_score: float
    pattern_tags: list[str]
    top_reasons: list[TopReason]
    event_count_48h: int
    total_outbound_48h: float
    model_version: str
    source_tag: str = "seeded"
    last_decision: str | None = None
    last_decision_at: datetime | None = None
    updated_at: datetime


class CaseListResponse(BaseModel):
    items: list[CaseSummary]
    total: int
    pii_masked: bool = True


class CaseEventItem(BaseModel):
    event_id: str
    event_type: str
    amount: float
    currency: str
    channel: str
    country_code: str
    city: str
    device_id: str | None = None
    ip_id: str | None = None
    counterparty_id: str | None = None
    counterparty_name: str | None = None
    is_new_device: bool
    is_new_ip: bool
    is_new_counterparty: bool
    is_vpn: bool
    event_time: datetime
    observed_at: datetime
    relative_label: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class SubgraphNode(BaseModel):
    id: str
    node_type: str
    label: str
    is_flagged: bool
    is_target: bool
    degree: int
    metadata: dict[str, Any] = Field(default_factory=dict)


class SubgraphEdge(BaseModel):
    source: str
    target: str
    relation: str
    weight: float
    metadata: dict[str, Any] = Field(default_factory=dict)


class SubgraphPayload(BaseModel):
    nodes: list[SubgraphNode]
    edges: list[SubgraphEdge]
    filtered_super_nodes: list[dict[str, Any]] = Field(default_factory=list)


class AuditLogItem(BaseModel):
    id: int
    case_id: str | None = None
    actor_username: str
    actor_role: str
    action: str
    reason: str
    idempotency_key: str | None = None
    before_state: dict[str, Any] | None = None
    after_state: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogItem]
    total: int


class CopilotCitation(BaseModel):
    evidence_id: str
    evidence_type: str
    excerpt: str


class CopilotSummary(BaseModel):
    case_id: str
    summary_text: str
    key_observations: list[str]
    recommended_checks: list[str]
    counter_evidence: list[str]
    citations: list[CopilotCitation]
    provider: str
    model: str
    trace_id: str
    generated_at: datetime
    advisory_only: bool = True
    scores_immutable_verified: bool = True


class CaseDetailResponse(BaseModel):
    case: CaseSummary
    feature_vector: dict[str, Any]
    timeline: list[CaseEventItem]
    subgraph: SubgraphPayload
    audit_history: list[AuditLogItem]
    copilot_summary: CopilotSummary | None = None


class RevealPIIRequest(BaseModel):
    reason: str = Field(default="Investigator PII verification", min_length=3, max_length=500)


class RevealPIIResponse(BaseModel):
    case_id: str
    customer_id: str
    full_name: str
    email: str
    phone: str
    account_number_full: str
    revealed_by: str
    audit_log_id: int
    revealed_at: datetime


AllowedDecisionAction = Literal["Confirm", "Escalate", "Dismiss", "Need info"]


class DecisionRequest(BaseModel):
    action: AllowedDecisionAction
    reason: str = Field(..., min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Disposition reason must contain at least 3 non-whitespace characters.")
        return cleaned


class DecisionResponse(BaseModel):
    case_id: str
    status: str
    action: AllowedDecisionAction
    reason: str
    actor_username: str
    actor_role: str
    audit_log_id: int
    idempotency_key: str | None = None
    idempotent_replay: bool = False
    decided_at: datetime


class AblationModelMetrics(BaseModel):
    model_name: str
    score_key: str
    k: int
    alert_threshold: float
    precision_at_k: float
    recall: float
    false_positive_rate: float
    true_positives: int
    false_positives: int
    top_k_case_ids: list[str]
    flagged_case_ids: list[str]


class ModelRunItem(BaseModel):
    id: int
    model_version: str
    run_type: str
    triggered_by: str
    params_json: dict[str, Any]
    metrics_json: dict[str, Any]
    notes: str | None = None
    created_at: datetime


class AblationMetricsResponse(BaseModel):
    k: int
    dataset_summary: dict[str, Any]
    models: list[AblationModelMetrics]
    latest_model_run: ModelRunItem | None = None
    model_runs: list[ModelRunItem] = Field(default_factory=list)


class FDETuneRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=500)
    apply_reweight: bool = True


class FDETuneResponse(BaseModel):
    previous_version: str
    new_version: str
    feedback_counts: dict[str, int]
    before_metrics: dict[str, Any]
    after_metrics: dict[str, Any]
    holdout_metrics: dict[str, Any] | None = None
    evaluation_note: str | None = None
    tier_counts_before: dict[str, int]
    tier_counts_after: dict[str, int]
    params: dict[str, Any]
    audit_log_id: int


class IngestedCaseItem(BaseModel):
    case_id: str
    customer_id: str
    segment: str
    risk_score: float
    risk_tier: Literal["High", "Medium", "Low"]
    rule_score: float
    behavior_score: float
    graph_score: float
    isolation_score: float
    pattern_tags: list[str]
    top_reasons: list[TopReason]
    event_count_48h: int
    total_outbound_48h: float
    timeline: list[CaseEventItem]
    subgraph: SubgraphPayload
    copilot_summary: CopilotSummary


class CsvIngestResponse(BaseModel):
    filename: str
    detected_format: str
    total_rows: int
    unique_customers: int
    delayed_observation_events: int
    super_nodes_pruned: list[str]
    persisted_to_db: bool = False
    persisted_case_ids: list[str] = Field(default_factory=list)
    cases: list[IngestedCaseItem]
    eval_summary: dict[str, Any] | None = None
