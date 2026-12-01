# Context Sentinel — Project Context

- **Hackathon & Team:** Virtusa Jatayu Season 6 (Stage 2) | Use Case 2: Forward Deployed Engineering — Behavioral Fraud Intelligence | Team Mark33 (CVR College of Engineering)
- **Current Stage & Step:** Stage 1, Step 1 (Blueprint docs & folder layout)
- **Target Stack (v1 MVP):** Python 3.11+, FastAPI, Pandas/NumPy, NetworkX, Scikit-Learn / LightGBM, SHAP, PostgreSQL (or SQLite fallback in local dev), React + Vite + Tailwind (or Streamlit option), LLM narrative wrapper with read-only evidence & fallback.

## Core Architecture & Guardrails
1. **Advisory-Only Copilot:** Never automatically freeze accounts, block transactions, or execute bank actions. Human investigators decide every case (`Confirm`, `Escalate`, `Dismiss`, `Need info`).
2. **Score vs. Narrative Separation:** Risk scores (`0–100`) and SHAP reason codes come from deterministic rules + behavioral/graph/ML scoring—never invented or altered by the LLM.
3. **PII Masking & Read-Only Evidence:** Customer PII is masked by default; summaries only cite facts from the retrieved case evidence packet.
4. **Append-Only Auditability:** Analyst dispositions and feedback/model tuning events append immutable audit records with timestamps, model version, and rationale.
5. **Point-in-Time & Super-Node Hygiene:** Features respect event chronology (no future leakage) and graph traversal filters out high-degree hub noise.
