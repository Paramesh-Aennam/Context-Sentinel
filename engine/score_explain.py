"""Static rules baseline, IsolationForest, LightGBM fusion, and SHAP explanation engine.

Non-negotiable boundaries:
- Ground-truth columns (scenario_tag, is_planted_fraud, is_fraud_signal_gt) are NEVER read here.
- LightGBM models train strictly on an independent prior synthetic calibration cohort (seed=101)
  plus optional verified analyst disposition feedback during FDE tuning.
- Risk tiers: High >= 75, Medium 45..74.99, Low < 45 (configurable via ModelParams).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
import shap
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

BEHAVIOR_FEATURE_COLS = [
    "max_amount_zscore",
    "mean_amount_zscore",
    "max_velocity_24h",
    "max_outbound_24h",
    "new_device_count_48h",
    "new_ip_count_48h",
    "new_counterparty_count_48h",
    "vpn_event_count_48h",
    "unannounced_foreign_tx_count_48h",
    "has_active_travel_notice",
    "new_device_before_transfer",
    "password_reset_before_transfer",
    "emulator_event_count_48h",
]

GRAPH_FEATURE_COLS = [
    "shared_device_account_count",
    "shared_ip_account_count",
    "shared_counterparty_account_count",
    "connected_component_customer_count",
    "flagged_proximity_score",
    "flagged_neighbor_count",
    "graph_node_degree",
]

FEATURE_METADATA: dict[str, tuple[str, str]] = {
    "max_amount_zscore": ("Peak spend deviation vs. Median+MAD baseline", "behavioral"),
    "mean_amount_zscore": ("Mean 48h spend z-score vs. personal baseline", "behavioral"),
    "max_velocity_24h": ("Rolling 24h outbound transaction velocity", "behavioral"),
    "max_outbound_24h": ("Rolling 24h outbound transfer volume (INR)", "behavioral"),
    "new_device_count_48h": ("Unseen devices observed in 48h window", "behavioral"),
    "new_ip_count_48h": ("Unseen IP addresses observed in 48h window", "behavioral"),
    "new_counterparty_count_48h": ("New beneficiary/merchant counterparties", "behavioral"),
    "vpn_event_count_48h": ("VPN or datacenter anonymizer sessions", "behavioral"),
    "unannounced_foreign_tx_count_48h": ("Foreign transactions without prior travel notice", "behavioral"),
    "has_active_travel_notice": ("Verified prior travel notice reduces foreign risk", "contextual"),
    "new_device_before_transfer": ("New device login/registration immediately before transfer", "behavioral"),
    "password_reset_before_transfer": ("Password reset immediately prior to transfer burst", "behavioral"),
    "emulator_event_count_48h": ("Headless/emulator fingerprint events", "behavioral"),
    "isolation_score": ("Unsupervised IsolationForest behavioral anomaly score", "ml_anomaly"),
    "shared_device_account_count": ("Accounts sharing a non-hub device fingerprint", "graph"),
    "shared_ip_account_count": ("Accounts sharing a non-hub IP endpoint", "graph"),
    "shared_counterparty_account_count": ("Accounts funneling to shared non-hub counterparty", "graph"),
    "connected_component_customer_count": ("Connected peer accounts after super-node pruning", "graph"),
    "flagged_proximity_score": ("Inverse graph hops to watchlist/flagged entity", "graph"),
    "flagged_neighbor_count": ("Watchlist entities within 3 graph hops", "graph"),
    "graph_node_degree": ("Filtered entity graph degree", "graph"),
}


@dataclass
class ModelParams:
    high_threshold: float = 75.0
    medium_threshold: float = 45.0
    behavior_lgb_weight: float = 0.16
    graph_lgb_weight: float = 0.72
    isolation_weight: float = 0.12
    super_node_degree_limit: int = 15

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_static_rule_score(features: dict[str, Any]) -> float:
    """Traditional static rule baseline ignoring personal baselines, travel notices, and graph rings."""
    score = 0.0
    if float(features.get("max_amount_48h", 0.0)) >= 50000.0:
        score += 45.0
    if float(features.get("max_outbound_24h", 0.0)) >= 80000.0:
        score += 25.0
    if int(features.get("foreign_tx_count_48h", 0)) > 0:
        score += 35.0
    if int(features.get("password_reset_before_transfer", 0)) > 0:
        score += 20.0
    return round(min(100.0, score), 2)


def assign_risk_tier(score: float, params: ModelParams) -> str:
    """Map calibrated [0, 100] score to High / Medium / Low tier."""
    if score >= params.high_threshold:
        return "High"
    if score >= params.medium_threshold:
        return "Medium"
    return "Low"


def _build_prior_training_corpus(
    seed: int = 101,
    feedback_rows: list[dict[str, Any]] | None = None,
) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Generate an independent synthetic training corpus (disjoint from evaluation customers)."""
    rng = np.random.default_rng(seed)
    rows: list[dict[str, float]] = []
    labels: list[int] = []
    weights: list[float] = []

    def add_sample(sample: dict[str, float], y: int, w: float = 1.0) -> None:
        rows.append(sample)
        labels.append(y)
        weights.append(w)

    # 1. Normal domestic baselines (220 samples)
    for _ in range(220):
        add_sample(
            {
                "max_amount_zscore": float(np.clip(rng.normal(0.9, 0.7), 0.0, 3.0)),
                "mean_amount_zscore": float(np.clip(rng.normal(0.4, 0.35), 0.0, 1.8)),
                "max_velocity_24h": float(rng.integers(1, 4)),
                "max_outbound_24h": float(rng.uniform(800, 18000)),
                "new_device_count_48h": 0.0,
                "new_ip_count_48h": float(rng.choice([0.0, 1.0], p=[0.85, 0.15])),
                "new_counterparty_count_48h": float(rng.choice([0.0, 1.0], p=[0.7, 0.3])),
                "vpn_event_count_48h": 0.0,
                "unannounced_foreign_tx_count_48h": 0.0,
                "has_active_travel_notice": 0.0,
                "new_device_before_transfer": 0.0,
                "password_reset_before_transfer": 0.0,
                "emulator_event_count_48h": 0.0,
                "isolation_score": float(rng.uniform(5.0, 32.0)),
                "shared_device_account_count": 1.0,
                "shared_ip_account_count": 1.0,
                "shared_counterparty_account_count": 1.0,
                "connected_component_customer_count": 1.0,
                "flagged_proximity_score": 0.0,
                "flagged_neighbor_count": 0.0,
                "graph_node_degree": float(rng.integers(3, 8)),
            },
            y=0,
        )

    # 2. Benign travel lookalikes, high-spend SMEs, benign phone upgrades & incidental 3-hop links (200 samples)
    for idx in range(200):
        kind = idx % 4
        is_travel = kind == 0
        is_phone_upgrade = kind == 1
        is_incidental_link = kind == 3
        add_sample(
            {
                "max_amount_zscore": float(rng.uniform(5.0, 18.0) if is_phone_upgrade else np.clip(rng.normal(2.6, 1.5), 0.3, 10.0)),
                "mean_amount_zscore": float(rng.uniform(3.5, 11.0) if is_phone_upgrade else np.clip(rng.normal(1.7, 1.0), 0.2, 6.0)),
                "max_velocity_24h": float(rng.integers(3, 6) if is_phone_upgrade else rng.integers(1, 5)),
                "max_outbound_24h": float(rng.uniform(35000, 85000) if is_phone_upgrade else rng.uniform(35000, 140000)),
                "new_device_count_48h": 1.0 if is_phone_upgrade else 0.0,
                "new_ip_count_48h": float(rng.integers(1, 3)) if (is_travel or is_phone_upgrade) else 0.0,
                "new_counterparty_count_48h": float(rng.integers(0, 3)),
                "vpn_event_count_48h": 0.0,
                "unannounced_foreign_tx_count_48h": 0.0,
                "has_active_travel_notice": 1.0 if is_travel else 0.0,
                "new_device_before_transfer": 1.0 if is_phone_upgrade else 0.0,
                "password_reset_before_transfer": 0.0,
                "emulator_event_count_48h": 0.0,
                "isolation_score": float(rng.uniform(38.0, 68.0) if is_phone_upgrade else rng.uniform(18.0, 52.0)),
                "shared_device_account_count": 1.0,
                "shared_ip_account_count": 1.0,
                "shared_counterparty_account_count": float(rng.choice([1.0, 2.0, 3.0])) if (is_incidental_link or is_travel) else 1.0,
                "connected_component_customer_count": float(rng.choice([1.0, 2.0, 3.0])) if (is_incidental_link or is_travel) else 1.0,
                "flagged_proximity_score": 0.3333 if is_incidental_link else 0.0,
                "flagged_neighbor_count": 1.0 if is_incidental_link else 0.0,
                "graph_node_degree": float(rng.integers(4, 9)),
            },
            y=0,
        )

    # 3. ATO International Burst patterns (70 samples; some zero-day without prior watchlist link)
    for idx in range(70):
        has_watchlist = idx % 3 != 0
        add_sample(
            {
                "max_amount_zscore": float(rng.uniform(14.0, 65.0)),
                "mean_amount_zscore": float(rng.uniform(8.0, 30.0)),
                "max_velocity_24h": float(rng.integers(4, 8)),
                "max_outbound_24h": float(rng.uniform(110000, 280000)),
                "new_device_count_48h": 1.0,
                "new_ip_count_48h": 1.0,
                "new_counterparty_count_48h": float(rng.integers(2, 5)),
                "vpn_event_count_48h": float(rng.integers(3, 8)),
                "unannounced_foreign_tx_count_48h": float(rng.integers(3, 8)),
                "has_active_travel_notice": 0.0,
                "new_device_before_transfer": 1.0,
                "password_reset_before_transfer": 1.0,
                "emulator_event_count_48h": float(rng.integers(2, 7)),
                "isolation_score": float(rng.uniform(72.0, 100.0)),
                "shared_device_account_count": 1.0,
                "shared_ip_account_count": 1.0,
                "shared_counterparty_account_count": 1.0,
                "connected_component_customer_count": 1.0,
                "flagged_proximity_score": float(rng.choice([0.5, 1.0])) if has_watchlist else 0.0,
                "flagged_neighbor_count": float(rng.integers(1, 3)) if has_watchlist else 0.0,
                "graph_node_degree": float(rng.integers(5, 10)),
            },
            y=1,
        )

    # 4. Shared-device / mule ring structuring patterns (120 samples; includes zero-day rings without prior watchlist)
    for idx in range(120):
        has_watchlist = idx % 3 != 0
        add_sample(
            {
                "max_amount_zscore": float(rng.uniform(6.0, 25.0)),
                "mean_amount_zscore": float(rng.uniform(4.0, 14.0)),
                "max_velocity_24h": float(rng.integers(3, 6)),
                "max_outbound_24h": float(rng.uniform(45000, 90000)),
                "new_device_count_48h": 1.0,
                "new_ip_count_48h": 1.0,
                "new_counterparty_count_48h": float(rng.integers(1, 3)),
                "vpn_event_count_48h": 0.0,
                "unannounced_foreign_tx_count_48h": 0.0,
                "has_active_travel_notice": 0.0,
                "new_device_before_transfer": 1.0,
                "password_reset_before_transfer": 0.0,
                "emulator_event_count_48h": 0.0,
                "isolation_score": float(rng.uniform(40.0, 82.0)),
                "shared_device_account_count": float(rng.integers(2, 6)),
                "shared_ip_account_count": float(rng.integers(2, 6)),
                "shared_counterparty_account_count": float(rng.integers(2, 6)),
                "connected_component_customer_count": float(rng.integers(2, 6)),
                "flagged_proximity_score": float(rng.choice([0.3333, 0.5, 1.0])) if has_watchlist else 0.0,
                "flagged_neighbor_count": float(rng.integers(1, 3)) if has_watchlist else 0.0,
                "graph_node_degree": float(rng.integers(5, 10)),
            },
            y=1,
        )

    # 5. Optional FDE human feedback samples (from analyst Confirm / Dismiss dispositions)
    if feedback_rows:
        for fb in feedback_rows:
            sample = {
                col: float(fb["features"].get(col, 0.0))
                for col in BEHAVIOR_FEATURE_COLS + ["isolation_score"] + GRAPH_FEATURE_COLS
            }
            add_sample(sample, y=int(fb["label"]), w=5.0)

    df = pd.DataFrame(rows)
    return df, np.array(labels, dtype=int), np.array(weights, dtype=float)


def _compute_isolation_scores(feature_rows: list[dict[str, Any]], seed: int = 42) -> np.ndarray:
    """Fit unsupervised IsolationForest on behavioral features and scale anomaly to [0, 100]."""
    df_beh = pd.DataFrame([{c: float(r.get(c, 0.0)) for c in BEHAVIOR_FEATURE_COLS} for r in feature_rows])
    scaler = StandardScaler()
    x_scaled = scaler.fit_transform(df_beh.values)

    iso = IsolationForest(n_estimators=150, contamination=0.16, random_state=seed)
    iso.fit(x_scaled)
    # decision_function: negative = anomalous, positive = normal
    raw_dec = -iso.decision_function(x_scaled)
    lo, hi = float(np.min(raw_dec)), float(np.max(raw_dec))
    if hi - lo < 1e-9:
        return np.full(len(feature_rows), 25.0)
    scaled = 100.0 * (raw_dec - lo) / (hi - lo)
    return np.round(np.clip(scaled, 0.0, 100.0), 2)


def _extract_shap_top_reasons(
    shap_row: np.ndarray,
    feature_names: list[str],
    feature_values: dict[str, Any],
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Build sorted SHAP top reason codes for one case."""
    items: list[dict[str, Any]] = []
    for fname, contrib in zip(feature_names, shap_row):
        label, category = FEATURE_METADATA.get(fname, (fname, "derived"))
        val = feature_values.get(fname, 0.0)
        items.append(
            {
                "code": fname.upper(),
                "feature": fname,
                "label": label,
                "contribution": round(float(contrib), 4),
                "value": round(float(val), 4) if isinstance(val, (int, float)) else val,
                "category": category,
            }
        )

    # Sort primarily by positive risk contribution, padding with top absolute contributors up to top_k
    positives = sorted([it for it in items if it["contribution"] > 0.01], key=lambda it: it["contribution"], reverse=True)
    if len(positives) >= top_k:
        return positives[:top_k]
    used = {it["code"] for it in positives}
    remainder = sorted(
        [it for it in items if it["code"] not in used],
        key=lambda it: abs(it["contribution"]),
        reverse=True,
    )
    return (positives + remainder)[:top_k]


def score_and_explain_cases(
    case_inputs: dict[str, dict[str, Any]],
    params: ModelParams | None = None,
    feedback_rows: list[dict[str, Any]] | None = None,
    seed: int = 42,
) -> dict[str, dict[str, Any]]:
    """Score all cases with Static Rules, Behavior-Only, Behavior+Graph LightGBM, and SHAP."""
    params = params or ModelParams()
    cids = sorted(case_inputs.keys())
    raw_feature_rows = [case_inputs[cid]["features"] for cid in cids]

    # 1. Unsupervised IsolationForest behavioral anomaly score
    iso_scores = _compute_isolation_scores(raw_feature_rows, seed=seed)
    for idx, cid in enumerate(cids):
        case_inputs[cid]["features"]["isolation_score"] = float(iso_scores[idx])

    # 2. Train independent prior LightGBM models (Behavior-Only vs Behavior+Graph)
    train_df, train_y, train_w = _build_prior_training_corpus(seed=101, feedback_rows=feedback_rows)

    beh_cols = BEHAVIOR_FEATURE_COLS + ["isolation_score"]
    full_cols = beh_cols + GRAPH_FEATURE_COLS

    beh_model = lgb.LGBMClassifier(
        n_estimators=90,
        max_depth=4,
        num_leaves=12,
        learning_rate=0.06,
        min_child_samples=8,
        colsample_bytree=0.55,
        subsample=0.85,
        subsample_freq=1,
        random_state=seed,
        verbose=-1,
    )
    beh_model.fit(train_df[beh_cols], train_y, sample_weight=train_w)

    full_model = lgb.LGBMClassifier(
        n_estimators=120,
        max_depth=4,
        num_leaves=14,
        learning_rate=0.06,
        min_child_samples=8,
        colsample_bytree=0.50,
        subsample=0.85,
        subsample_freq=1,
        random_state=seed,
        verbose=-1,
    )
    full_model.fit(train_df[full_cols], train_y, sample_weight=train_w)

    # 3. Predict on evaluation cases
    eval_df = pd.DataFrame(
        [{col: float(case_inputs[cid]["features"].get(col, 0.0)) for col in full_cols} for cid in cids]
    )
    beh_probs = beh_model.predict_proba(eval_df[beh_cols])[:, 1]
    full_probs = full_model.predict_proba(eval_df[full_cols])[:, 1]

    # 4. Compute exact TreeExplainer SHAP values on the Behavior + Graph LightGBM model
    explainer = shap.TreeExplainer(full_model)
    shap_raw = explainer.shap_values(eval_df[full_cols])
    if isinstance(shap_raw, list):
        shap_matrix = np.asarray(shap_raw[1])
    elif isinstance(shap_raw, np.ndarray) and shap_raw.ndim == 3:
        shap_matrix = shap_raw[:, :, 1]
    else:
        shap_matrix = np.asarray(shap_raw)

    scored_cases: dict[str, dict[str, Any]] = {}
    for idx, cid in enumerate(cids):
        feats = case_inputs[cid]["features"]
        rule_score = compute_static_rule_score(feats)
        iso_score = float(feats["isolation_score"])

        # Behavior-Only calibrated score (blends Behavior LightGBM + IsolationForest)
        beh_ml_score = float(beh_probs[idx]) * 100.0
        behavior_score = round(
            float(np.clip(0.82 * beh_ml_score + 0.18 * iso_score, 0.0, 100.0)),
            2,
        )

        # Graph structural signal score for transparency & ablation fusion
        raw_graph_signal = (
            min(40.0, max(0, int(feats.get("shared_device_account_count", 1)) - 1) * 18.0)
            + min(25.0, max(0, int(feats.get("shared_ip_account_count", 1)) - 1) * 12.5)
            + min(40.0, float(feats.get("flagged_proximity_score", 0.0)) * 60.0)
        )
        graph_score = round(float(np.clip(raw_graph_signal, 0.0, 100.0)), 2)

        # Behavior + Graph final calibrated risk score [0, 100]
        full_ml_score = float(full_probs[idx]) * 100.0
        # Contextual travel dampening: verified travel notice + familiar device + zero graph links
        travel_dampener = (
            0.65
            if (
                int(feats.get("has_active_travel_notice", 0)) == 1
                and int(feats.get("new_device_before_transfer", 0)) == 0
                and graph_score < 5.0
            )
            else 1.0
        )

        fused_score = (
            params.graph_lgb_weight * full_ml_score
            + params.behavior_lgb_weight * beh_ml_score
            + params.isolation_weight * iso_score
        ) * travel_dampener
        risk_score = round(float(np.clip(fused_score, 0.0, 100.0)), 2)
        risk_tier = assign_risk_tier(risk_score, params)

        top_reasons = _extract_shap_top_reasons(
            shap_matrix[idx],
            full_cols,
            feats,
            top_k=5,
        )

        scored_cases[cid] = {
            "customer_id": cid,
            "case_id": f"CASE_{cid.split('_')[1]}",
            "rule_score": rule_score,
            "behavior_score": behavior_score,
            "graph_score": graph_score,
            "isolation_score": round(iso_score, 2),
            "risk_score": risk_score,
            "risk_tier": risk_tier,
            "top_reasons": top_reasons,
        }

    return scored_cases
