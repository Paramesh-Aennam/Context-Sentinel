# GEMINI.md — Context Sentinel Workspace Rules

## Workflow & Source of Truth
1. Follow `BUILD_PLAN.md` strictly in sequential phase order. Never start Phase `N+1` until Phase `N`'s **Review Gate** passes.
2. Check off tasks (`- [x]`) in `BUILD_PLAN.md` ONLY after running and passing their verification command or test.
3. Keep `CONTEXT.md` (current phase, folder tree, DB schema summary, API status) and `docs/CONTRACTS.md` (REST routes, Pydantic schemas, error envelope, RBAC matrix) updated as the single source of truth after every phase.

## Strict Tech Stack
- **Database:** PostgreSQL 16 (`docker-compose.yml`, ARM64-safe) + SQLAlchemy 2.0 + Alembic (SQLite allowed only for unit tests).
- **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2, PyJWT, Passlib (`bcrypt`), SlowAPI (rate limiting).
- **ML / Graph / Compute:** Pandas, NumPy, NetworkX, Scikit-learn (`IsolationForest`), LightGBM, SHAP.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Recharts, Cytoscape/SVG Graph.
- **Testing:** Pytest, HTTPX (`TestClient`), ESLint, `tsc --noEmit`, `npm run build`.

## Non-Negotiable System Invariants
1. **No Placeholders:** Never leave `# TODO`, `pass`, stub functions, hardcoded UI scores, or mock-only logic.
2. **Advisory-Only Boundary:** The system NEVER auto-freezes accounts, blocks transactions, or mutates external payment states.
3. **Score vs. Narrative Separation:** Deterministic rules + ML/SHAP own `risk_score` (`0–100`), `risk_tier`, and `top_reasons`. Any LLM/copilot module is strictly read-only and may NEVER alter scores or reason codes.
4. **Point-in-Time & Super-Node Hygiene:** Behavioral baselines must process events strictly chronologically (zero lookahead bias) using Median + MAD with segment cold-start fallback (`prior_tx_count < 3`). Graph traversal must filter benign hubs (`degree > 15`).
5. **Default PII Masking:** Customer identifiers are masked in all default API responses; PII reveal requires `investigator` or `risk_lead` role and appends an audit record.
6. **Append-Only Auditability:** `audit_logs` is strictly immutable (no `UPDATE` or `DELETE` endpoints or ORM mutations; DB-level trigger/constraint blocks modification).
7. **Atomic Dispositions:** `POST /api/v1/cases/{case_id}/decision` must run in an atomic transaction with row locking and `Idempotency-Key` support.
