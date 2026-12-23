# Context Sentinel — Frozen System Contracts (`docs/CONTRACTS.md`)

**Project:** Context Sentinel (Virtusa Jatayu Season 6 — Use Case 2: Forward Deployed Engineering, Behavioral Fraud Intelligence, Team Mark33)  
**Contract Status:** Phase 6 Final Frozen Contract (All Endpoints & Invariants Verified)

---

## 1. Non-Negotiable System Invariants

1. **No Placeholders:** Zero `# TODO`, `pass`, stub functions, hardcoded UI scores, or mock-only endpoints.
2. **Advisory-Only Boundary:** Context Sentinel NEVER auto-freezes accounts, blocks transactions, places holds, or mutates external payment states. All risk scores and copilot summaries are strictly decision-support for human reviewers.
3. **Score vs. Narrative Separation:** Deterministic behavioral rules + ML (`IsolationForest`, `LightGBM`) + `SHAP` exclusively own `risk_score` (`0–100`), `risk_tier` (`High` / `Medium` / `Low`), and `top_reasons`. The read-only copilot module may NEVER alter scores, tiers, or reason codes.
4. **Point-in-Time & Super-Node Hygiene:**
   - Behavioral baselines process events strictly chronologically (`event_time`) with zero lookahead bias using Median + MAD (`1.4826 * MAD`, floored) and segment cold-start fallback when `prior_tx_count < 3`.
   - Graph traversal filters benign super-nodes with `degree > 15` (configurable via `SUPER_NODE_DEGREE_LIMIT`, default `15`) so shared utility/payroll/NAT hubs do not pollute mule-ring discovery.
   - Ground-truth evaluation columns (`scenario_tag`, `is_planted_fraud`, `is_fraud_signal_gt`) are strictly isolated from feature, graph, and scoring engines.
5. **Default PII Masking:** Customer personal identifiers (`full_name`, `email`, `phone`, `account_number_full`) are masked in all default API responses (`GET /cases`, `GET /cases/{id}`, `GET /audit-logs`, copilot summaries); synthetic system IDs (`CUST_xxxx`) are retained for correlation. Unmasking PII requires `POST /api/v1/cases/{case_id}/reveal-pii` by `investigator` or `risk_lead` and writes a `PII_REVEAL` row to `audit_logs`.
6. **Append-Only Auditability:** `audit_logs` is strictly immutable. No `UPDATE`, `PATCH`, or `DELETE` endpoints or ORM mutations exist, and a database-level trigger (`prevent_audit_log_mutation`) raises an exception on any `UPDATE` or `DELETE`.
7. **Atomic Dispositions:** `POST /api/v1/cases/{case_id}/decision` runs inside a single database transaction with row locking (`SELECT ... FOR UPDATE`), validates a non-empty `reason`, enforces `Idempotency-Key` deduplication, updates `cases.status`, and appends an immutable `audit_logs` entry.

---

## 2. Database Schema Summary (PostgreSQL 16 / SQLAlchemy 2.0)

| Table | Primary Key | Key Columns & Relationships | Indexes / Constraints |
|---|---|---|---|
| `users` | `id` (Integer) | `username`, `email`, `full_name`, `hashed_password`, `role`, `is_active` | Unique `username`, `email` |
| `customers` | `customer_id` (String) | `full_name`, `email`, `phone`, `segment`, `home_country`, `home_city`, `kyc_tier`, `risk_segment_prior`, `scenario_tag` (eval only), `is_planted_fraud` (eval only) | Indexed `segment` |
| `accounts` | `account_id` (String) | `customer_id` (FK), `account_number_masked`, `account_number_full`, `account_type`, `currency`, `balance`, `status`, `opened_at` | Indexed `customer_id` |
| `devices` | `device_id` (String) | `device_fingerprint`, `os_type`, `device_model`, `is_emulator`, `first_seen_at` | Unique `device_fingerprint` |
| `ips` | `ip_id` (String) | `ip_address`, `country_code`, `city`, `asn`, `is_vpn`, `is_datacenter`, `first_seen_at` | Indexed `country_code` |
| `counterparties` | `counterparty_id` (String) | `name`, `counterparty_type`, `country_code`, `bank_code`, `is_super_node_candidate` | Indexed `counterparty_type` |
| `flagged_entities` | `flagged_id` (String) | `entity_type`, `entity_id`, `flag_reason`, `severity`, `source`, `flagged_at` | Composite index `(entity_type, entity_id)` |
| `events` | `event_id` (String) | `customer_id` (FK), `account_id` (FK), `device_id` (FK), `ip_id` (FK), `counterparty_id` (FK), `event_type`, `amount`, `currency`, `channel`, `country_code`, `city`, `is_new_device`, `is_new_ip`, `is_new_counterparty`, `is_vpn`, `event_time`, `observed_at`, `metadata_json`, `is_fraud_signal_gt` (eval only) | Composite index `(customer_id, event_time)`, `event_type`, `observed_at` |
| `cases` | `case_id` (String) | `customer_id` (FK, unique), `account_id` (FK), `window_start`, `window_end`, `status`, `risk_score`, `risk_tier`, `rule_score`, `behavior_score`, `graph_score`, `isolation_score`, `pattern_tags`, `top_reasons`, `feature_vector`, `subgraph_json`, `copilot_summary`, `model_version`, `event_count_48h`, `total_outbound_48h`, `last_decision`, `last_decision_reason`, `last_decision_by`, `last_decision_at` | Indexed `risk_score`, `risk_tier`, `status`, `customer_id` |
| `audit_logs` | `id` (Integer) | `case_id` (FK nullable), `actor_username`, `actor_role`, `action`, `reason`, `idempotency_key`, `before_state`, `after_state`, `metadata_json`, `created_at` | Partial unique index `uq_audit_logs_idempotency_key` on `idempotency_key` where non-null; DB trigger blocks `UPDATE` & `DELETE` |
| `model_runs` | `id` (Integer) | `model_version` (unique), `run_type`, `triggered_by`, `params_json`, `metrics_json`, `notes`, `created_at` | Unique `model_version` |

---

## 3. RBAC Matrix

| Capability / Endpoint | `analyst` | `investigator` | `risk_lead` | Notes |
|---|---|---|---|---|
| `GET /health` | Public | Public | Public | No auth required |
| `POST /api/v1/auth/login` | Public | Public | Public | Rate-limited |
| `GET /api/v1/auth/me` | Allow | Allow | Allow | Returns active user claims |
| `GET /api/v1/cases` | Allow | Allow | Allow | PII always masked |
| `GET /api/v1/cases/{case_id}` | Allow | Allow | Allow | PII always masked |
| `POST /api/v1/cases/{case_id}/reveal-pii` | **403** | Allow | Allow | Logs `PII_REVEAL` to `audit_logs` |
| `POST /api/v1/cases/{case_id}/decision` | Allow | Allow | Allow | Atomic + `Idempotency-Key` + `audit_logs` |
| `GET /api/v1/cases/{case_id}/copilot` | Allow | Allow | Allow | Read-only grounded narrative |
| `GET /api/v1/audit-logs` | Allow | Allow | Allow | Read-only paginated log stream |
| `GET /api/v1/metrics/ablation` | Allow | Allow | Allow | Ablation metrics & `model_runs` |
| `POST /api/v1/fde/tune` | **403** | **403** | Allow | Tunes weights/thresholds, logs `TUNE_MODEL` |
| `GET /api/v1/ingest/sample-csv` | Allow | Allow | Allow | Built-in unseen canonical sample CSV |
| `POST /api/v1/ingest/csv` | Allow | Allow | Allow | In-memory unseen CSV scoring (`20/min`) |

---

## 4. Standardized Error Envelope

All `4xx` and `5xx` error responses (including auth, RBAC, validation, rate limit, and conflict errors) conform to:

```json
{
  "error": {
    "code": "INSUFFICIENT_ROLE",
    "message": "Role 'analyst' is not authorized to reveal unmasked PII.",
    "details": {
      "required_roles": ["investigator", "risk_lead"],
      "current_role": "analyst"
    }
  }
}
```

### Standard Error Codes
- `401` `AUTH_REQUIRED` / `INVALID_CREDENTIALS` / `TOKEN_EXPIRED` / `INVALID_TOKEN`
- `403` `INSUFFICIENT_ROLE`
- `404` `CASE_NOT_FOUND` / `RESOURCE_NOT_FOUND` / `HTTP_404` (unmatched route)
- `405` `HTTP_405` (method not allowed)
- `409` `IDEMPOTENCY_CONFLICT`
- `422` `VALIDATION_ERROR`
- `429` `RATE_LIMIT_EXCEEDED`
- `500` `INTERNAL_SERVER_ERROR`
- `503` `DATABASE_UNAVAILABLE`

---

## 5. REST API Route & Schema Contract

### 5.1 Health & Auth
- `GET /health` -> `200 OK`  
  `{"status": "ok", "database": "connected", "service": "context-sentinel-api"}`
- `POST /api/v1/auth/login`  
  Request: `{"username": "analyst", "password": "..."}`  
  Response (`200 OK`):
  ```json
  {
    "access_token": "<jwt>",
    "token_type": "bearer",
    "expires_in": 28800,
    "user": {
      "id": 1,
      "username": "analyst",
      "full_name": "Aarav Mehta (Tier-1 Analyst)",
      "role": "analyst"
    }
  }
  ```
- `GET /api/v1/auth/me` -> `200 OK` `UserProfile`

### 5.2 Cases & Investigation Workbench
- `GET /api/v1/cases?status=&risk_tier=&search=&limit=50&offset=0` -> `200 OK`  
  Ordered by `risk_score DESC, case_id ASC`. Returns `{"items": [CaseSummary...], "total": int, "pii_masked": true}`.
  - `risk_tier` calibration: `High` (`>= 75`), `Medium` (`45–74.99`), `Low` (`< 45`).
  - `status` values: `open`, `confirmed`, `escalated`, `dismissed`, `need_info`.
- `GET /api/v1/cases/{case_id}` -> `200 OK`  
  Returns `CaseDetailResponse`:
  - `case`: `CaseSummary` (with masked PII)
  - `feature_vector`: dictionary of point-in-time behavioral and graph features
  - `timeline`: chronological events inside/around the 48h window with `relative_label` (`T-42.5h`, etc.)
  - `subgraph`: `{"nodes": [...], "edges": [...], "filtered_super_nodes": [...]}`
  - `audit_history`: list of `AuditLogItem` for this case ordered newest first
  - `copilot_summary`: read-only `CopilotSummary`
- `POST /api/v1/cases/{case_id}/reveal-pii` (`investigator`, `risk_lead`)  
  Request: `{"reason": "string (optional, defaults to 'Investigator PII verification')"}`  
  Response (`200 OK`): `{"case_id", "customer_id", "full_name", "email", "phone", "account_number_full", "revealed_by", "audit_log_id", "revealed_at"}`
- `POST /api/v1/cases/{case_id}/decision`  
  Headers: `Idempotency-Key: <unique-key>` (optional—stored as `null` when omitted; UI always generates a UUIDv4 key)  
  Request: `{"action": "Confirm | Escalate | Dismiss | Need info", "reason": "non-empty string (min 3 chars)"}`  
  Action -> Case Status Mapping:
  - `Confirm` -> `confirmed` (`DECISION_CONFIRM`)
  - `Escalate` -> `escalated` (`DECISION_ESCALATE`)
  - `Dismiss` -> `dismissed` (`DECISION_DISMISS`)
  - `Need info` -> `need_info` (`DECISION_NEED_INFO`)  
  Response (`200 OK`): `{"case_id", "status", "action", "reason", "actor_username", "actor_role", "audit_log_id", "idempotency_key", "idempotent_replay", "decided_at"}`
- `GET /api/v1/cases/{case_id}/copilot` -> `200 OK`  
  Returns `CopilotSummary` (read-only grounded summary, evidence citations, trace metadata, `scores_immutable_verified: true`).

### 5.3 Audit, Ablation Metrics & FDE Tuning
- `GET /api/v1/audit-logs?case_id=&action=&actor_username=&limit=100&offset=0` -> `200 OK`  
  Returns `{"items": [AuditLogItem...], "total": int}`.
- `GET /api/v1/metrics/ablation` -> `200 OK`  
  Returns `AblationMetricsResponse` containing Static Rules vs. Behavior-Only vs. Behavior + Graph (`Precision@K` for `K=4`, Recall, FPR), plus `latest_model_run` and `model_runs`.
- `POST /api/v1/fde/tune` (`risk_lead` only)  
  Request: `{"notes": "string | null", "apply_reweight": true}`  
  Incorporates `confirmed`/`dismissed` dispositions, evaluates before/after metrics plus unreviewed holdout metrics (`holdout_metrics` + `evaluation_note` excluding confirmed/dismissed cases), writes a new `model_runs` version, logs `TUNE_MODEL` in `audit_logs`, and returns `FDETuneResponse`.

### 5.4 Unseen CSV Ingestion (`POST /api/v1/ingest/csv`)
- `GET /api/v1/ingest/sample-csv` -> `200 OK` (`text/csv`, authenticated) returns `data/sample_unseen_ledger.csv`.
- `POST /api/v1/ingest/csv` (`multipart/form-data` with `file`, max 8 MB / 5,000 rows, rate-limited `20/minute`) -> `200 OK` `CsvIngestResponse`:
  - Supports **canonical Context Sentinel CSV** and **IBM AML HI-Small CSV** (`Timestamp, Account, Account.1, Amount Paid, ..., Is Laundering`).
  - Ground-truth outcome labels (`Is Laundering`, `is_fraud`) are stripped prior to feature extraction, graph construction, and scoring, and retained only for optional post-hoc `eval_summary`.
  - Runs strictly in-memory via the production engines (`behavior_features`, `graph_features`, `score_explain`, `copilot_summary`) with zero mutation to seeded PostgreSQL tables.

---

## 6. PII Masking Specification

- `full_name`: Keep first character of each space-separated token followed by `***` (e.g., `"Ananya Rao"` -> `"A*** R***"`).
- `email`: Keep first character before `@` + `***@` + domain (e.g., `"ananya.rao@example.in"` -> `"a***@example.in"`).
- `phone`: Mask all digits except the last 4 (e.g., `"+91-9876543210"` -> `"+91-XXXXXX3210"`).
- `account_number`: Mask prefix segments leaving last 4 digits visible (`"XXXX-XXXX-1002"`).

---

## 7. Demo Credentials (Synthetic Seed Users)

| Username | Role | Password |
|---|---|---|
| `analyst` | `analyst` | `SentinelAnalyst!2026` |
| `investigator` | `investigator` | `SentinelInvestigator!2026` |
| `risk_lead` | `risk_lead` | `SentinelLead!2026` |
