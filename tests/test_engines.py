"""Unit tests for point-in-time behavioral hygiene, super-node filtering, ML/ablation, and copilot."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from engine.behavior_features import (
    aggregate_48h_case_features,
    compute_point_in_time_event_features,
)
from engine.copilot_summary import generate_case_copilot_summary
from engine.evaluate_ablation import evaluate_ablation
from engine.graph_features import compute_graph_features_and_subgraphs
from engine.score_explain import score_and_explain_cases


def _index_dataset(dataset: dict):
    customers = {c["customer_id"]: c for c in dataset["customers"]}
    customers_clean = {
        cid: {k: v for k, v in c.items() if k not in {"scenario_tag", "is_planted_fraud"}}
        for cid, c in customers.items()
    }
    accounts_by_cust = {a["customer_id"]: a for a in dataset["accounts"]}
    devices_by_id = {d["device_id"]: d for d in dataset["devices"]}
    ips_by_id = {ip["ip_id"]: ip for ip in dataset["ips"]}
    cps_by_id = {cp["counterparty_id"]: cp for cp in dataset["counterparties"]}
    return customers, customers_clean, accounts_by_cust, devices_by_id, ips_by_id, cps_by_id


def test_point_in_time_zero_lookahead_bias(synthetic_dataset: dict) -> None:
    """Appending future events after cutoff t must NEVER alter features computed at <= t."""
    _, customers_clean, _, devices_by_id, ips_by_id, _ = _index_dataset(synthetic_dataset)
    events = synthetic_dataset["events"]

    # Choose a midpoint timestamp prior to the 48h ATO burst
    cutoff = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
    baseline_only = [
        e for e in events if datetime.fromisoformat(e["event_time"]) <= cutoff
    ]

    # Inject a massive future spike 2 hours AFTER cutoff
    future_spike = dict(baseline_only[-1])
    future_spike["event_id"] = "EVT_FUTURE_999999"
    future_spike["customer_id"] = "CUST_0001"
    future_spike["account_id"] = "ACCT_0001"
    future_spike["event_type"] = "transfer_out"
    future_spike["amount"] = 999999.0
    future_spike["event_time"] = (cutoff + timedelta(hours=2)).isoformat()
    future_spike["observed_at"] = (cutoff + timedelta(hours=2)).isoformat()

    feat_before = compute_point_in_time_event_features(
        customers_clean, baseline_only, devices_by_id=devices_by_id, ips_by_id=ips_by_id
    )
    feat_with_future = compute_point_in_time_event_features(
        customers_clean,
        baseline_only + [future_spike],
        devices_by_id=devices_by_id,
        ips_by_id=ips_by_id,
    )

    assert len(feat_with_future) == len(feat_before) + 1
    for a, b in zip(feat_before, feat_with_future[: len(feat_before)]):
        assert a["event_id"] == b["event_id"]
        assert a["pit_baseline_median"] == b["pit_baseline_median"]
        assert a["pit_baseline_mad"] == b["pit_baseline_mad"]
        assert a["pit_amount_zscore"] == b["pit_amount_zscore"]
        assert a["pit_rolling_24h_count"] == b["pit_rolling_24h_count"]
        assert a["pit_is_new_device"] == b["pit_is_new_device"]


def test_cold_start_segment_fallback_and_super_node_hygiene(synthetic_dataset: dict) -> None:
    """Verify cold-start <3 tx fallback and degree > 15 super-node pruning."""
    _, customers_clean, accounts_by_cust, devices_by_id, ips_by_id, cps_by_id = _index_dataset(synthetic_dataset)

    enriched = compute_point_in_time_event_features(
        customers_clean, synthetic_dataset["events"], devices_by_id=devices_by_id, ips_by_id=ips_by_id
    )
    beh_cases = aggregate_48h_case_features(customers_clean, enriched, cold_start_min_tx=3)

    # CUST_0021 has 2 prior transactions (< 3) -> segment fallback active
    assert beh_cases["CUST_0021"]["features"]["prior_tx_count_before_window"] == 2
    assert beh_cases["CUST_0021"]["features"]["used_cold_start_fallback"] == 1
    # CUST_0001 has >= 3 prior transactions -> personal Median+MAD active
    assert beh_cases["CUST_0001"]["features"]["used_cold_start_fallback"] == 0

    graph_cases = compute_graph_features_and_subgraphs(
        customers_clean,
        accounts_by_cust,
        devices_by_id,
        ips_by_id,
        cps_by_id,
        synthetic_dataset["flagged_entities"],
        synthetic_dataset["events"],
        super_node_degree_limit=15,
    )

    # Shared corporate IP & utility hubs (degree > 15) must be pruned
    cust1_filtered_ids = {h["id"] for h in graph_cases["CUST_0001"]["subgraph_json"]["filtered_super_nodes"]}
    assert "IP_CORP_NAT" in cust1_filtered_ids
    assert "CP_HUB_UTILITY" in cust1_filtered_ids
    assert graph_cases["CUST_0001"]["features"]["shared_ip_account_count"] == 1

    # Shared device ring (degree = 3 <= 15) must remain visible
    for ring_cid in ("CUST_0005", "CUST_0006", "CUST_0007"):
        assert graph_cases[ring_cid]["features"]["shared_device_account_count"] == 3
        assert graph_cases[ring_cid]["features"]["shared_ip_account_count"] == 3
        assert graph_cases[ring_cid]["features"]["hops_to_flagged"] <= 3


def test_ml_ablation_ranking_and_copilot_immutability(synthetic_dataset: dict) -> None:
    """Verify Behavior+Graph beats Static Rules, planted cases outrank travel lookalike, and copilot is read-only."""
    customers_eval, customers_clean, accounts_by_cust, devices_by_id, ips_by_id, cps_by_id = _index_dataset(
        synthetic_dataset
    )

    enriched = compute_point_in_time_event_features(
        customers_clean, synthetic_dataset["events"], devices_by_id=devices_by_id, ips_by_id=ips_by_id
    )
    beh_cases = aggregate_48h_case_features(customers_clean, enriched)
    graph_cases = compute_graph_features_and_subgraphs(
        customers_clean,
        accounts_by_cust,
        devices_by_id,
        ips_by_id,
        cps_by_id,
        synthetic_dataset["flagged_entities"],
        synthetic_dataset["events"],
        super_node_degree_limit=15,
    )

    combined = {
        cid: {"customer_id": cid, "features": {**beh_cases[cid]["features"], **graph_cases[cid]["features"]}}
        for cid in customers_clean
    }
    scored = score_and_explain_cases(combined)

    for cid, sc in scored.items():
        assert 0.0 <= sc["risk_score"] <= 100.0
        assert len(sc["top_reasons"]) >= 1

    travel_score = scored["CUST_0009"]["risk_score"]
    for fraud_cid in ("CUST_0002", "CUST_0005", "CUST_0006", "CUST_0007"):
        assert scored[fraud_cid]["risk_score"] > travel_score
        assert scored[fraud_cid]["risk_tier"] == "High"
    assert scored["CUST_0009"]["risk_tier"] == "Low"

    ablation = evaluate_ablation(scored, customers_eval, k=4, output_path=None)
    models = {m["model_name"]: m for m in ablation["models"]}
    assert models["Behavior + Graph"]["precision_at_k"] > models["Static Rules"]["precision_at_k"]
    assert models["Behavior + Graph"]["precision_at_k"] >= models["Behavior-Only"]["precision_at_k"]
    assert models["Behavior + Graph"]["precision_at_k"] == 1.0

    # Copilot read-only + deterministic check
    sc2 = scored["CUST_0002"]
    cop1 = generate_case_copilot_summary(
        case_id=sc2["case_id"],
        customer_id="CUST_0002",
        segment=customers_clean["CUST_0002"]["segment"],
        home_city=customers_clean["CUST_0002"]["home_city"],
        risk_score=sc2["risk_score"],
        risk_tier=sc2["risk_tier"],
        rule_score=sc2["rule_score"],
        behavior_score=sc2["behavior_score"],
        graph_score=sc2["graph_score"],
        isolation_score=sc2["isolation_score"],
        pattern_tags=beh_cases["CUST_0002"]["pattern_tags"],
        top_reasons=sc2["top_reasons"],
        feature_vector=combined["CUST_0002"]["features"],
        timeline=[],
        subgraph=graph_cases["CUST_0002"]["subgraph_json"],
    )
    cop2 = generate_case_copilot_summary(
        case_id=sc2["case_id"],
        customer_id="CUST_0002",
        segment=customers_clean["CUST_0002"]["segment"],
        home_city=customers_clean["CUST_0002"]["home_city"],
        risk_score=sc2["risk_score"],
        risk_tier=sc2["risk_tier"],
        rule_score=sc2["rule_score"],
        behavior_score=sc2["behavior_score"],
        graph_score=sc2["graph_score"],
        isolation_score=sc2["isolation_score"],
        pattern_tags=beh_cases["CUST_0002"]["pattern_tags"],
        top_reasons=sc2["top_reasons"],
        feature_vector=combined["CUST_0002"]["features"],
        timeline=[],
        subgraph=graph_cases["CUST_0002"]["subgraph_json"],
    )
    assert cop1["summary_text"] == cop2["summary_text"]
    assert cop1["scores_immutable_verified"] is True
    assert cop1["advisory_only"] is True
    assert len(cop1["citations"]) >= 1
