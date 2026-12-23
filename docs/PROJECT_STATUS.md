# Context Sentinel — Current Project Status

**Assessed:** 2026-12-23  
**Scope:** Current repository source and configuration, checked-in documentation, and local validation.  
**Status:** Working implementation; verified local demo & automated suite (not a claim of internet-facing production hardening).

This document records what is present in the repository now. The frozen contract remains in [CONTRACTS.md](./CONTRACTS.md); verified differences from it are listed below rather than silently changing that contract.

## Implemented

### Backend, data, and scoring

- FastAPI application with JWT login, active-user lookup, role checks, structured request logging, CORS, security headers, and rate limiting in [api/main.py](../api/main.py), [api/auth.py](../api/auth.py), and [api/limiter.py](../api/limiter.py).
- SQLAlchemy models and an Alembic migration for users, customers, accounts, devices, IPs, counterparties, flagged entities, events, cases, audit logs, and model runs. The migration installs append-only audit triggers for PostgreSQL and SQLite in [api/models.py](../api/models.py) and [alembic/versions/0001_initial_schema.py](../alembic/versions/0001_initial_schema.py).
- Deterministic synthetic data generation, database seeding, and a feature-to-score pipeline in [data/generate_data.py](../data/generate_data.py), [scripts/seed_db.py](../scripts/seed_db.py), and [scripts/run_pipeline.py](../scripts/run_pipeline.py).
- Chronological behavioral features, entity-graph features, scoring/SHAP reasons, ablation evaluation, and deterministic evidence-grounded copilot summaries in [engine/](../engine/).
- Case decisions, PII reveal, audit-log queries, ablation metrics, risk-lead FDE tuning (with holdout split evaluation), and in-memory unseen CSV ingestion (`GET /api/v1/ingest/sample-csv`, `POST /api/v1/ingest/csv`). See the [active API routes](#active-api-routes).

### Frontend and automation

- React/TypeScript/Vite investigation workbench (including `observed_at` observation-time replay slider and CSV Intake modal) and typed API client in [ui/src/](../ui/src/).
- Reproducible 500-customer stress benchmark in [scripts/benchmark_scale.py](../scripts/benchmark_scale.py) (`outputs/scale_benchmark.json`) alongside system architecture diagrams and walkthrough in [docs/ARCHITECTURE_WALKTHROUGH.md](./ARCHITECTURE_WALKTHROUGH.md).
- GitHub Actions CI for backend tests and frontend lint/build, CodeQL analysis, and weekly Dependabot updates for pip, npm, and GitHub Actions in [.github/](../.github/).

### Verification run for this status

- `.venv/bin/python -m pytest -v`: **18 passed** (isolated SQLite databases via [tests/conftest.py](../tests/conftest.py)).
- `npm run lint` and `npm run build` in `ui/`: **passed** with zero chunk-size warnings (`manualChunks` splits React, icons, chart dependencies, and Recharts cleanly below 500 kB).
- Local PostgreSQL 16 (`docker-compose.yml`, port `5434` in local `.env`) and live FastAPI + Vite dev servers were exercised locally.

## In Progress / Partial

- **PostgreSQL runtime verification:** PostgreSQL 16 is configured in [docker-compose.yml](../docker-compose.yml), but its startup, migration, locking, and audit-trigger behavior were not exercised in this environment. The automated test fixtures use SQLite, where PostgreSQL row-lock behavior is not equivalent.
- **External LLM integration:** An optional OpenAI-compatible adapter exists in [engine/copilot_summary.py](../engine/copilot_summary.py). The deterministic local narrative is the default; external-provider behavior was not verified against a live provider.
- **Deployment/CD:** The repository has validation and security workflows, but no deployment or release workflow is present in `.github/workflows/`.
- **Dependency Review:** The workflow was removed after GitHub reported that Dependency Review is unsupported while this repository's Dependency Graph is disabled. Enable Dependency Graph under repository Settings → Security → Code security and analysis, then restore the review workflow if this PR gate is desired.
- **Browser end-to-end verification:** The UI compiles and lints, but a full browser walkthrough was not rerun for this assessment.

### Reconciled Contract Items (Resolved 2026-12-23)

All five previously observed differences have been reconciled and verified by automated tests:

1. **Audit idempotency uniqueness:** [CONTRACTS.md](./CONTRACTS.md) now documents the global partial unique index `uq_audit_logs_idempotency_key` (`WHERE idempotency_key IS NOT NULL`).
2. **Omitted idempotency header:** [CONTRACTS.md](./CONTRACTS.md) now reflects that omitted `Idempotency-Key` headers store `null` while the UI always supplies UUIDv4 keys.
3. **Audit-log filter:** [CONTRACTS.md](./CONTRACTS.md) documents the `actor_username` query filter on `GET /api/v1/audit-logs`.
4. **Unknown-route error shape:** [api/main.py](../api/main.py) registers a `StarletteHTTPException` handler so unmatched `/not-a-route` 404s and 405s return the standard `{"error": {"code", "message", "details"}}` envelope.
5. **Customer identifiers in default responses:** [CONTRACTS.md](./CONTRACTS.md) specifies that synthetic `CUST_xxxx` system IDs remain visible for graph correlation while personal PII (`full_name`, `email`, `phone`, `account_number_full`) is masked by default.

## Planned / Follow-up

- Enable GitHub Dependency Graph and restore the Dependency Review workflow if that check should gate PRs.
- Apart from that repository-setting follow-up, no unchecked build-plan items were found: every task and review gate in [BUILD_PLAN.md](../BUILD_PLAN.md) is checked off. The build plan and [CONTEXT.md](../CONTEXT.md) describe the core app as completed; verification limits and contract discrepancies above are from this assessment.

## Active API Routes

| Method | Route | Behavior / access |
|---|---|---|
| `GET` | `/health` | Database connectivity check; public |
| `POST` | `/api/v1/auth/login` | Username/password login; public and rate-limited |
| `GET` | `/api/v1/auth/me` | Current authenticated user |
| `GET` | `/api/v1/cases` | Ranked queue; filters: `status`, `risk_tier`, `search`, `limit`, `offset` |
| `GET` | `/api/v1/cases/{case_id}` | Case detail, timeline, subgraph, audit history, and summary |
| `GET` | `/api/v1/cases/{case_id}/copilot` | Read-only grounded narrative |
| `POST` | `/api/v1/cases/{case_id}/reveal-pii` | Investigator/risk-lead only; writes an audit entry |
| `POST` | `/api/v1/cases/{case_id}/decision` | Authenticated disposition; accepts an optional `Idempotency-Key` header |
| `GET` | `/api/v1/audit-logs` | Paginated audit history; filters: `case_id`, `action`, `actor_username`, `limit`, `offset` |
| `GET` | `/api/v1/metrics/ablation` | Ablation metrics and model-run history |
| `POST` | `/api/v1/fde/tune` | Risk-lead only; records versioned tuning run, holdout split metrics, and audit event |
| `GET` | `/api/v1/ingest/sample-csv` | Authenticated; returns built-in unseen sample ledger CSV |
| `POST` | `/api/v1/ingest/csv` | Authenticated (`20/min`); scores canonical or IBM AML HI-Small CSV in-memory |

Routes are registered in [api/main.py](../api/main.py) and implemented in [api/routes/cases.py](../api/routes/cases.py), [api/routes/audit.py](../api/routes/audit.py), [api/routes/fde.py](../api/routes/fde.py), and [api/routes/ingest.py](../api/routes/ingest.py).

## Current Repository Structure

This is the checked-in source tree; local environments, databases, and build output are excluded.

```text
.
├── .github/
│   ├── dependabot.yml
│   └── workflows/                 # ci.yml, codeql.yml, dependency-review.yml
├── alembic/                       # env, template, initial schema migration
├── api/                           # FastAPI app, auth, models, schemas, routes
├── data/                          # synthetic dataset generator
├── docs/                          # CONTRACTS.md, PROJECT_STATUS.md
├── engine/                        # behavior, graph, scoring, ablation, copilot
├── outputs/                       # committed ablation metrics
├── scripts/                       # database seed and scoring pipeline
├── tests/                          # API, auth, engine, concurrency tests
├── ui/                             # React/Vite app, components, API client
├── BUILD_PLAN.md
├── CONTEXT.md
├── GEMINI.md
├── README.md
├── alembic.ini
├── docker-compose.yml
└── requirements.txt
```

## Setup and Run (Windows PowerShell)

Run these commands from the repository root with Python 3.11+ (the CI workflow uses 3.12), Docker Compose, and Node.js/npm installed. The default database connection in [.env.example](../.env.example) uses PostgreSQL on `localhost:5432`.

### 1. Configure and start PostgreSQL

```powershell
Copy-Item .env.example .env
docker compose up -d --wait
```

Set a private `JWT_SECRET_KEY` in `.env` before exposing the app or using a non-development environment.

### 2. Install Python dependencies, migrate, seed, and score

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe data\generate_data.py
.\.venv\Scripts\python.exe scripts\seed_db.py
.\.venv\Scripts\python.exe scripts\run_pipeline.py
```

### 3. Start the API and UI

In one PowerShell terminal:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

In a second terminal:

```powershell
Set-Location ui
npm ci
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. Check the API with:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

### 4. Run validations

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Set-Location ui
npm run lint
npm run build
```
