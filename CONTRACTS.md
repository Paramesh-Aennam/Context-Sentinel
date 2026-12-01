# Context Sentinel — Contracts & Non-Negotiable Invariants

## 1. Core Entities
- `Customer`: `customer_id`, `segment` (`retail` | `commercial` | `mass_affluent`), `home_region`, `masked_name`, `created_at`
- `Account`: `account_id`, `customer_id`, `account_type`, `currency`, `status`
- `Device`: `device_id`, `os_family`, `first_seen_at`, `is_flagged`
- `IPAddress`: `ip_id`, `region`, `asn_type` (`residential` | `mobile` | `vpn_datacenter` | `shared_nat`), `is_flagged`
- `Counterparty`: `counterparty_id`, `counterparty_type` (`merchant` | `beneficiary_account`), `region`, `is_flagged`
- `Event`: `event_id`, `timestamp`, `customer_id`, `account_id`, `event_type` (`login` | `domestic_purchase` | `intl_transfer` | `p2p_transfer`), `amount`, `region`, `device_id`, `ip_id`, `counterparty_id`, `scenario_tag`
- `FlaggedEntity`: `entity_type` (`account` | `device` | `ip` | `counterparty`), `entity_id`, `risk_source`, `flagged_at`
- `Case`: `case_id`, `customer_id`, `primary_account_id`, `window_start`, `window_end`, `risk_score` (`0–100` float/int), `risk_tier` (`Low` | `Medium` | `High`), `status` (`Open` | `Confirmed` | `Escalated` | `Dismissed` | `Need info`), `top_reasons` (list of `{code, label, contribution}`), `summary` (optional string)
- `AuditLogEntry`: `audit_id`, `case_id`, `timestamp`, `actor_id`, `action` (`Confirm` | `Escalate` | `Dismiss` | `Need info` | `TUNE_MODEL`), `reason`, `risk_score_at_decision`, `model_version`, `metadata`

## 2. Value Bounds & Allowed States
- **Risk Score:** Strictly bounded in `[0, 100]`.
  - `High`: `>= 75` | `Medium`: `45–74` | `Low`: `< 45` (configurable threshold).
- **Analyst Disposition Actions:** `Confirm`, `Escalate`, `Dismiss`, `Need info` (non-empty `reason` required).

## 3. Non-Negotiable Invariants
- **No Auto-Enforcement:** System never mutates external payment/account freeze states.
- **Deterministic Scoring Authority:** LLM outputs cannot modify `risk_score`, `risk_tier`, or `top_reasons`.
- **Append-Only Audit Trail:** Historical `AuditLogEntry` rows are append-only (no update/delete endpoints or mutation of past entries).
- **Default PII Masking:** API responses mask sensitive customer identifiers unless explicitly authorized/revealed with audit logging.
