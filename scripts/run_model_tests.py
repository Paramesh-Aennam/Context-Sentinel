"""Comprehensive model evaluation & verification suite for Context Sentinel.

Runs reproducible tests across all scoring layers (Static Rules, IsolationForest,
Behavior-Only LightGBM, Behavior+Graph LightGBM + SHAP):
  1. Controlled 25-customer scenario benchmark (seed=42)
  2. Multi-seed 500-customer noisy stress benchmark (seeds=777, 1024, 2026 -> 1,500 accounts)
  3. 5-fold Stratified Cross-Validation on the prior training distribution (seed=101)
  4. Holdout split validation & unseen CSV ingestion tests (Canonical & IBM AML HI-Small)

Writes:
  - outputs/model_evaluation_metrics.json
  - outputs/model_evaluation_report.md
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from api.routes.ingest import run_csv_discovery
from data.generate_data import generate_dataset
from engine.behavior_features import (
    aggregate_48h_case_features,
    compute_point_in_time_event_features,
)
from engine.evaluate_ablation import evaluate_holdout_split
from engine.graph_features import compute_graph_features_and_subgraphs
from engine.score_explain import (
    BEHAVIOR_FEATURE_COLS,
    GRAPH_FEATURE_COLS,
    ModelParams,
    _build_prior_training_corpus,
    score_and_explain_cases,
)
from scripts.benchmark_scale import generate_scale_cohort

OUT_JSON = BASE_DIR / "outputs" / "model_evaluation_metrics.json"
OUT_MD = BASE_DIR / "outputs" / "model_evaluation_report.md"

MODEL_VIEWS = [
    ("Static Rules", "rule_score"),
    ("IsolationForest Only", "isolation_score"),
    ("Behavior-Only (LGB + Iso)", "behavior_score"),
    ("Behavior + Graph (Full Fusion)", "risk_score"),
]


def _compute_binary_metrics(
    scored: dict[str, dict[str, Any]],
    ground_truth_by_cid: dict[str, bool],
    score_key: str,
    k: int,
    threshold: float = 45.0,
) -> dict[str, Any]:
    cids = sorted(scored.keys())
    y_true = np.array([1 if ground_truth_by_cid.get(cid, False) else 0 for cid in cids], dtype=int)
    y_scores = np.array([float(scored[cid][score_key]) for cid in cids], dtype=float)
    y_pred = (y_scores >= threshold).astype(int)

    tn, fp, fn, tp = [int(x) for x in confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()]
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0

    ranked = sorted(cids, key=lambda cid: (-float(scored[cid][score_key]), cid))
    top_k = ranked[: min(k, len(ranked))]
    p_at_k = sum(1 for cid in top_k if ground_truth_by_cid.get(cid, False)) / len(top_k) if top_k else 0.0

    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "fpr": round(float(fpr), 4),
        "precision_at_k": round(float(p_at_k), 4),
        "k": k,
        "pr_auc": round(float(average_precision_score(y_true, y_scores)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_scores)), 4),
        "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
    }


def _score_cohort(cohort: dict[str, Any], seed: int, super_limit: int = 15) -> dict[str, dict[str, Any]]:
    enriched = compute_point_in_time_event_features(
        cohort["customers_clean"],
        cohort["events"],
        devices_by_id=cohort["devices_by_id"],
        ips_by_id=cohort["ips_by_id"],
    )
    beh = aggregate_48h_case_features(cohort["customers_clean"], enriched)
    graph = compute_graph_features_and_subgraphs(
        cohort["customers_clean"],
        cohort["accounts_by_cust"],
        cohort["devices_by_id"],
        cohort["ips_by_id"],
        cohort["cps_by_id"],
        cohort["flagged_entities"],
        cohort["events"],
        super_node_degree_limit=super_limit,
    )
    combined = {
        cid: {"customer_id": cid, "features": {**beh[cid]["features"], **graph[cid]["features"]}}
        for cid in cohort["customers_clean"]
    }
    return score_and_explain_cases(combined, params=ModelParams(super_node_degree_limit=super_limit), seed=seed)


def run_demo_cohort_eval() -> dict[str, Any]:
    raw = generate_dataset(seed=42, write_file=False)
    customers_clean = {c["customer_id"]: {k: v for k, v in c.items() if k not in ("scenario_tag", "is_planted_fraud")} for c in raw["customers"]}
    cohort = {
        "customers_clean": customers_clean,
        "accounts_by_cust": {a["customer_id"]: a for a in raw["accounts"]},
        "devices_by_id": {d["device_id"]: d for d in raw["devices"]},
        "ips_by_id": {ip["ip_id"]: ip for ip in raw["ips"]},
        "cps_by_id": {cp["counterparty_id"]: cp for cp in raw["counterparties"]},
        "flagged_entities": raw["flagged_entities"],
        "events": raw["events"],
    }
    scored = _score_cohort(cohort, seed=42)
    gt = {c["customer_id"]: bool(c["is_planted_fraud"]) for c in raw["customers"]}
    meta_by_cid = {c["customer_id"]: c for c in raw["customers"]}

    models = {
        label: _compute_binary_metrics(scored, gt, skey, k=4)
        for label, skey in MODEL_VIEWS
    }

    spotlights = []
    spotlight_cids = ["CUST_0002", "CUST_0005", "CUST_0006", "CUST_0007", "CUST_0009", "CUST_0014", "CUST_0021"]
    for cid in spotlight_cids:
        sc = scored[cid]
        top_drivers = [f"{r['feature']} ({r['contribution']:+.2f})" for r in sc["top_reasons"][:2]]
        spotlights.append(
            {
                "case_id": sc["case_id"],
                "customer_id": cid,
                "scenario_tag": meta_by_cid[cid]["scenario_tag"],
                "is_fraud": gt[cid],
                "rule_score": sc["rule_score"],
                "isolation_score": sc["isolation_score"],
                "behavior_score": sc["behavior_score"],
                "graph_score": sc["graph_score"],
                "risk_score": sc["risk_score"],
                "risk_tier": sc["risk_tier"],
                "top_shap_drivers": top_drivers,
            }
        )

    cust_eval = {c["customer_id"]: c for c in raw["customers"]}
    holdout = evaluate_holdout_split(scored, cust_eval, reviewed_customer_ids={"CUST_0002", "CUST_0009"})

    return {
        "customers": len(raw["customers"]),
        "events": len(raw["events"]),
        "fraud_cases": sum(1 for v in gt.values() if v),
        "models": models,
        "spotlights": spotlights,
        "holdout_after_2_reviews": holdout,
    }


def run_multiseed_scale_eval(seeds: list[int] | None = None) -> dict[str, Any]:
    seeds = seeds or [777, 1024, 2026]
    per_seed: list[dict[str, Any]] = []
    agg: dict[str, list[dict[str, Any]]] = {label: [] for label, _ in MODEL_VIEWS}
    runtimes: list[float] = []

    for seed in seeds:
        t0 = time.perf_counter()
        cohort = generate_scale_cohort(n_customers=500, seed=seed)
        scored = _score_cohort(cohort, seed=seed)
        elapsed = round(time.perf_counter() - t0, 3)
        runtimes.append(elapsed)

        gt = {cid: bool(meta["is_planted_fraud"]) for cid, meta in cohort["customers_eval"].items()}
        seed_models = {}
        for label, skey in MODEL_VIEWS:
            m = _compute_binary_metrics(scored, gt, skey, k=20)
            seed_models[label] = m
            agg[label].append(m)

        per_seed.append(
            {
                "seed": seed,
                "customers": len(scored),
                "events": len(cohort["events"]),
                "fraud_cases": sum(1 for v in gt.values() if v),
                "runtime_seconds": elapsed,
                "models": seed_models,
            }
        )

    summary: dict[str, dict[str, Any]] = {}
    metric_keys = ["accuracy", "precision", "recall", "f1", "fpr", "precision_at_k", "pr_auc", "roc_auc"]
    for label, runs in agg.items():
        summary[label] = {
            mk: {
                "mean": round(float(np.mean([r[mk] for r in runs])), 4),
                "std": round(float(np.std([r[mk] for r in runs])), 4),
            }
            for mk in metric_keys
        }

    return {
        "seeds": seeds,
        "total_accounts_evaluated": len(seeds) * 500,
        "total_events_evaluated": sum(item["events"] for item in per_seed),
        "mean_runtime_seconds": round(float(np.mean(runtimes)), 3),
        "per_seed": per_seed,
        "summary_mean_std": summary,
    }


def run_prior_cv_eval() -> dict[str, Any]:
    """5-fold stratified CV on the independent synthetic prior training corpus (seed=101, n=610)."""
    df, y, w = _build_prior_training_corpus(seed=101)
    beh_cols = BEHAVIOR_FEATURE_COLS + ["isolation_score"]
    full_cols = beh_cols + GRAPH_FEATURE_COLS

    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    configs = [
        ("LightGBM (Behavior-Only Features)", beh_cols, 90, 12, 0.55),
        ("LightGBM (Behavior + Graph Features)", full_cols, 120, 14, 0.50),
    ]

    results: dict[str, Any] = {}
    for title, cols, n_est, leaves, col_sub in configs:
        accs, f1s, prs, rocs = [], [], [], []
        X = df[cols]
        for tr_idx, va_idx in skf.split(X, y):
            clf = lgb.LGBMClassifier(
                n_estimators=n_est,
                max_depth=4,
                num_leaves=leaves,
                learning_rate=0.06,
                min_child_samples=8,
                colsample_bytree=col_sub,
                subsample=0.85,
                subsample_freq=1,
                random_state=42,
                verbose=-1,
            )
            clf.fit(X.iloc[tr_idx], y[tr_idx], sample_weight=w[tr_idx])
            probs = clf.predict_proba(X.iloc[va_idx])[:, 1]
            preds = (probs >= 0.45).astype(int)
            y_va = y[va_idx]
            accs.append(float(accuracy_score(y_va, preds)))
            f1s.append(float(f1_score(y_va, preds)))
            prs.append(float(average_precision_score(y_va, probs)))
            rocs.append(float(roc_auc_score(y_va, probs)))

        results[title] = {
            "samples": int(len(y)),
            "positives": int(np.sum(y)),
            "accuracy": {"mean": round(float(np.mean(accs)), 4), "std": round(float(np.std(accs)), 4)},
            "f1": {"mean": round(float(np.mean(f1s)), 4), "std": round(float(np.std(f1s)), 4)},
            "pr_auc": {"mean": round(float(np.mean(prs)), 4), "std": round(float(np.std(prs)), 4)},
            "roc_auc": {"mean": round(float(np.mean(rocs)), 4), "std": round(float(np.std(rocs)), 4)},
        }

    return results


def run_unseen_csv_eval() -> dict[str, Any]:
    """Run scoring tests against the unseen canonical & IBM AML HI-Small CSV cohorts."""
    out: dict[str, Any] = {}
    for rel in ["data/test_unseen_cohort.csv", "data/test_unseen_ibm_aml.csv"]:
        path = BASE_DIR / rel
        if not path.exists():
            continue
        res = run_csv_discovery(path.name, path.read_text(encoding="utf-8"))
        out[rel] = {
            "detected_format": res.detected_format,
            "total_rows": res.total_rows,
            "unique_customers": res.unique_customers,
            "delayed_observation_events": res.delayed_observation_events,
            "super_nodes_pruned": res.super_nodes_pruned,
            "eval_summary": res.eval_summary,
            "top_cases": [
                {
                    "case_id": c.case_id,
                    "risk_score": c.risk_score,
                    "risk_tier": c.risk_tier,
                    "rule_score": c.rule_score,
                    "behavior_score": c.behavior_score,
                    "graph_score": c.graph_score,
                    "isolation_score": c.isolation_score,
                }
                for c in res.cases[:6]
            ],
        }
    return out


def format_markdown_report(payload: dict[str, Any]) -> str:
    demo = payload["demo_cohort_25"]
    scale = payload["multiseed_scale_500"]
    cv = payload["prior_5fold_cv"]
    csvs = payload["unseen_csv_tests"]

    lines: list[str] = [
        "# Context Sentinel — Model Validation & Accuracy Report",
        "",
        f"**Generated (UTC):** `{payload['generated_at']}`  ",
        "**Alert Classification Cutoff:** `risk_score >= 45.0` (`Medium` / `High` tier)  ",
        "**Models Evaluated:** Static Rules Baseline, Unsupervised `IsolationForest` (`n_estimators=150`), Behavioral `LightGBM` (`n_estimators=90, max_depth=4`), and Full **Behavior + Graph `LightGBM` (`n_estimators=120, max_depth=4`) + SHAP TreeExplainer**.",
        "",
        "---",
        "",
        f"## 1. Controlled Scenario Cohort ({demo['customers']} Customers, {demo['events']} Events, {demo['fraud_cases']} Fraud Cases)",
        "",
        "| Model Architecture | Accuracy | Precision | Recall | F1-Score | FPR | Precision@4 | PR-AUC | ROC-AUC | Confusion (`TP/FP/TN/FN`) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for name, m in demo["models"].items():
        cm = m["confusion_matrix"]
        lines.append(
            f"| **{name}** | `{m['accuracy']:.4f}` | `{m['precision']:.4f}` | `{m['recall']:.4f}` | "
            f"`{m['f1']:.4f}` | `{m['fpr']:.4f}` | `{m['precision_at_k']:.2f}` | `{m['pr_auc']:.4f}` | "
            f"`{m['roc_auc']:.4f}` | `{cm['tp']}/{cm['fp']}/{cm['tn']}/{cm['fn']}` |"
        )

    lines += [
        "",
        "### Scenario Score Breakdown & Top SHAP Drivers",
        "",
        "| Case ID | Scenario | Fraud? | Static Rule | IsolationForest | Behavior-Only | Graph | **Final Risk (Tier)** | Top 2 SHAP Drivers |",
        "|---|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for sp in demo["spotlights"]:
        drivers = "; ".join(sp["top_shap_drivers"])
        lines.append(
            f"| `{sp['case_id']}` | `{sp['scenario_tag']}` | `{'Yes' if sp['is_fraud'] else 'No'}` | "
            f"`{sp['rule_score']:.2f}` | `{sp['isolation_score']:.2f}` | `{sp['behavior_score']:.2f}` | "
            f"`{sp['graph_score']:.2f}` | **`{sp['risk_score']:.2f} ({sp['risk_tier']})`** | `{drivers}` |"
        )

    hold_full = demo["holdout_after_2_reviews"]["models"][2]
    lines += [
        "",
        f"**Holdout Split Check (excluding 2 reviewed cases -> {demo['holdout_after_2_reviews']['holdout_case_count']} unreviewed cases, {demo['holdout_after_2_reviews']['holdout_fraud_count']} unreviewed fraud):** "
        f"Behavior + Graph achieved `Precision@{hold_full['k']} = {hold_full['precision_at_k']:.2f}`, `Recall = {hold_full['recall']:.2f}`, `FPR = {hold_full['false_positive_rate']:.4f}`.",
        "",
        "---",
        "",
        f"## 2. Multi-Seed Noisy Stress Evaluation ({len(scale['seeds'])} Seeds × 500 Accounts = {scale['total_accounts_evaluated']} Accounts, {scale['total_events_evaluated']} Events)",
        "",
        f"Evaluates generalizability across unseen cohorts (`seeds={scale['seeds']}`) containing shared corporate NAT/utility super-nodes (`degree > 15`), travelers who forgot travel notices, personal phone upgrades, and borderline stealth mule transfers (mean end-to-end runtime: `{scale['mean_runtime_seconds']}s` per 500 accounts).",
        "",
        "| Model Architecture | Accuracy (Mean ± Std) | Precision | Recall | F1-Score | FPR | Precision@20 | PR-AUC | ROC-AUC |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for name, s in scale["summary_mean_std"].items():
        lines.append(
            f"| **{name}** | `{s['accuracy']['mean']:.4f} ± {s['accuracy']['std']:.4f}` | "
            f"`{s['precision']['mean']:.4f}` | `{s['recall']['mean']:.4f}` | `{s['f1']['mean']:.4f}` | "
            f"`{s['fpr']['mean']:.4f}` | `{s['precision_at_k']['mean']:.4f}` | "
            f"`{s['pr_auc']['mean']:.4f}` | `{s['roc_auc']['mean']:.4f}` |"
        )

    lines += [
        "",
        "---",
        "",
        "## 3. 5-Fold Stratified Cross-Validation on Calibration Prior Corpus (`seed=101`, `n=610`)",
        "",
        "| Classifier Configuration | Samples (Positives) | 5-Fold Accuracy | 5-Fold F1-Score | 5-Fold PR-AUC | 5-Fold ROC-AUC |",
        "|---|---:|---|---|---|---|",
    ]
    for name, r in cv.items():
        lines.append(
            f"| **{name}** | `{r['samples']} ({r['positives']})` | "
            f"`{r['accuracy']['mean']:.4f} ± {r['accuracy']['std']:.4f}` | "
            f"`{r['f1']['mean']:.4f} ± {r['f1']['std']:.4f}` | "
            f"`{r['pr_auc']['mean']:.4f} ± {r['pr_auc']['std']:.4f}` | "
            f"`{r['roc_auc']['mean']:.4f} ± {r['roc_auc']['std']:.4f}` |"
        )

    lines += [
        "",
        "---",
        "",
        "## 4. Unseen CSV Ledger Validation (`POST /api/v1/ingest/csv` Pipeline)",
        "",
    ]
    for rel, info in csvs.items():
        lines.append(f"### File: `{rel}` (`{info['detected_format']}`)")
        lines.append(
            f"- **Rows / Customers:** `{info['total_rows']}` rows across `{info['unique_customers']}` unseen customers | "
            f"**Delayed Arrivals (`observed_at > event_time`):** `{info['delayed_observation_events']}` | "
            f"**Pruned Benign Hubs (`deg > 15`):** `{', '.join(info['super_nodes_pruned']) or 'None'}`"
        )
        if info.get("eval_summary"):
            es = info["eval_summary"]
            lines.append(
                f"- **Outcome Labels Stripped Pre-Scoring (Post-Hoc Check):** Caught **`{es['flagged_true_positives']} / {es['labeled_fraud_customers']}`** labeled laundering accounts."
            )
        lines.append("")
        lines.append("| Case ID | Final Risk (Tier) | Static Rule | IsolationForest | Behavior-Only | Graph |")
        lines.append("|---|---|---:|---:|---:|---:|")
        for c in info["top_cases"]:
            lines.append(
                f"| `{c['case_id']}` | **`{c['risk_score']:.2f} ({c['risk_tier']})`** | "
                f"`{c['rule_score']:.2f}` | `{c['isolation_score']:.2f}` | `{c['behavior_score']:.2f}` | `{c['graph_score']:.2f}` |"
            )
        lines.append("")

    lines += [
        "---",
        "",
        "## 5. How to Reproduce Locally",
        "",
        "```bash",
        ".venv/bin/python scripts/run_model_tests.py",
        ".venv/bin/python -m pytest tests/test_engines.py -v",
        "```",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "demo_cohort_25": run_demo_cohort_eval(),
        "multiseed_scale_500": run_multiseed_scale_eval([777, 1024, 2026]),
        "prior_5fold_cv": run_prior_cv_eval(),
        "unseen_csv_tests": run_unseen_csv_eval(),
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    OUT_MD.write_text(format_markdown_report(payload), encoding="utf-8")

    print(f"Wrote {OUT_JSON}")
    print(f"Wrote {OUT_MD}")
    print("--- Multi-Seed Scale Mean (Behavior + Graph) ---")
    bg = payload["multiseed_scale_500"]["summary_mean_std"]["Behavior + Graph (Full Fusion)"]
    for k, v in bg.items():
        print(f"  {k}: {v['mean']:.4f} ± {v['std']:.4f}")


if __name__ == "__main__":
    main()
