# Context Sentinel — Current Project Status

**Assessed:** 2026-12-22  
**Scope:** Current repository source and configuration, checked-in documentation, and local validation.  
**Status:** Working implementation; not a claim of production readiness.

This document records what is present in the repository now. The frozen contract remains in [CONTRACTS.md](./CONTRACTS.md); verified differences from it are listed below rather than silently changing that contract.

## Implemented

### Backend, data, and scoring

- FastAPI application with JWT login, active-user lookup, role checks, structured request logging, CORS, security headers, and rate limiting in [api/main.py](../api/main.py), [api/auth.py](../api/auth.py), and [api/limiter.py](../api/limiter.py).
- SQLAlchemy models and an Alembic migration for users, customers, accounts, devices, IPs, counterparties, flagged entities, events, cases, audit logs, and model runs. The migration installs append-only audit triggers for PostgreSQL and SQLite in [api/models.py](../api/models.py) and [alembic/versions/0001_initial_schema.py](../alembic/versions/0001_initial_schema.py).
- Deterministic synthetic data generation, database seeding, and a feature-to-score pipeline in [data/generate_data.py](../data/generate_data.py), [scripts/seed_db.py](../scripts/seed_db.py), and [scripts/run_pipeline.py](../scripts/run_pipeline.py).
- Chronological behavioral features, entity-graph features, scoring/SHAP reasons, ablation evaluation, and deterministic evidence-grounded copilot summaries in [engine/](../engine/).
- Case decisions, PII reveal, audit-log queries, ablation metrics, and risk-lead FDE tuning routes. See the [active API routes](#active-api-routes).

### Frontend and automation

- React/TypeScript/Vite investigation workbench and typed API client in [ui/src/](../ui/src/).
- GitHub Actions CI for backend tests and frontend lint/build, CodeQL analysis, and weekly Dependabot updates for pip, npm, and GitHub Actions in [.github/](../.github/).

### Verification run for this status

- `python -m pytest -q`: **12 passed**. Pytest uses isolated SQLite databases through [tests/conftest.py](../tests/conftest.py).
- `npm run lint` and `npm run build` in `ui/`: **passed**. Vite reports a non-blocking warning that the main minified JavaScript chunk is larger than 500 kB.
- The PostgreSQL clean-start path was **not verified in this assessment** because Docker is unavailable in the current environment. The documented PostgreSQL path is still the intended application setup.

## In Progress / Partial

- **PostgreSQL runtime verification:** PostgreSQL 16 is configured in [docker-compose.yml](../docker-compose.yml), but its startup, migration, locking, and audit-trigger behavior were not exercised in this environment. The automated test fixtures use SQLite, where PostgreSQL row-lock behavior is not equivalent.
- **External LLM integration:** An optional OpenAI-compatible adapter exists in [engine/copilot_summary.py](../engine/copilot_summary.py). The deterministic local narrative is the default; external-provider behavior was not verified against a live provider.
- **Deployment/CD:** The repository has validation and security workflows, but no deployment or release workflow is present in `.github/workflows/`.
- **Dependency Review:** The workflow was removed after GitHub reported that Dependency Review is unsupported while this repository's Dependency Graph is disabled. Enable Dependency Graph under repository Settings → Security → Code security and analysis, then restore the review workflow if this PR gate is desired.
- **Browser end-to-end verification:** The UI compiles and lints, but a full browser walkthrough was not rerun for this assessment.

### Differences to reconcile with the frozen contract

The following are observations from the current code, not edits to [CONTRACTS.md](./CONTRACTS.md):

1. **Audit idempotency uniqueness:** The contract describes a unique `(case_id, idempotency_key)` pair. The model and migration instead define a unique, non-null `idempotency_key` across the whole `audit_logs` table (`api/models.py`, `alembic/versions/0001_initial_schema.py`).
2. **Omitted idempotency header:** The contract says a fallback key is generated when `Idempotency-Key` is omitted. `submit_case_decision` leaves the key as `None`; no fallback is generated (`api/routes/cases.py`).
3. **Audit-log filter:** `GET /api/v1/audit-logs` also accepts `actor_username`, which is not listed among that route's contract query parameters (`api/routes/audit.py`).
4. **Unknown-route error shape:** The app's registered `HTTPException` handler does not format an unmatched route's Starlette 404. A local `TestClient` request to `/not-a-route` returned `404 {"detail":"Not Found"}`, not the documented error envelope.
5. **Customer identifiers in default responses:** Case summaries include the raw `customer_id`, and PII-reveal audit `after_state` records it. This conflicts with a broad reading of the contract's “PII always masked” statement, though names, email addresses, and phone numbers are masked in the case summary (`api/routes/cases.py`, `api/schemas.py`).

These items need a product decision before changing the frozen contract or implementation.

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
| `POST` | `/api/v1/fde/tune` | Risk-lead only; records a versioned tuning run and audit event |

Routes are registered in [api/main.py](../api/main.py) and implemented in [api/routes/cases.py](../api/routes/cases.py), [api/routes/audit.py](../api/routes/audit.py), and [api/routes/fde.py](../api/routes/fde.py).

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
