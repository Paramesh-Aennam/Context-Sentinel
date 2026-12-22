# Context Sentinel — Sequential Build Plan

## Phase 1: System Design, Contracts, Infrastructure & Deterministic Seed Data
- [x] Create root directory structure (`data/`, `engine/`, `api/`, `ui/`, `tests/`, `docs/`, `outputs/`, `scripts/`).
- [x] Create `.gitignore`, `.env.example`, `.env`, `CONTEXT.md`, and `docs/CONTRACTS.md` (freezing all entities, REST routes, error envelope, RBAC matrix, and invariants).
- [x] Create `docker-compose.yml` (PostgreSQL 16 `postgres:16-alpine` with healthcheck) and `requirements.txt`.
- [x] Implement SQLAlchemy 2.0 ORM models (`api/models.py`) and Alembic initial migration covering `users`, `customers`, `accounts`, `devices`, `ips`, `counterparties`, `flagged_entities`, `events`, `cases`, `audit_logs`, and `model_runs` with indexes and a DB-level immutability trigger on `audit_logs`.
- [x] Implement `data/generate_data.py` (`seed=42`) generating 25 customers, 14 days of baseline domestic activity (897+ events), and 3 planted scenarios (`CUST_0002` `planted_ato_intl_burst`, `CUST_0005–0007` `planted_shared_device_ring`, `CUST_0009` `benign_travel_lookalike`), plus `scripts/seed_db.py` to load all entities and 3 demo RBAC users (`analyst`, `investigator`, `risk_lead`) into PostgreSQL.
- [x] **Review Gate 1:** `docker compose up -d` passes healthcheck; `alembic upgrade head` succeeds; `python data/generate_data.py && python scripts/seed_db.py` runs idempotently; SQL verification confirms 25 customers, all 3 planted scenarios, 3 seeded users, and that `UPDATE`/`DELETE` on `audit_logs` raises a DB error.

## Phase 2: Point-in-Time Behavioral Engine, Graph Engine, ML/SHAP & Ablation
- [x] Implement `engine/behavior_features.py`: chronological point-in-time pass (zero lookahead bias), Median + MAD robust stats, segment cold-start fallback (`prior_tx_count < 3`), novelty/VPN flags, rolling 24h velocity/outbound volume, `new_device_before_transfer`, and 48h case-level aggregation.
- [x] Implement `engine/graph_features.py` using `NetworkX`: build customer-account-device-IP-counterparty graph, filter benign super-nodes (`degree > 15`), compute node degree, connected component size, shared device/IP account counts, shortest-path hops to flagged entities, and serialize per-case subgraph JSON (`nodes`, `edges`).
- [x] Implement `engine/score_explain.py`: static-rule baseline flagger, cold-start `IsolationForest` anomaly score, supervised `LightGBM` fusion model calibrated to `[0, 100]` (`High >= 75`, `Medium 45–74`, `Low < 45`), and `SHAP` top reason codes (`{code, label, contribution}`).
- [x] Implement `engine/evaluate_ablation.py` comparing **Static Rules**, **Behavior-Only**, and **Behavior + Graph** on `Precision@K` (`K=4`), Recall, and False-Positive Rate, writing reproducible results to `outputs/ablation_metrics.json`.
- [x] Implement `scripts/run_pipeline.py` to execute the full feature → graph → score → SHAP pipeline and persist scored `cases` and `model_runs` to PostgreSQL.
- [x] **Review Gate 2:** `python scripts/run_pipeline.py` completes cleanly; `CASE_0002` and `CASE_0005–0007` strictly outrank `CASE_0009` (`benign_travel_lookalike`); every case has `0 <= risk_score <= 100` and non-empty SHAP `top_reasons`; `outputs/ablation_metrics.json` confirms Behavior + Graph beats Static Rules on `Precision@K`.

## Phase 3: FastAPI Backend, Auth/RBAC, PII Masking & Append-Only Audit Loop
- [x] Implement `api/auth.py` (JWT login `POST /api/v1/auth/login`, password hashing, RBAC dependencies for `analyst`, `investigator`, `risk_lead`) and standardized error handlers returning `{"error": {"code", "message", "details"}}`.
- [x] Implement `api/routes/cases.py`: `GET /api/v1/cases` (ranked queue, filterable by `status`/`risk_tier`, default PII masked), `GET /api/v1/cases/{case_id}` (full case detail, SHAP reasons, chronological timeline, relationship subgraph JSON, audit history), and `POST /api/v1/cases/{case_id}/reveal-pii` (`investigator`/`risk_lead` only, appends `PII_REVEAL` audit entry).
- [x] Implement `POST /api/v1/cases/{case_id}/decision` with atomic transaction, row locking (`FOR UPDATE`), `Idempotency-Key` deduplication, required non-empty `reason`, allowed actions (`Confirm`, `Escalate`, `Dismiss`, `Need info`), and append-only `audit_logs` insertion.
- [x] Implement `GET /api/v1/audit-logs`, `GET /api/v1/metrics/ablation`, and `GET /health` (DB connectivity check).
- [x] **Review Gate 3:** `curl`/HTTPX checks confirm unauthenticated requests return `401`; `analyst` calling `/reveal-pii` returns `403`; `GET /api/v1/cases` responds `< 250ms` with masked PII; submitting a disposition persists to `audit_logs` and repeats with the same `Idempotency-Key` safely without duplicate rows.

## Phase 4: 4-Pane Investigator Workbench UI (React + TypeScript + Vite)
- [x] Scaffold `ui/` with React 18, TypeScript, Vite, Tailwind CSS, and typed API client (`ui/src/api/client.ts`) handling JWT auth, role display, and error envelopes.
- [x] Build Login screen with quick-fill demo role selector (`analyst`, `investigator`, `risk_lead`) and persistent Advisory-Only compliance banner.
- [x] Build Pane 1 (**Prioritized Alert Queue**) with live risk score badges, risk tier filters, pattern tags, and disposition status badges—zero hardcoded scores.
- [x] Build Pane 2 (**Case Header, Grounded Summary & SHAP Contribution Bars**) displaying risk score, masked PII (with authorized Reveal button for `investigator`/`risk_lead`), and horizontal SHAP reason bars.
- [x] Build Pane 3 (**Chronological Event Timeline** `T-...` + **Interactive Relationship Graph**) rendering Customer ↔ Device/IP ↔ Counterparty ↔ Flagged Entity nodes and edges from live backend subgraph JSON.
- [x] Build Pane 4 (**Analyst Disposition Controls & Append-Only Audit Trail**) supporting `Confirm`, `Escalate`, `Dismiss`, `Need info` with required rationale, idempotency key generation, and live audit log refresh.
- [x] **Review Gate 4:** `cd ui && npx tsc --noEmit && npm run build` passes with zero errors; live end-to-end walkthrough (login → select `CASE_0002` → inspect SHAP/timeline/graph → submit `Escalate` → reload page → verify status and audit log persist) passes with zero console/API errors.

## Phase 5: Read-Only Grounded Copilot & FDE Feedback Tuning Loop
- [x] Implement `engine/copilot_summary.py`: read-only evidence packet builder, deterministic grounded template generator (default when `LLM_PROVIDER=none`), optional LLM adapter, and strict post-validator ensuring narrative never mutates `risk_score`, `risk_tier`, or `top_reasons` and logs trace metadata.
- [x] Implement `POST /api/v1/fde/tune` (`risk_lead` only): incorporates `Confirm`/`Dismiss` analyst dispositions to re-evaluate thresholds/weights, persists a new versioned `model_runs` record, appends a `TUNE_MODEL` audit log entry, and returns before/after `Precision@K` and tier counts.
- [x] Wire Copilot Summary card (with evidence citations & trace badge) and a **Model & Ablation Governance Panel** (showing live `Precision@K`, Recall, FPR, and the FDE Tune trigger for `risk_lead`) into the UI.
- [x] **Review Gate 5:** Copilot narrative matches case evidence identically across offline runs and leaves `risk_score` unchanged; `POST /api/v1/fde/tune` returns `403` for `analyst`, succeeds for `risk_lead`, increments `model_version`, and logs `TUNE_MODEL` in `audit_logs`; `npm run build` passes.

## Phase 6: Security Hardening, Automated Test Suite & Final Documentation
- [x] Add SlowAPI rate limiting on auth and mutation endpoints, structured JSON request/error logging with correlation IDs, and CORS configuration from `.env`.
- [x] Build comprehensive `pytest` suite (`tests/`): unit tests for point-in-time hygiene & super-node filtering, ML/ablation ranking tests, RBAC `401`/`403` tests, `audit_logs` immutability test, and concurrent disposition race-condition test (verifying atomic locking & idempotency).
- [x] Write final `README.md` with exact copy-paste setup/startup commands, architecture diagram, demo credentials for all 3 roles, and measured `Precision@K` / Recall / FPR results; finalize `CONTEXT.md` and `docs/CONTRACTS.md`.
- [x] **Review Gate 6 (Final):** `pytest -v` passes 100% (0 skipped/failed); `cd ui && npm run build` succeeds; clean-start verification (`docker compose up -d`, migrate, seed, run pipeline, start API & UI, hit `/health`) succeeds on first attempt.

