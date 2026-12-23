# Context Sentinel — Behavioral Fraud Intelligence Workbench

**Challenge:** Virtusa Jatayu Season 6 — Use Case 2: Forward Deployed Engineering, Behavioral Fraud Intelligence (Team Mark33)

Context Sentinel is an **advisory-only** fraud investigation workbench that replaces noisy static transaction rules with point-in-time behavioral baselines (Median + MAD with segment cold-start fallback), super-node-filtered entity graph correlation (`NetworkX`), calibrated ML scoring (`IsolationForest` + `LightGBM`), `SHAP` reason codes, read-only evidence-grounded narratives, and an immutable append-only audit loop in PostgreSQL 16.

---

## System Architecture

```mermaid
flowchart LR
    DB[(PostgreSQL 16\n11 Tables + Audit Trigger)] --> BEH[Point-in-Time Behavioral Engine\nMedian + MAD & Cold-Start]
    DB --> GR[NetworkX Graph Engine\nSuper-Node Filter deg > 15]
    BEH --> ML[IsolationForest + LightGBM\nSHAP Top Reasons 0..100]
    GR --> ML
    ML --> DB
    DB --> API[FastAPI + PyJWT RBAC\nSlowAPI + Atomic Locks]
    ML --> COP[Read-Only Copilot\nGrounded Citations]
    COP --> API
    API --> UI[React 18 + Vite + Tailwind\n4-Pane Workbench]
    API --> FDE[FDE Feedback Loop\nConfirm/Dismiss -> ModelRun]
    FDE --> ML
```

---

## Core System Invariants

1. **Advisory-Only Boundary:** Never auto-freezes accounts, blocks transactions, or mutates external payment rails.
2. **Score vs. Narrative Separation:** Deterministic rules + ML/SHAP own `risk_score`, `risk_tier`, and `top_reasons`. The copilot is strictly read-only.
3. **Point-in-Time & Super-Node Hygiene:** Strict chronological baseline processing (zero lookahead bias) with cold-start segment fallback (`prior_tx_count < 3`) and benign hub pruning (`degree > 15`).
4. **Default PII Masking:** Customer identifiers are masked in all default responses; unmasked reveal requires `investigator` or `risk_lead` and writes a `PII_REVEAL` audit record.
5. **Append-Only Auditability:** `audit_logs` is protected by a PostgreSQL `BEFORE UPDATE OR DELETE` trigger (`prevent_audit_log_mutation`) and ORM event guards.
6. **Atomic Dispositions:** `POST /api/v1/cases/{case_id}/decision` acquires a row lock (`FOR UPDATE`) and enforces `Idempotency-Key` deduplication.

---

## Measured Ablation & Scale Benchmark Results

### Controlled Demo Cohort (`K=4`, 25 customers / 982 events, `outputs/ablation_metrics.json`)

Includes `CASE_0002` ATO international burst, `CASE_0005–0007` structured shared-device mule ring, and `CASE_0009` benign travel lookalike with verified travel notice:

| Model Variant | Precision@4 | Recall | False-Positive Rate | Notes |
|---|---:|---:|---:|---|
| **Static Rules** | `0.25` | `0.25` | `0.3333` | Misses structured `<₹50k` ring; falsely flags travel (`100.0`) & SMEs |
| **Behavior-Only** | `0.75` | `1.00` | `0.0952` | Catches ATO burst; produces 2 FPs (`CASE_0009` travel & `CASE_0014` phone upgrade) |
| **Behavior + Graph** | **`1.00`** | **`1.00`** | **`0.0000`** | Ranks all 4 fraud cases (`85.70–99.91`) top 4; travel lookalike scored `13.76` (`Low`) |

### 500-Customer Noisy Stress Benchmark (`K=20`, 500 customers / 16,513 events, `outputs/scale_benchmark.json`)

Reproducible via `python scripts/benchmark_scale.py` (`seed=777`, including benign corporate NAT/utility hubs, forgotten travel notices, stealth fraud, and phone upgrades):

| Model Variant | Precision@20 | Recall | FPR | PR-AUC | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| **Static Rules** | `0.50` | `0.40` | `0.2000` | `0.2405` | `0.5926` |
| **Behavior-Only** | `0.85` | `0.96` | `0.0211` | `0.9065` | `0.9939` |
| **Behavior + Graph** | **`1.00`** | **`0.92`** | **`0.0000`** | **`0.9878`** | **`0.9992`** |

---

## Unseen CSV Intake, Timeline Replay & Holdout Validation

- **Unseen CSV Ingestion (`POST /api/v1/ingest/csv`):** Click **CSV Intake** in the top navigation bar (or call the API directly) to score arbitrary canonical Context Sentinel CSVs or IBM AML `HI-Small` ledgers (`Is Laundering` column stripped before scoring) completely in-memory without mutating PostgreSQL.
- **Observation Time Replay (`observed_at`):** Both Pane 3 (`TimelineGraphPane.tsx`) and the CSV Intake modal provide an interactive replay slider separating real-world `event_time` from delayed bank/partner `observed_at` arrival.
- **Holdout Split Governance (`POST /api/v1/fde/tune`):** When tuning weights/thresholds from `Confirm`/`Dismiss` analyst feedback, the engine also evaluates `holdout_metrics` strictly on unreviewed cases to prevent evaluation leakage.
- **Architecture Diagrams & Pitch Script:** See [docs/system-architecture.svg](docs/system-architecture.svg), [docs/system-architecture.jpg](docs/system-architecture.jpg), and [docs/ARCHITECTURE_WALKTHROUGH.md](docs/ARCHITECTURE_WALKTHROUGH.md).

---

## Demo Operator Credentials

| Username | Role | Password | Capabilities |
|---|---|---|---|
| `analyst` | `analyst` | `SentinelAnalyst!2026` | Queue triage, SHAP/graph inspection, dispositions (PII masked; `/reveal-pii` and `/fde/tune` return `403`) |
| `investigator` | `investigator` | `SentinelInvestigator!2026` | All analyst actions + audited PII reveal (`POST /reveal-pii`) |
| `risk_lead` | `risk_lead` | `SentinelLead!2026` | Full access + FDE model tuning (`POST /api/v1/fde/tune`) |

---

## Quickstart Setup & Startup

### 1. Environment & PostgreSQL 16 (ARM64/Apple Silicon Safe)
```bash
cp .env.example .env
# Note: if local port 5432 or 8000 is already in use on your machine,
# adjust POSTGRES_PORT / DATABASE_URL / VITE_API_BASE_URL in .env accordingly.
docker compose up -d --wait
```

### 2. Python Environment, Migrations, Seed & Pipeline
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

alembic upgrade head
python data/generate_data.py
python scripts/seed_db.py
python scripts/run_pipeline.py
```

### 3. Start Backend API & Frontend Workbench
```bash
# Terminal 1 — FastAPI Backend (use --port 8008 if 8000 is busy and update VITE_API_BASE_URL in .env)
uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — React + Vite UI
cd ui && npm install && npm run dev
```

Open `http://127.0.0.1:5173` in your browser and verify `http://127.0.0.1:8000/health` returns `{"status":"ok","database":"connected","service":"context-sentinel-api"}`.

---

## Verification & Testing

```bash
# Run full automated pytest suite (behavioral, graph, ML/ablation, RBAC, audit immutability, concurrency)
pytest -v

# Run frontend TypeScript check, ESLint & production build
cd ui && npx tsc --noEmit && npm run lint && npm run build
```

---

## Repository Structure

```text
context-sentinel/
├── GEMINI.md                  # Persistent workspace rules & invariants
├── BUILD_PLAN.md              # Sequential phase checklist & review gates
├── CONTEXT.md                 # Living architecture & progress state
├── README.md                  # Setup, credentials & benchmark results
├── docker-compose.yml         # PostgreSQL 16 (postgres:16-alpine)
├── alembic.ini & alembic/     # Schema migrations + audit_logs trigger
├── requirements.txt           # Python 3.11+ dependencies
├── .env.example               # Environment configuration template
├── docs/
│   ├── CONTRACTS.md           # Frozen schemas, REST routes, error envelope & RBAC
│   ├── PROJECT_STATUS.md      # Reconciled engineering verification status
│   ├── ARCHITECTURE_WALKTHROUGH.md # 2-min demo script, 30s pitch & judge Q&A
│   └── system-architecture.{jpg,svg}
├── data/
│   ├── generate_data.py       # Deterministic synthetic dataset generator (seed=42)
│   └── sample_unseen_ledger.csv # Sample canonical unseen ledger w/ delayed observed_at
├── engine/
│   ├── behavior_features.py   # Point-in-time Median+MAD baselines & 48h aggregation
│   ├── graph_features.py      # NetworkX entity graph, super-node filter & subgraphs
│   ├── score_explain.py       # Static rules, IsolationForest, LightGBM & SHAP reasons
│   ├── evaluate_ablation.py   # Static Rules vs. Behavior-Only vs. Behavior+Graph + holdout
│   └── copilot_summary.py     # Read-only grounded narrative + template fallback
├── api/
│   ├── main.py                # FastAPI app, CORS, SlowAPI rate limiter, logging
│   ├── database.py            # SQLAlchemy 2.0 engine/session & Alembic integration
│   ├── models.py              # ORM models + DB-level audit_logs immutability trigger
│   ├── schemas.py             # Pydantic v2 models & error envelope
│   ├── auth.py                # PyJWT auth, bcrypt hashing & RBAC dependencies
│   ├── limiter.py             # SlowAPI limiter configuration
│   └── routes/                # cases.py, audit.py, fde.py, ingest.py
├── scripts/
│   ├── seed_db.py             # Idempotent DB seeder (entities + 3 demo RBAC users)
│   ├── run_pipeline.py        # End-to-end feature -> graph -> ML/SHAP -> DB loader
│   └── benchmark_scale.py     # 500-customer / 16.5k-event stress benchmark
├── ui/                        # React 18 + TypeScript + Vite + Tailwind CSS workbench
├── tests/                     # Pytest unit, RBAC, immutability, concurrency & upgrade tests
└── outputs/
    ├── ablation_metrics.json
    └── scale_benchmark.json
```
