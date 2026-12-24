# Context Sentinel — Living Architecture & Progress State (`CONTEXT.md`)

**Last Updated:** 2026-12-23  
**Current Phase:** Phase 6 + Post-Hackathon Presentation Upgrades (Scale Benchmark, Holdout Validation, Unseen CSV Intake & Replay Slider) — Complete

---

## 1. Phase Progress Summary

| Phase | Description | Status |
|---|---|---|
| Phase 1 | System Design, Contracts, Infrastructure & Deterministic Seed Data | Done (Review Gate 1 Passed) |
| Phase 2 | Point-in-Time Behavioral Engine, Graph Engine, ML/SHAP & Ablation | Done (Review Gate 2 Passed) |
| Phase 3 | FastAPI Backend, Auth/RBAC, PII Masking & Append-Only Audit Loop | Done (Review Gate 3 Passed) |
| Phase 4 | 4-Pane Investigator Workbench UI (React + TypeScript + Vite) | Done (Review Gate 4 Passed) |
| Phase 5 | Read-Only Grounded Copilot & FDE Feedback Tuning Loop | Done (Review Gate 5 Passed) |
| Phase 6 | Security Hardening, Automated Test Suite & Final Documentation | Done (Review Gate 6 Passed) |

---

## 2. Repository Structure

```text
JATAYU/
├── .github/
│   └── workflows/
│       └── ci.yml
├── GEMINI.md
├── BUILD_PLAN.md
├── CONTEXT.md
├── README.md
├── alembic.ini
├── alembic/
│   ├── env.py
│   ├── script.py.mako
│   └── versions/0001_initial_schema.py
├── docker-compose.yml
├── requirements.txt
├── .env.example
├── .gitignore
├── docs/
│   ├── CONTRACTS.md
│   ├── PROJECT_STATUS.md
│   ├── ARCHITECTURE_WALKTHROUGH.md
│   ├── system-architecture.jpg
│   └── system-architecture.svg
├── data/
│   ├── __init__.py
│   ├── generate_data.py
│   ├── sample_unseen_ledger.csv
│   └── generated/synthetic_dataset.json
├── engine/
│   ├── __init__.py
│   ├── behavior_features.py
│   ├── graph_features.py
│   ├── score_explain.py
│   ├── evaluate_ablation.py
│   └── copilot_summary.py
├── api/
│   ├── __init__.py
│   ├── main.py
│   ├── database.py
│   ├── models.py
│   ├── schemas.py
│   ├── auth.py
│   ├── limiter.py
│   └── routes/
│       ├── __init__.py
│       ├── cases.py
│       ├── audit.py
│       ├── fde.py
│       └── ingest.py
├── scripts/
│   ├── __init__.py
│   ├── seed_db.py
│   ├── run_pipeline.py
│   └── benchmark_scale.py
├── ui/
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   ├── postcss.config.js
│   ├── eslint.config.mjs
│   └── src/
│       ├── App.tsx
│       ├── main.tsx
│       ├── index.css
│       ├── vite-env.d.ts
│       ├── types/api.ts
│       ├── api/client.ts
│       └── components/
│           ├── AdvisoryBanner.tsx
│           ├── LoginView.tsx
│           ├── AlertQueuePane.tsx
│           ├── CaseOverviewPane.tsx
│           ├── TimelineGraphPane.tsx
│           ├── DispositionAuditPane.tsx
│           ├── GovernancePanel.tsx
│           ├── InteractiveEntityGraph.tsx
│           └── CsvIntakeModal.tsx
├── tests/
│   ├── conftest.py
│   ├── test_auth_secret.py
│   ├── test_engines.py
│   ├── test_api_rbac_audit.py
│   ├── test_concurrency_idempotency.py
│   └── test_upgrades.py
└── outputs/
    ├── ablation_metrics.json
    └── scale_benchmark.json
```

---

## 3. Database & Engine Status

- PostgreSQL 16 (`postgres:16-alpine`) running on configured port (`5434` in local `.env`, `5432` default in `.env.example`), migrated (`0001_initial_schema`) with `trg_audit_logs_immutable` trigger.
- Seeded idempotently with 25 customers, 982 events, and 3 RBAC demo users (`analyst`, `investigator`, `risk_lead`).
- `Behavior + Graph` achieves `Precision@4 = 1.00`, `Recall = 1.00`, `FPR = 0.00` vs. `Static Rules` (`Precision@4 = 0.25`, `Recall = 0.25`, `FPR = 0.3333`) and `Behavior-Only` (`Precision@4 = 0.75`, `Recall = 1.00`, `FPR = 0.0952`).
- 500-customer / 16,513-event noisy scale benchmark (`scripts/benchmark_scale.py` -> `outputs/scale_benchmark.json`): `Behavior + Graph` achieves `Precision@20 = 1.00`, `PR-AUC = 0.9878`, `ROC-AUC = 0.9992`, `FPR = 0.0000` vs. `Static Rules` (`Precision@20 = 0.50`, `PR-AUC = 0.2405`, `FPR = 0.2000`).

---

## 4. Security & API Status

- PyJWT bearer auth + `bcrypt` password verification + RBAC enforcement (`analyst`, `investigator`, `risk_lead`).
- SlowAPI rate limiting on auth, decision, and CSV intake routes, CORS from `.env`, security response headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`), standardized error envelope (including unmatched Starlette `404`/`405` routes), and structured JSON request logging with `X-Correlation-ID`.
- Read-only grounded copilot (`GET /api/v1/cases/{case_id}/copilot`) verified score-immutable.
- FDE feedback tuning (`POST /api/v1/fde/tune`, `risk_lead` only) verified with `model_runs` versioning, separate unreviewed `holdout_metrics` reporting, and `TUNE_MODEL` audit logging.
- Unseen CSV ingestion (`GET /api/v1/ingest/sample-csv`, `POST /api/v1/ingest/csv`) scores canonical or IBM AML HI-Small ledgers in-memory without mutating PostgreSQL, alongside an `observed_at` observation-time replay slider in Pane 3 (`TimelineGraphPane.tsx`) and `CsvIntakeModal.tsx`.
