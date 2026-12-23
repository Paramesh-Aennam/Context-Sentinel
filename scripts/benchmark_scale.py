"""Large-scale noisy stress benchmark (500 customers, 17,000+ events) for Context Sentinel.

Runs completely in-memory against the core behavioral, NetworkX graph, and LightGBM/SHAP engines
without mutating the 25-customer live demo database. Writes reproducible metrics (Precision@20,
Recall, FPR, PR-AUC, ROC-AUC) to outputs/scale_benchmark.json.
"""

from __future__ import annotations

import json
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sklearn.metrics import average_precision_score, roc_auc_score

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from data.generate_data import SEGMENT_CONFIG, SEGMENTS
from engine.behavior_features import (
    aggregate_48h_case_features,
    compute_point_in_time_event_features,
)
from engine.evaluate_ablation import evaluate_ablation
from engine.graph_features import compute_graph_features_and_subgraphs
from engine.score_explain import score_and_explain_cases

SCALE_OUTPUT_PATH = BASE_DIR / "outputs" / "scale_benchmark.json"

SIM_START = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
CASE_WINDOW_START = datetime(2026, 12, 13, 0, 0, 0, tzinfo=timezone.utc)


def generate_scale_cohort(n_customers: int = 500, seed: int = 777) -> dict[str, Any]:
    """Generate a 500-customer noisy stress cohort with realistic ambiguous overlap."""
    rng = random.Random(seed)
    customers_clean: dict[str, dict[str, Any]] = {}
    customers_eval: dict[str, dict[str, Any]] = {}
    accounts_by_cust: dict[str, dict[str, Any]] = {}
    devices_by_id: dict[str, dict[str, Any]] = {}
    ips_by_id: dict[str, dict[str, Any]] = {}
    cps_by_id: dict[str, dict[str, Any]] = {}
    flagged_entities: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    # Regular merchants & 6 benign super-node hubs (each touched by > 15 customers)
    merchants = [f"CP_MERCH_{m:02d}" for m in range(1, 16)]
    for m_id in merchants:
        cps_by_id[m_id] = {
            "counterparty_id": m_id,
            "name": f"Merchant {m_id}",
            "counterparty_type": "merchant",
            "country_code": "IN",
        }
    hubs = [f"CP_HUB_{h:02d}" for h in range(1, 7)]
    for h_id in hubs:
        cps_by_id[h_id] = {
            "counterparty_id": h_id,
            "name": f"National Hub {h_id}",
            "counterparty_type": "utility_hub",
            "country_code": "IN",
        }
    corp_ips = [f"IP_CORP_HUB_{k:02d}" for k in range(1, 5)]
    for cip in corp_ips:
        ips_by_id[cip] = {
            "ip_id": cip,
            "country_code": "IN",
            "city": "Bengaluru",
            "is_vpn": False,
            "is_datacenter": False,
        }

    # Special scenario entities
    cps_by_id["CP_UK_TRAVEL"] = {"counterparty_id": "CP_UK_TRAVEL", "name": "London Hotel", "counterparty_type": "merchant", "country_code": "GB"}
    ips_by_id["IP_UK_ROAM"] = {"ip_id": "IP_UK_ROAM", "country_code": "GB", "city": "London", "is_vpn": False, "is_datacenter": False}
    ips_by_id["IP_VPN_BAD"] = {"ip_id": "IP_VPN_BAD", "country_code": "SG", "city": "Singapore", "is_vpn": True, "is_datacenter": True}
    devices_by_id["DEV_EMU_BAD"] = {"device_id": "DEV_EMU_BAD", "os_type": "Web-Chrome", "device_model": "Emulator", "is_emulator": True}
    cps_by_id["CP_CRYPTO_BAD"] = {"counterparty_id": "CP_CRYPTO_BAD", "name": "Offshore Crypto", "counterparty_type": "crypto_exchange", "country_code": "SG"}
    cps_by_id["CP_ATO_CLEAN"] = {"counterparty_id": "CP_ATO_CLEAN", "name": "Unlisted Intl Remit", "counterparty_type": "intl_remittance", "country_code": "SG"}

    flagged_entities.append({"flagged_id": "FLG_S1", "entity_type": "counterparty", "entity_id": "CP_CRYPTO_BAD", "flag_reason": "Watchlist crypto", "severity": "critical"})
    flagged_entities.append({"flagged_id": "FLG_S2", "entity_type": "ip", "entity_id": "IP_VPN_BAD", "flag_reason": "Exit node", "severity": "high"})

    # 4 distinct mule rings of 3 customers each = 12 ring fraud accounts (indexes 11..22)
    for ring_idx in range(4):
        dev_r = f"DEV_RING_SCALE_{ring_idx}"
        ip_r = f"IP_RING_SCALE_{ring_idx}"
        cp_r = f"CP_RING_SCALE_{ring_idx}"
        devices_by_id[dev_r] = {"device_id": dev_r, "os_type": "Android", "device_model": "Redmi", "is_emulator": False}
        ips_by_id[ip_r] = {"ip_id": ip_r, "country_code": "IN", "city": "Delhi", "is_vpn": False, "is_datacenter": False}
        cps_by_id[cp_r] = {"counterparty_id": cp_r, "name": f"Mule Hub {ring_idx}", "counterparty_type": "p2p_beneficiary", "country_code": "IN"}
        if ring_idx < 3:
            flagged_entities.append({"flagged_id": f"FLG_R_{ring_idx}", "entity_type": "counterparty", "entity_id": cp_r, "flag_reason": "Confirmed mule hub", "severity": "high"})

    evt_seq = 0

    def push_evt(cid: str, aid: str, dev: str | None, ip: str | None, cp: str | None, etype: str, amt: float, chan: str, cc: str, vpn: bool, dt: datetime) -> None:
        nonlocal evt_seq
        evt_seq += 1
        events.append({
            "event_id": f"EVT_SC_{evt_seq:06d}",
            "customer_id": cid,
            "account_id": aid,
            "device_id": dev,
            "ip_id": ip,
            "counterparty_id": cp,
            "event_type": etype,
            "amount": round(float(amt), 2),
            "currency": "INR",
            "channel": chan,
            "country_code": cc,
            "city": "Mumbai" if cc == "IN" else "Foreign",
            "is_vpn": vpn,
            "event_time": dt,
            "observed_at": dt + timedelta(seconds=15),
        })

    # Assign scenario cohorts across 500 customers:
    # 1..10: 10 ATO bursts (some without watchlist hits)
    # 11..22: 12 Shared-device mule ring accounts (4 rings x 3)
    # 23..25: 3 Stealth low-velocity mule accounts (borderline / ambiguous!)
    # 26..50: 25 Travelers (20 w/ travel_notice, 5 forgot travel_notice -> realistic FP ambiguity!)
    # 51..70: 20 Benign personal phone upgrades
    # 71..100: 30 High-spend SMEs
    # 101..115: 15 Cold-start accounts (<3 prior tx)
    # 116..500: 385 normal baseline customers

    for i in range(1, n_customers + 1):
        cid = f"CUST_{i:04d}"
        aid = f"ACCT_S_{i:04d}"
        home_dev = f"DEV_S_{i:04d}"
        home_ip = f"IP_S_{i:04d}"
        is_fraud = i <= 25
        segment = "sme_merchant" if 71 <= i <= 100 else ("affluent_professional" if 26 <= i <= 50 else SEGMENTS[i % len(SEGMENTS)])
        seg_cfg = SEGMENT_CONFIG[segment]

        customers_clean[cid] = {"customer_id": cid, "full_name": f"User {i}", "segment": segment, "home_country": "IN", "home_city": "Mumbai"}
        customers_eval[cid] = {**customers_clean[cid], "is_planted_fraud": is_fraud}
        accounts_by_cust[cid] = {"account_id": aid, "customer_id": cid, "account_number_masked": f"XXXX-XXXX-{i:04d}", "account_type": "savings"}
        devices_by_id[home_dev] = {"device_id": home_dev, "os_type": "Android", "device_model": "Phone", "is_emulator": False}
        ips_by_id[home_ip] = {"ip_id": home_ip, "country_code": "IN", "city": "Mumbai", "is_vpn": False, "is_datacenter": False}

        # Historical Days 1-12
        if 101 <= i <= 115:
            # Cold-start: 1 or 2 historical tx
            for k in range(rng.choice([1, 2])):
                push_evt(cid, aid, home_dev, home_ip, rng.choice(merchants), "card_purchase", rng.uniform(500, 1800), "card", "IN", False, SIM_START + timedelta(days=9 + k, hours=12))
            push_evt(cid, aid, home_dev, home_ip, rng.choice(merchants), "card_purchase", rng.uniform(600, 2200), "card", "IN", False, CASE_WINDOW_START + timedelta(hours=18))
            continue

        n_hist = 30
        for idx in range(n_hist):
            dt = SIM_START + timedelta(days=(idx * 11.8) / n_hist, hours=rng.randint(8, 20), minutes=rng.randint(0, 59))
            if idx % 8 == 0:
                ip_use = corp_ips[i % len(corp_ips)] if i > 25 and idx == 8 else home_ip
                push_evt(cid, aid, home_dev, ip_use, None, "login", 0.0, "mobile_app", "IN", False, dt)
            elif idx == 4:
                push_evt(cid, aid, home_dev, home_ip, hubs[i % len(hubs)], "transfer_out", rng.uniform(500, 2500), "upi", "IN", False, dt)
            else:
                cp = rng.choice(merchants)
                amt = max(250.0, rng.gauss(seg_cfg["median"], seg_cfg["spread"] * 0.55))
                if i <= 25:
                    amt = rng.uniform(1200.0, 4500.0)
                push_evt(cid, aid, home_dev, home_ip, cp, "card_purchase", amt, "card", "IN", False, dt)

        # 48h Window Days 13-14
        if 1 <= i <= 10:
            # ATO burst
            t0 = CASE_WINDOW_START + timedelta(hours=14 + (i % 8))
            dest = "CP_CRYPTO_BAD" if i % 2 == 0 else "CP_ATO_CLEAN"
            vpn_ip = "IP_VPN_BAD" if i <= 7 else home_ip
            push_evt(cid, aid, "DEV_EMU_BAD", vpn_ip, None, "login", 0.0, "web", "SG", i <= 7, t0)
            push_evt(cid, aid, "DEV_EMU_BAD", vpn_ip, None, "password_reset", 0.0, "web", "SG", i <= 7, t0 + timedelta(minutes=3))
            for b in range(3):
                push_evt(cid, aid, "DEV_EMU_BAD", vpn_ip, dest, "transfer_out", rng.uniform(35000, 75000), "wire", "SG", i <= 7, t0 + timedelta(minutes=10 + b * 12))
        elif 11 <= i <= 22:
            ring_idx = (i - 11) // 3
            t0 = CASE_WINDOW_START + timedelta(hours=10 + (i % 12))
            dev_r = f"DEV_RING_SCALE_{ring_idx}"
            ip_r = f"IP_RING_SCALE_{ring_idx}"
            cp_r = f"CP_RING_SCALE_{ring_idx}"
            push_evt(cid, aid, dev_r, ip_r, None, "login", 0.0, "mobile_app", "IN", False, t0)
            push_evt(cid, aid, dev_r, ip_r, None, "device_register", 0.0, "mobile_app", "IN", False, t0 + timedelta(minutes=4))
            for b in range(3):
                push_evt(cid, aid, dev_r, ip_r, cp_r, "transfer_out", rng.uniform(14000, 26000), "upi", "IN", False, t0 + timedelta(minutes=14 + b * 15))
        elif 23 <= i <= 25:
            # Stealth/borderline low-velocity fraud (intentional hard cases!)
            t0 = CASE_WINDOW_START + timedelta(hours=16)
            push_evt(cid, aid, f"DEV_STEALTH_{i}", home_ip, None, "login", 0.0, "mobile_app", "IN", False, t0)
            devices_by_id[f"DEV_STEALTH_{i}"] = {"device_id": f"DEV_STEALTH_{i}", "os_type": "Android", "device_model": "Unknown", "is_emulator": False}
            push_evt(cid, aid, f"DEV_STEALTH_{i}", home_ip, "CP_ATO_CLEAN", "transfer_out", rng.uniform(18000, 28000), "upi", "IN", False, t0 + timedelta(minutes=25))
        elif 26 <= i <= 50:
            # Travelers: 20 filed travel_notice, 5 forgot!
            if i <= 45:
                push_evt(cid, aid, home_dev, home_ip, None, "travel_notice", 0.0, "mobile_app", "GB", False, CASE_WINDOW_START - timedelta(hours=6))
            push_evt(cid, aid, home_dev, "IP_UK_ROAM", None, "login", 0.0, "mobile_app", "GB", False, CASE_WINDOW_START + timedelta(hours=10))
            push_evt(cid, aid, home_dev, "IP_UK_ROAM", "CP_UK_TRAVEL", "card_purchase", rng.uniform(35000, 62000), "card", "GB", False, CASE_WINDOW_START + timedelta(hours=14))
        elif 51 <= i <= 70:
            # Benign personal phone upgrade
            nd = f"DEV_UPG_{i}"
            ni = f"IP_UPG_{i}"
            devices_by_id[nd] = {"device_id": nd, "os_type": "iOS", "device_model": "iPhone 16", "is_emulator": False}
            ips_by_id[ni] = {"ip_id": ni, "country_code": "IN", "city": "Mumbai", "is_vpn": False, "is_datacenter": False}
            t0 = CASE_WINDOW_START + timedelta(hours=12)
            push_evt(cid, aid, nd, ni, None, "login", 0.0, "mobile_app", "IN", False, t0)
            push_evt(cid, aid, nd, ni, None, "device_register", 0.0, "mobile_app", "IN", False, t0 + timedelta(minutes=5))
            push_evt(cid, aid, nd, ni, rng.choice(merchants), "transfer_out", rng.uniform(12000, 24000), "upi", "IN", False, t0 + timedelta(minutes=25))
            push_evt(cid, aid, nd, ni, rng.choice(merchants), "transfer_out", rng.uniform(10000, 19000), "upi", "IN", False, t0 + timedelta(minutes=45))
        else:
            # Normal 48h baseline + high-spend SMEs
            for w in range(4):
                amt = rng.uniform(52000, 82000) if (71 <= i <= 100 and w == 2) else max(300.0, rng.gauss(seg_cfg["median"], seg_cfg["spread"] * 0.45))
                push_evt(cid, aid, home_dev, home_ip, rng.choice(merchants), "card_purchase", amt, "card", "IN", False, CASE_WINDOW_START + timedelta(hours=5 + w * 9))

    return {
        "customers_clean": customers_clean,
        "customers_eval": customers_eval,
        "accounts_by_cust": accounts_by_cust,
        "devices_by_id": devices_by_id,
        "ips_by_id": ips_by_id,
        "cps_by_id": cps_by_id,
        "flagged_entities": flagged_entities,
        "events": events,
    }


def run_scale_benchmark(n_customers: int = 500, seed: int = 777) -> dict[str, Any]:
    """Execute full behavioral + graph + ML/SHAP ablation on 500 customers and write JSON."""
    t_start = time.perf_counter()
    cohort = generate_scale_cohort(n_customers=n_customers, seed=seed)

    enriched = compute_point_in_time_event_features(
        cohort["customers_clean"],
        cohort["events"],
        devices_by_id=cohort["devices_by_id"],
        ips_by_id=cohort["ips_by_id"],
    )
    beh_cases = aggregate_48h_case_features(cohort["customers_clean"], enriched)
    graph_cases = compute_graph_features_and_subgraphs(
        cohort["customers_clean"],
        cohort["accounts_by_cust"],
        cohort["devices_by_id"],
        cohort["ips_by_id"],
        cohort["cps_by_id"],
        cohort["flagged_entities"],
        cohort["events"],
        super_node_degree_limit=15,
    )
    combined = {
        cid: {"customer_id": cid, "features": {**beh_cases[cid]["features"], **graph_cases[cid]["features"]}}
        for cid in cohort["customers_clean"]
    }
    scored = score_and_explain_cases(combined, seed=seed)

    k_val = 20
    ablation = evaluate_ablation(scored, cohort["customers_eval"], k=k_val, output_path=None)

    y_true = [1 if cohort["customers_eval"][cid]["is_planted_fraud"] else 0 for cid in sorted(scored)]
    auc_by_model = {}
    for model_meta in ablation["models"]:
        skey = model_meta["score_key"]
        y_scores = [float(scored[cid][skey]) for cid in sorted(scored)]
        model_meta["pr_auc"] = round(float(average_precision_score(y_true, y_scores)), 4)
        model_meta["roc_auc"] = round(float(roc_auc_score(y_true, y_scores)), 4)
        auc_by_model[model_meta["model_name"]] = {
            "pr_auc": model_meta["pr_auc"],
            "roc_auc": model_meta["roc_auc"],
        }

    elapsed_sec = round(time.perf_counter() - t_start, 2)
    payload = {
        "seed": seed,
        "total_customers": len(scored),
        "total_events": len(cohort["events"]),
        "fraud_cases": sum(y_true),
        "benign_cases": len(y_true) - sum(y_true),
        "k": k_val,
        "runtime_seconds": elapsed_sec,
        "models": ablation["models"],
    }

    SCALE_OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCALE_OUTPUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    res = run_scale_benchmark(n_customers=500, seed=777)
    print(
        f"Scale Benchmark Complete ({res['total_customers']} customers, "
        f"{res['total_events']} events, {res['fraud_cases']} fraud) in {res['runtime_seconds']}s"
    )
    for m in res["models"]:
        print(
            f"  {m['model_name']}: P@{m['k']}={m['precision_at_k']:.2f}, "
            f"Recall={m['recall']:.2f}, FPR={m['false_positive_rate']:.4f}, "
            f"PR-AUC={m['pr_auc']:.4f}, ROC-AUC={m['roc_auc']:.4f}"
        )


if __name__ == "__main__":
    main()
