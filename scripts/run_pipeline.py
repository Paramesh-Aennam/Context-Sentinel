"""End-to-end behavioral -> graph -> ML/SHAP -> ablation pipeline runner."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from api.database import SessionLocal
from api.models import (
    Account,
    AuditLog,
    Case,
    Counterparty,
    Customer,
    Device,
    Event,
    FlaggedEntity,
    IPAddress,
    ModelRun,
)
from engine.behavior_features import (
    aggregate_48h_case_features,
    compute_point_in_time_event_features,
)
from engine.evaluate_ablation import DEFAULT_ABLATION_PATH, evaluate_ablation
from engine.graph_features import compute_graph_features_and_subgraphs
from engine.score_explain import ModelParams, score_and_explain_cases


def _load_domain_snapshot(db: Session) -> dict[str, Any]:
    """Load seeded benchmark entities and events without exposing evaluation labels or CSV imports."""
    customers_rows = db.scalars(
        select(Customer)
        .where(Customer.scenario_tag != "csv_import")
        .order_by(Customer.customer_id)
    ).all()
    seeded_cids = {c.customer_id for c in customers_rows}
    accounts_rows = [a for a in db.scalars(select(Account)).all() if a.customer_id in seeded_cids]
    devices_rows = db.scalars(select(Device)).all()
    ips_rows = db.scalars(select(IPAddress)).all()
    cps_rows = db.scalars(select(Counterparty)).all()
    flagged_rows = db.scalars(select(FlaggedEntity)).all()
    events_rows = [
        e
        for e in db.scalars(select(Event).order_by(Event.event_time, Event.event_id)).all()
        if e.customer_id in seeded_cids
    ]

    customers_eval: dict[str, dict[str, Any]] = {}
    customers_clean: dict[str, dict[str, Any]] = {}
    for c in customers_rows:
        customers_eval[c.customer_id] = {
            "customer_id": c.customer_id,
            "full_name": c.full_name,
            "segment": c.segment,
            "home_country": c.home_country,
            "home_city": c.home_city,
            "scenario_tag": c.scenario_tag,
            "is_planted_fraud": c.is_planted_fraud,
        }
        # Clean profile stripped of ground-truth columns for feature/graph/scoring engines
        customers_clean[c.customer_id] = {
            "customer_id": c.customer_id,
            "full_name": c.full_name,
            "segment": c.segment,
            "home_country": c.home_country,
            "home_city": c.home_city,
        }

    accounts_by_cust = {
        a.customer_id: {
            "account_id": a.account_id,
            "customer_id": a.customer_id,
            "account_number_masked": a.account_number_masked,
            "account_type": a.account_type,
            "balance": a.balance,
        }
        for a in accounts_rows
    }

    devices_by_id = {
        d.device_id: {
            "device_id": d.device_id,
            "os_type": d.os_type,
            "device_model": d.device_model,
            "is_emulator": d.is_emulator,
        }
        for d in devices_rows
    }

    ips_by_id = {
        ip.ip_id: {
            "ip_id": ip.ip_id,
            "country_code": ip.country_code,
            "city": ip.city,
            "is_vpn": ip.is_vpn,
            "is_datacenter": ip.is_datacenter,
        }
        for ip in ips_rows
    }

    cps_by_id = {
        cp.counterparty_id: {
            "counterparty_id": cp.counterparty_id,
            "name": cp.name,
            "counterparty_type": cp.counterparty_type,
            "country_code": cp.country_code,
        }
        for cp in cps_rows
    }

    flagged_list = [
        {
            "flagged_id": f.flagged_id,
            "entity_type": f.entity_type,
            "entity_id": f.entity_id,
            "flag_reason": f.flag_reason,
            "severity": f.severity,
        }
        for f in flagged_rows
    ]

    events_clean = [
        {
            "event_id": e.event_id,
            "customer_id": e.customer_id,
            "account_id": e.account_id,
            "device_id": e.device_id,
            "ip_id": e.ip_id,
            "counterparty_id": e.counterparty_id,
            "event_type": e.event_type,
            "amount": e.amount,
            "currency": e.currency,
            "channel": e.channel,
            "country_code": e.country_code,
            "city": e.city,
            "is_vpn": e.is_vpn,
            "event_time": e.event_time,
            "observed_at": e.observed_at,
            "metadata_json": e.metadata_json,
        }
        for e in events_rows
    ]

    return {
        "customers_eval": customers_eval,
        "customers_clean": customers_clean,
        "accounts_by_cust": accounts_by_cust,
        "devices_by_id": devices_by_id,
        "ips_by_id": ips_by_id,
        "cps_by_id": cps_by_id,
        "flagged_list": flagged_list,
        "events_clean": events_clean,
    }


def execute_pipeline(
    db: Session,
    *,
    model_version: str = "v1.0.0",
    run_type: str = "initial_pipeline",
    triggered_by: str = "system",
    params: ModelParams | None = None,
    feedback_rows: list[dict[str, Any]] | None = None,
    notes: str | None = None,
    write_ablation_file: bool = True,
) -> dict[str, Any]:
    """Execute end-to-end feature -> graph -> ML/SHAP -> ablation pipeline and persist results."""
    params = params or ModelParams(
        super_node_degree_limit=int(os.getenv("SUPER_NODE_DEGREE_LIMIT", "15"))
    )
    cold_start_min_tx = int(os.getenv("COLD_START_MIN_TX", "3"))
    seed = int(os.getenv("RANDOM_SEED", "42"))

    snap = _load_domain_snapshot(db)
    if not snap["customers_clean"]:
        raise RuntimeError("Database has no seeded customers. Run scripts/seed_db.py first.")

    # 1. Point-in-time behavioral features & 48h case aggregation
    enriched_events = compute_point_in_time_event_features(
        snap["customers_clean"],
        snap["events_clean"],
        devices_by_id=snap["devices_by_id"],
        ips_by_id=snap["ips_by_id"],
        cold_start_min_tx=cold_start_min_tx,
    )
    beh_cases = aggregate_48h_case_features(
        snap["customers_clean"],
        enriched_events,
        cold_start_min_tx=cold_start_min_tx,
    )

    # 2. NetworkX entity graph & super-node filtering
    graph_cases = compute_graph_features_and_subgraphs(
        snap["customers_clean"],
        snap["accounts_by_cust"],
        snap["devices_by_id"],
        snap["ips_by_id"],
        snap["cps_by_id"],
        snap["flagged_list"],
        snap["events_clean"],
        super_node_degree_limit=params.super_node_degree_limit,
    )

    # 3. Combine features and run ML/SHAP scoring
    combined_inputs: dict[str, dict[str, Any]] = {}
    for cid in snap["customers_clean"]:
        merged_features = {
            **beh_cases[cid]["features"],
            **graph_cases[cid]["features"],
        }
        combined_inputs[cid] = {
            "customer_id": cid,
            "features": merged_features,
        }

    scored = score_and_explain_cases(
        combined_inputs,
        params=params,
        feedback_rows=feedback_rows,
        seed=seed,
    )

    # 4. Ablation evaluation (ground truth isolated strictly inside evaluate_ablation)
    ablation = evaluate_ablation(
        scored,
        snap["customers_eval"],
        k=4,
        alert_threshold=params.medium_threshold,
        output_path=DEFAULT_ABLATION_PATH if write_ablation_file else None,
    )

    # 5. Persist scored cases idempotently (preserving analyst dispositions if already reviewed)
    for cid, sc in scored.items():
        case_id = sc["case_id"]
        beh = beh_cases[cid]
        gr = graph_cases[cid]
        acct_id = snap["accounts_by_cust"][cid]["account_id"]
        tags = list(dict.fromkeys(beh["pattern_tags"] + gr["pattern_tags"]))

        existing_case = db.get(Case, case_id)
        if existing_case is None:
            db.add(
                Case(
                    case_id=case_id,
                    customer_id=cid,
                    account_id=acct_id,
                    window_start=beh["window_start"],
                    window_end=beh["window_end"],
                    status="open",
                    risk_score=sc["risk_score"],
                    risk_tier=sc["risk_tier"],
                    rule_score=sc["rule_score"],
                    behavior_score=sc["behavior_score"],
                    graph_score=sc["graph_score"],
                    isolation_score=sc["isolation_score"],
                    pattern_tags=tags,
                    top_reasons=sc["top_reasons"],
                    feature_vector=combined_inputs[cid]["features"],
                    subgraph_json=gr["subgraph_json"],
                    model_version=model_version,
                    event_count_48h=beh["event_count_48h"],
                    total_outbound_48h=beh["total_outbound_48h"],
                )
            )
        else:
            existing_case.window_start = beh["window_start"]
            existing_case.window_end = beh["window_end"]
            existing_case.risk_score = sc["risk_score"]
            existing_case.risk_tier = sc["risk_tier"]
            existing_case.rule_score = sc["rule_score"]
            existing_case.behavior_score = sc["behavior_score"]
            existing_case.graph_score = sc["graph_score"]
            existing_case.isolation_score = sc["isolation_score"]
            existing_case.pattern_tags = tags
            existing_case.top_reasons = sc["top_reasons"]
            existing_case.feature_vector = combined_inputs[cid]["features"]
            existing_case.subgraph_json = gr["subgraph_json"]
            existing_case.model_version = model_version
            existing_case.event_count_48h = beh["event_count_48h"]
            existing_case.total_outbound_48h = beh["total_outbound_48h"]

    # 6. Persist versioned ModelRun record
    existing_run = db.scalar(select(ModelRun).where(ModelRun.model_version == model_version))
    if existing_run is None:
        db.add(
            ModelRun(
                model_version=model_version,
                run_type=run_type,
                triggered_by=triggered_by,
                params_json=params.to_dict(),
                metrics_json=ablation,
                notes=notes or "Initial behavior + graph LightGBM + SHAP pipeline run",
            )
        )
    else:
        existing_run.params_json = params.to_dict()
        existing_run.metrics_json = ablation
        existing_run.notes = notes or existing_run.notes

    # 7. Append audit log entry if initial pipeline run
    if run_type == "initial_pipeline":
        db.add(
            AuditLog(
                case_id=None,
                actor_username=triggered_by,
                actor_role="system",
                action="PIPELINE_RUN",
                reason=f"Executed {model_version} scoring and SHAP explanation pipeline across {len(scored)} cases",
                metadata_json={"model_version": model_version, "case_count": len(scored)},
            )
        )

    db.commit()
    return {
        "model_version": model_version,
        "cases_scored": len(scored),
        "ablation": ablation,
        "scored_cases": scored,
    }


def main() -> None:
    with SessionLocal() as db:
        result = execute_pipeline(db, model_version="v1.0.0", run_type="initial_pipeline")
    ab = result["ablation"]
    print(f"Pipeline complete ({result['model_version']}): {result['cases_scored']} cases scored.")
    print("Scenario scores:", ab["dataset_summary"])
    for m in ab["models"]:
        print(
            f"  {m['model_name']}: P@{m['k']}={m['precision_at_k']:.2f}, "
            f"Recall={m['recall']:.2f}, FPR={m['false_positive_rate']:.2f}, top_k={m['top_k_case_ids']}"
        )


if __name__ == "__main__":
    main()
