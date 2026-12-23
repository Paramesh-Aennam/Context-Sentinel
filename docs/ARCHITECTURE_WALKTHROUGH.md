# Context Sentinel System Architecture — Presentation Walkthrough Guide

- **Slide-Ready System Architecture Diagram:** [system-architecture.jpg](system-architecture.jpg)
- **Vector Architecture Diagram:** [system-architecture.svg](system-architecture.svg)
- **System Contracts & RBAC:** [CONTRACTS.md](CONTRACTS.md)

---

## 1. Opening Framing (1 Sentence Before Pointing to Boxes)

> *"Context Sentinel is an advisory-only behavioral fraud investigation workbench that replaces brittle static rules with point-in-time Median+MAD personal baselines, super-node-filtered entity graph correlation, calibrated LightGBM + SHAP attributions, and an immutable analyst audit loop—evolved directly from our earlier SCRN cash-out rules prototype."*

---

## 2. Step-by-Step Walkthrough (~2 Minutes, Left to Right)

### Step 1 — Column 1: Data, Synthetic Scenarios & PostgreSQL Storage (Left)
- **Synthetic Data Generator (`data/generate_data.py`, `seed=42`) & Unseen CSV Intake:**
  > *"On the left, we model 25 synthetic customers and 982 chronological events over 14 days (12-day historical baseline + 48-hour evaluation window) alongside 3 planted test scenarios: an international ATO burst (`CASE_0002`), a structured sub-₹50k shared-device mule ring (`CASE_0005–0007`), and a legitimate London traveler with an active travel notice (`CASE_0009`) plus a personal phone upgrade (`CASE_0014`) and cold-start account (`CUST_0021`, `< 3` prior tx). We also support unseen CSV ledger uploads via `POST /api/v1/ingest/csv`."*
- **PostgreSQL 16 + Alembic (`api/models.py`):**
  > *"All entities, events (with both `event_time` and `observed_at` timestamps), cases, model runs, and audit logs live in PostgreSQL 16. Crucially, `audit_logs` is guarded by a database-level `BEFORE UPDATE OR DELETE` trigger (`trg_audit_logs_immutable`)—so even direct SQL tampering raises an error."*

---

### Step 2 — Column 2: Detection, Explainability & Read-Only Copilot (Center-Left)
1. **Point-in-Time Behavioral Engine (`engine/behavior_features.py`):**
   > *"Processes every event in strict chronological order with zero lookahead bias, calculating robust Median + scaled MAD baselines per customer (with segment cold-start fallback when `prior_tx_count < 3`), rolling 24h velocity/volume, travel-notice alignment, and `new_device_before_transfer`."*
2. **NetworkX Entity Graph Engine (`engine/graph_features.py`):**
   > *"Links Customer ↔ Account ↔ Device/IP ↔ Counterparty ↔ Flagged Entities, and explicitly filters benign high-degree super-nodes (`degree > 15` such as utility hubs, payroll hubs, and corporate NAT IPs) so innocent customers never get falsely merged into mule rings."*
3. **ML Fusion & SHAP (`engine/score_explain.py`, `engine/evaluate_ablation.py`):**
   > *"Combines unsupervised `IsolationForest` with supervised `LightGBM` (trained on an independent `seed=101` prior cohort—zero ground-truth label leakage) and `SHAP TreeExplainer` to produce calibrated `0–100` risk scores and top reason codes. On our controlled `K=4` benchmark, Behavior + Graph improves `Precision@4` from `0.25` (Static Rules) and `0.75` (Behavior-Only) to `1.00` with `0%` FPR—and we also validate on a noisier 500-customer scale benchmark."*
4. **Read-Only Grounded Copilot (`engine/copilot_summary.py`):**
   > *"Generates an advisory brief citing exact event, SHAP, and graph IDs using a deterministic local template by default (`LLM_PROVIDER=none`) or an optional PII-masked OpenAI-compatible adapter. It is strictly post-validated so narrative generation can never alter scores, tiers, or reason codes."*

---

### Step 3 — Column 3: FastAPI Security, Governance & FDE Loop (Center-Right)
> *"Our FastAPI layer enforces PyJWT + bcrypt RBAC across three operator roles (`analyst`, `investigator`, `risk_lead`), SlowAPI rate limits, and standardized error envelopes:"*
- **Default PII Masking:** Names, emails, phones, and full account numbers remain masked until an `investigator` or `risk_lead` calls `POST /reveal-pii` (`403` for `analyst`), which appends a `PII_REVEAL` audit row.
- **Atomic Dispositions:** `POST /decision` uses a PostgreSQL `FOR UPDATE` row lock and `Idempotency-Key` deduplication inside one transaction.
- **FDE Feedback Tuning (`POST /api/v1/fde/tune`):** Restricted to `risk_lead`; incorporates `Confirm`/`Dismiss` dispositions to re-calibrate model weights, creates a versioned `model_runs` row, logs `TUNE_MODEL`, and reports separate unreviewed holdout metrics alongside overall metrics.

---

### Step 4 — Column 4: 4-Pane Investigator Workbench UI (Right)
> *"The React 18 + TypeScript + Vite workbench puts everything in one synchronized screen:"*
1. **Pane 1 — Prioritized Queue:** Ranked risk badges (`CASE_0002`, `CASE_0005–0007` at top; `CASE_0009` shows `Rule FP Avoided`).
2. **Pane 2 — Case Overview & SHAP:** 5-score comparison strip, masked PII card, grounded Copilot citations, and Recharts SHAP attribution bars.
3. **Pane 3 — Timeline & Entity Graph:** Interactive SVG node/edge network (with pruned hubs pill) + point-in-time `T-...` timeline featuring an **`observed_at` Replay Slider** to inspect delayed telemetry visibility.
4. **Pane 4 — Disposition & Audit Trail:** `Confirm`, `Escalate`, `Need info`, `Dismiss` controls + live append-only audit log, plus a header **CSV Intake** uploader and **Ablation & Governance** modal.

---

## 3. Ultra-Short 30-Second Version (If Time-Constrained)

> *"Context Sentinel evolved our earlier SCRN cash-out prototype into a full RBAC-protected fraud investigation workbench. Left to right: PostgreSQL 16 stores 14-day events with `observed_at` provenance and trigger-locked immutable audit logs. Our behavioral and `NetworkX` engines compute zero-lookahead Median+MAD baselines and prune `degree > 15` hubs before `IsolationForest + LightGBM + SHAP` score each case `0–100`. FastAPI enforces PII masking, `FOR UPDATE` idempotent dispositions, and `risk_lead` FDE tuning—surfaced in a 4-pane React UI where humans own every decision and zero auto-freezes occur."*

---

## 4. Quick Judge Q&A Reference

- **How does this relate to your earlier SCRN prototype?**
  SCRN proved deterministic cash-out tracing and exposed two real gaps: low-history accounts failed without cold-start fallback, and the prototype lacked RBAC, PII masking, live SHAP explainability, and feedback tuning. Context Sentinel directly completes the Mark33 5-Week Plan while bringing back SCRN's unseen CSV intake and `observed_at` time replay inside the new architecture.
- **Aren't `P@4 = 1.00, FPR = 0.00` on 25 cases too clean?**
  Yes—those 25 cases are a controlled scenario sanity suite proving ATO bursts and structured rings beat travel/phone-upgrade lookalikes (`CASE_0009`, `CASE_0014`). That is why we also run a larger noisy stress benchmark (`scripts/benchmark_scale.py`, 500+ customers / 20,000+ events) and report unreviewed holdout metrics separately during FDE tuning.
- **Why keep `LLM_PROVIDER=none` by default?**
  Urgent fraud triage must stay deterministic, fast, auditable, and zero-PII. Our template copilot grounds every sentence in stored IDs (`EVT_...`, SHAP codes, graph nodes), and the optional LLM adapter can never touch scores or run without post-validation.
- **What prevents an analyst or attacker from erasing audit history or double-submitting a decision?**
  `audit_logs` has PostgreSQL `BEFORE UPDATE OR DELETE` triggers (`prevent_audit_log_mutation`) plus SQLAlchemy ORM guards, and `POST /decision` acquires a `FOR UPDATE` row lock with a unique partial index on `idempotency_key`.
