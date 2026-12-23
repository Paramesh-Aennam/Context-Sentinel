"""Ablation metrics and FDE feedback tuning governance routes."""

from __future__ import annotations

import json
import os

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import get_current_user, require_roles
from api.database import get_db
from api.limiter import limiter
from api.models import AuditLog, Case, Customer, ModelRun, User, utcnow
from api.schemas import (
    AblationMetricsResponse,
    AblationModelMetrics,
    FDETuneRequest,
    FDETuneResponse,
    ModelRunItem,
)
from engine.evaluate_ablation import DEFAULT_ABLATION_PATH, evaluate_holdout_split
from engine.score_explain import ModelParams
from scripts.run_pipeline import execute_pipeline

router = APIRouter(prefix="/api/v1", tags=["fde"])


def _tier_counts(cases: list[Case]) -> dict[str, int]:
    counts = {"High": 0, "Medium": 0, "Low": 0}
    for c in cases:
        counts[c.risk_tier] = counts.get(c.risk_tier, 0) + 1
    return counts


def _next_model_version(existing_runs: list[ModelRun]) -> str:
    fde_count = sum(1 for r in existing_runs if r.run_type == "fde_tune")
    return f"v1.{fde_count + 1}.0"


@router.get("/metrics/ablation", response_model=AblationMetricsResponse)
def get_ablation_metrics(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AblationMetricsResponse:
    """Return latest ablation comparison metrics and versioned model_runs history."""
    runs = db.scalars(select(ModelRun).order_by(ModelRun.created_at.desc(), ModelRun.id.desc())).all()

    run_items = [
        ModelRunItem(
            id=r.id,
            model_version=r.model_version,
            run_type=r.run_type,
            triggered_by=r.triggered_by,
            params_json=dict(r.params_json or {}),
            metrics_json=dict(r.metrics_json or {}),
            notes=r.notes,
            created_at=r.created_at,
        )
        for r in runs
    ]

    if run_items and run_items[0].metrics_json:
        ab_data = run_items[0].metrics_json
    elif DEFAULT_ABLATION_PATH.exists():
        ab_data = json.loads(DEFAULT_ABLATION_PATH.read_text(encoding="utf-8"))
    else:
        ab_data = {"k": 4, "dataset_summary": {}, "models": []}

    return AblationMetricsResponse(
        k=int(ab_data.get("k", 4)),
        dataset_summary=dict(ab_data.get("dataset_summary", {})),
        models=[AblationModelMetrics(**m) for m in ab_data.get("models", [])],
        latest_model_run=run_items[0] if run_items else None,
        model_runs=run_items,
    )


@router.post("/fde/tune", response_model=FDETuneResponse)
@limiter.limit("30/minute")
def run_fde_feedback_tune(
    request: Request,
    payload: FDETuneRequest,
    current_user: User = Depends(require_roles("risk_lead")),
    db: Session = Depends(get_db),
) -> FDETuneResponse:
    """Incorporate Confirm/Dismiss analyst dispositions to retrain & calibrate a new model version."""
    existing_runs = db.scalars(select(ModelRun).order_by(ModelRun.created_at.desc(), ModelRun.id.desc())).all()
    latest_run = existing_runs[0] if existing_runs else None
    previous_version = latest_run.model_version if latest_run else "v1.0.0"
    before_metrics = dict(latest_run.metrics_json or {}) if latest_run else {}

    all_cases = db.scalars(select(Case)).all()
    tier_counts_before = _tier_counts(all_cases)

    # Collect Confirm/Dismiss analyst feedback ONLY
    feedback_rows: list[dict] = []
    reviewed_customer_ids: set[str] = set()
    confirmed_cnt = 0
    dismissed_cnt = 0
    for c in all_cases:
        if c.status == "confirmed":
            feedback_rows.append({"case_id": c.case_id, "label": 1, "features": dict(c.feature_vector or {})})
            reviewed_customer_ids.add(c.customer_id)
            confirmed_cnt += 1
        elif c.status == "dismissed":
            feedback_rows.append({"case_id": c.case_id, "label": 0, "features": dict(c.feature_vector or {})})
            reviewed_customer_ids.add(c.customer_id)
            dismissed_cnt += 1

    prev_params = dict(latest_run.params_json or {}) if latest_run else {}
    params = ModelParams(
        high_threshold=float(prev_params.get("high_threshold", 75.0)),
        medium_threshold=float(prev_params.get("medium_threshold", 45.0)),
        behavior_lgb_weight=float(prev_params.get("behavior_lgb_weight", 0.16)),
        graph_lgb_weight=float(prev_params.get("graph_lgb_weight", 0.72)),
        isolation_weight=float(prev_params.get("isolation_weight", 0.12)),
        super_node_degree_limit=int(prev_params.get("super_node_degree_limit", 15)),
    )

    if payload.apply_reweight and dismissed_cnt > confirmed_cnt:
        # Slight upward threshold / graph-weight calibration when false-positive dismissals dominate
        params.graph_lgb_weight = min(0.78, round(params.graph_lgb_weight + 0.02, 4))
        params.behavior_lgb_weight = max(0.12, round(1.0 - params.graph_lgb_weight - params.isolation_weight, 4))

    new_version = _next_model_version(existing_runs)
    tune_notes = payload.notes or (
        f"FDE feedback tuning incorporating {confirmed_cnt} confirmed and {dismissed_cnt} dismissed cases"
    )

    result = execute_pipeline(
        db,
        model_version=new_version,
        run_type="fde_tune",
        triggered_by=current_user.username,
        params=params,
        feedback_rows=feedback_rows if feedback_rows else None,
        notes=tune_notes,
        write_ablation_file=os.getenv("CONTEXT_SENTINEL_TEST_MODE") != "1",
    )

    updated_cases = db.scalars(select(Case)).all()
    tier_counts_after = _tier_counts(updated_cases)

    customers_eval = {
        cust.customer_id: {
            "customer_id": cust.customer_id,
            "is_planted_fraud": cust.is_planted_fraud,
        }
        for cust in db.scalars(select(Customer).where(Customer.scenario_tag != "csv_import")).all()
    }
    seeded_reviewed_ids = reviewed_customer_ids & set(customers_eval.keys())
    holdout_metrics = evaluate_holdout_split(
        result["scored_cases"],
        customers_eval,
        reviewed_customer_ids=seeded_reviewed_ids,
        alert_threshold=params.medium_threshold,
    )
    eval_note = holdout_metrics["overlap_warning"]

    latest_created_run = db.scalar(select(ModelRun).where(ModelRun.model_version == new_version))
    if latest_created_run is not None:
        latest_created_run.metrics_json = {
            **dict(latest_created_run.metrics_json or {}),
            "holdout_validation": holdout_metrics,
        }

    audit_entry = AuditLog(
        case_id=None,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="TUNE_MODEL",
        reason=tune_notes,
        before_state={
            "model_version": previous_version,
            "tier_counts": tier_counts_before,
        },
        after_state={
            "model_version": new_version,
            "tier_counts": tier_counts_after,
            "feedback_counts": {"confirmed": confirmed_cnt, "dismissed": dismissed_cnt},
            "holdout_case_count": holdout_metrics["holdout_case_count"],
        },
        metadata_json={
            "params": params.to_dict(),
            "evaluation_note": eval_note,
            "client_ip": request.client.host if request.client else "unknown",
        },
        created_at=utcnow(),
    )
    db.add(audit_entry)
    db.commit()
    db.refresh(audit_entry)

    return FDETuneResponse(
        previous_version=previous_version,
        new_version=new_version,
        feedback_counts={"confirmed": confirmed_cnt, "dismissed": dismissed_cnt},
        before_metrics=before_metrics,
        after_metrics=result["ablation"],
        holdout_metrics=holdout_metrics,
        evaluation_note=eval_note,
        tier_counts_before=tier_counts_before,
        tier_counts_after=tier_counts_after,
        params=params.to_dict(),
        audit_log_id=audit_entry.id,
    )
