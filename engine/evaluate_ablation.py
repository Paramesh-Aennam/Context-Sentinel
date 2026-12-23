"""Ablation evaluation comparing Static Rules vs. Behavior-Only vs. Behavior + Graph."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ABLATION_PATH = BASE_DIR / "outputs" / "ablation_metrics.json"


def _eval_single_model(
    model_name: str,
    scored_rows: list[dict[str, Any]],
    score_key: str,
    ground_truth_by_cid: dict[str, bool],
    k: int = 4,
    alert_threshold: float = 45.0,
) -> dict[str, Any]:
    """Compute Precision@K, Recall, and False-Positive Rate for one scoring model."""
    ranked = sorted(
        scored_rows,
        key=lambda r: (-float(r[score_key]), r["case_id"]),
    )
    top_k = ranked[:k]
    top_k_tp = sum(1 for r in top_k if ground_truth_by_cid.get(r["customer_id"], False))
    precision_at_k = round(top_k_tp / max(k, 1), 4)

    positives = {r["customer_id"] for r in ranked if ground_truth_by_cid.get(r["customer_id"], False)}
    negatives = {r["customer_id"] for r in ranked if not ground_truth_by_cid.get(r["customer_id"], False)}

    flagged = [r for r in ranked if float(r[score_key]) >= alert_threshold]
    flagged_cids = {r["customer_id"] for r in flagged}

    tp = len(flagged_cids & positives)
    fp = len(flagged_cids & negatives)

    recall = round(tp / max(len(positives), 1), 4)
    fpr = round(fp / max(len(negatives), 1), 4)

    return {
        "model_name": model_name,
        "score_key": score_key,
        "k": k,
        "alert_threshold": alert_threshold,
        "precision_at_k": precision_at_k,
        "recall": recall,
        "false_positive_rate": fpr,
        "true_positives": tp,
        "false_positives": fp,
        "top_k_case_ids": [r["case_id"] for r in top_k],
        "flagged_case_ids": [r["case_id"] for r in flagged],
    }


def evaluate_ablation(
    scored_cases: dict[str, dict[str, Any]],
    customers_by_id: dict[str, dict[str, Any]],
    k: int = 4,
    alert_threshold: float = 45.0,
    output_path: Path | None = DEFAULT_ABLATION_PATH,
) -> dict[str, Any]:
    """Run ablation evaluation and persist metrics JSON."""
    ground_truth_by_cid = {
        cid: bool(cust.get("is_planted_fraud", False))
        for cid, cust in customers_by_id.items()
    }
    rows = list(scored_cases.values())

    static_metrics = _eval_single_model(
        "Static Rules", rows, "rule_score", ground_truth_by_cid, k=k, alert_threshold=alert_threshold
    )
    behavior_metrics = _eval_single_model(
        "Behavior-Only", rows, "behavior_score", ground_truth_by_cid, k=k, alert_threshold=alert_threshold
    )
    fusion_metrics = _eval_single_model(
        "Behavior + Graph", rows, "risk_score", ground_truth_by_cid, k=k, alert_threshold=alert_threshold
    )

    travel_case = scored_cases.get("CUST_0009", {})
    ato_case = scored_cases.get("CUST_0002", {})
    ring_cases = [scored_cases[c] for c in ("CUST_0005", "CUST_0006", "CUST_0007") if c in scored_cases]

    payload = {
        "k": k,
        "alert_threshold": alert_threshold,
        "dataset_summary": {
            "total_cases": len(rows),
            "planted_fraud_cases": sum(1 for v in ground_truth_by_cid.values() if v),
            "benign_cases": sum(1 for v in ground_truth_by_cid.values() if not v),
            "ato_case_score": ato_case.get("risk_score"),
            "ring_case_scores": {c["case_id"]: c["risk_score"] for c in ring_cases},
            "travel_lookalike_score": travel_case.get("risk_score"),
            "travel_lookalike_rule_score": travel_case.get("rule_score"),
        },
        "models": [static_metrics, behavior_metrics, fusion_metrics],
    }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return payload


def evaluate_holdout_split(
    scored_cases: dict[str, dict[str, Any]],
    customers_by_id: dict[str, dict[str, Any]],
    reviewed_customer_ids: set[str],
    alert_threshold: float = 45.0,
) -> dict[str, Any]:
    """Evaluate strictly on unreviewed holdout cases to avoid in-sample FDE tuning bias."""
    holdout_cids = {cid for cid in scored_cases if cid not in reviewed_customer_ids}
    holdout_scored = {cid: scored_cases[cid] for cid in holdout_cids}
    holdout_custs = {cid: customers_by_id[cid] for cid in holdout_cids if cid in customers_by_id}

    holdout_positives = sum(1 for c in holdout_custs.values() if bool(c.get("is_planted_fraud", False)))
    k_holdout = max(1, holdout_positives) if holdout_positives > 0 else min(4, max(1, len(holdout_scored)))

    if not holdout_scored:
        return {
            "holdout_case_count": 0,
            "holdout_fraud_count": 0,
            "reviewed_feedback_count": len(reviewed_customer_ids),
            "overlap_warning": "All cases were reviewed in feedback set; no unreviewed holdout cases remain.",
            "models": [],
        }

    eval_res = evaluate_ablation(
        holdout_scored,
        holdout_custs,
        k=k_holdout,
        alert_threshold=alert_threshold,
        output_path=None,
    )
    warning = (
        f"{len(reviewed_customer_ids)} reviewed case(s) excluded from holdout split to prevent feedback leakage."
        if reviewed_customer_ids
        else "No prior Confirm/Dismiss feedback samples; holdout equals full evaluation set."
    )
    return {
        "holdout_case_count": len(holdout_scored),
        "holdout_fraud_count": holdout_positives,
        "reviewed_feedback_count": len(reviewed_customer_ids),
        "k": k_holdout,
        "overlap_warning": warning,
        "models": eval_res["models"],
    }
