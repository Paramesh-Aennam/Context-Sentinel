export type UserRole = 'analyst' | 'investigator' | 'risk_lead';

export type CaseStatus = 'open' | 'confirmed' | 'escalated' | 'dismissed' | 'need_info';

export type DecisionAction = 'Confirm' | 'Escalate' | 'Dismiss' | 'Need info';

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details: Record<string, unknown>;
  };
}

export interface UserProfile {
  id: number;
  username: string;
  full_name: string;
  role: UserRole;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserProfile;
}

export interface TopReason {
  code: string;
  feature: string;
  label: string;
  contribution: number;
  value: number | string;
  category: string;
}

export interface CaseSummary {
  case_id: string;
  customer_id: string;
  customer_name_masked: string;
  customer_email_masked: string;
  account_number_masked: string;
  segment: string;
  home_city: string;
  window_start: string;
  window_end: string;
  status: CaseStatus;
  risk_score: number;
  risk_tier: 'High' | 'Medium' | 'Low';
  rule_score: number;
  behavior_score: number;
  graph_score: number;
  isolation_score: number;
  pattern_tags: string[];
  top_reasons: TopReason[];
  event_count_48h: number;
  total_outbound_48h: number;
  model_version: string;
  source_tag?: string;
  last_decision: string | null;
  last_decision_at: string | null;
  updated_at: string;
}

export interface CaseListResponse {
  items: CaseSummary[];
  total: number;
  pii_masked: boolean;
}

export interface CaseEventItem {
  event_id: string;
  event_type: string;
  amount: number;
  currency: string;
  channel: string;
  country_code: string;
  city: string;
  device_id: string | null;
  ip_id: string | null;
  counterparty_id: string | null;
  counterparty_name: string | null;
  is_new_device: boolean;
  is_new_ip: boolean;
  is_new_counterparty: boolean;
  is_vpn: boolean;
  event_time: string;
  observed_at: string;
  relative_label: string;
  metadata: Record<string, unknown>;
}

export interface SubgraphNode {
  id: string;
  node_type: string;
  label: string;
  is_flagged: boolean;
  is_target: boolean;
  degree: number;
  metadata: Record<string, unknown>;
}

export interface SubgraphEdge {
  source: string;
  target: string;
  relation: string;
  weight: number;
  metadata: Record<string, unknown>;
}

export interface FilteredSuperNode {
  id: string;
  node_type: string;
  label: string;
  raw_degree: number;
  reason: string;
}

export interface SubgraphPayload {
  nodes: SubgraphNode[];
  edges: SubgraphEdge[];
  filtered_super_nodes: FilteredSuperNode[];
}

export interface AuditLogItem {
  id: number;
  case_id: string | null;
  actor_username: string;
  actor_role: string;
  action: string;
  reason: string;
  idempotency_key: string | null;
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface CopilotCitation {
  evidence_id: string;
  evidence_type: string;
  excerpt: string;
}

export interface CopilotSummary {
  case_id: string;
  summary_text: string;
  key_observations: string[];
  recommended_checks: string[];
  counter_evidence: string[];
  citations: CopilotCitation[];
  provider: string;
  model: string;
  trace_id: string;
  generated_at: string;
  advisory_only: boolean;
  scores_immutable_verified: boolean;
}

export interface CaseDetailResponse {
  case: CaseSummary;
  feature_vector: Record<string, number | string | boolean>;
  timeline: CaseEventItem[];
  subgraph: SubgraphPayload;
  audit_history: AuditLogItem[];
  copilot_summary: CopilotSummary | null;
}

export interface RevealPIIResponse {
  case_id: string;
  customer_id: string;
  full_name: string;
  email: string;
  phone: string;
  account_number_full: string;
  revealed_by: string;
  audit_log_id: number;
  revealed_at: string;
}

export interface DecisionResponse {
  case_id: string;
  status: CaseStatus;
  action: DecisionAction;
  reason: string;
  actor_username: string;
  actor_role: string;
  audit_log_id: number;
  idempotency_key: string | null;
  idempotent_replay: boolean;
  decided_at: string;
}

export interface AblationModelMetrics {
  model_name: string;
  score_key: string;
  k: number;
  alert_threshold: number;
  precision_at_k: number;
  recall: number;
  false_positive_rate: number;
  true_positives: number;
  false_positives: number;
  top_k_case_ids: string[];
  flagged_case_ids: string[];
}

export interface ModelRunItem {
  id: number;
  model_version: string;
  run_type: string;
  triggered_by: string;
  params_json: Record<string, unknown>;
  metrics_json: Record<string, unknown>;
  notes: string | null;
  created_at: string;
}

export interface AblationMetricsResponse {
  k: number;
  dataset_summary: Record<string, unknown>;
  models: AblationModelMetrics[];
  latest_model_run: ModelRunItem | null;
  model_runs: ModelRunItem[];
}

export interface FDETuneResponse {
  previous_version: string;
  new_version: string;
  feedback_counts: Record<string, number>;
  before_metrics: Record<string, unknown>;
  after_metrics: Record<string, unknown>;
  holdout_metrics?: {
    holdout_case_count: number;
    holdout_fraud_count: number;
    reviewed_feedback_count: number;
    overlap_warning?: string;
    models?: AblationModelMetrics[];
  } | null;
  evaluation_note?: string | null;
  tier_counts_before: Record<string, number>;
  tier_counts_after: Record<string, number>;
  params: Record<string, unknown>;
  audit_log_id: number;
}

export interface IngestedCaseItem {
  case_id: string;
  customer_id: string;
  segment: string;
  risk_score: number;
  risk_tier: 'High' | 'Medium' | 'Low';
  rule_score: number;
  behavior_score: number;
  graph_score: number;
  isolation_score: number;
  pattern_tags: string[];
  top_reasons: TopReason[];
  event_count_48h: number;
  total_outbound_48h: number;
  timeline: CaseEventItem[];
  subgraph: SubgraphPayload;
  copilot_summary: CopilotSummary;
}

export interface CsvIngestResponse {
  filename: string;
  detected_format: string;
  total_rows: number;
  unique_customers: number;
  delayed_observation_events: number;
  super_nodes_pruned: string[];
  persisted_to_db?: boolean;
  persisted_case_ids?: string[];
  cases: IngestedCaseItem[];
  eval_summary?: Record<string, unknown> | null;
}
