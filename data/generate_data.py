from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def generate_dataset(output_dir: Path, seed: int = 42) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    base_time = datetime(2026, 11, 1, 8, 0, 0, tzinfo=timezone.utc)

    regions = ["IN-TS-HYD", "IN-MH-MUM", "IN-KA-BLR", "IN-TN-CHN", "IN-DL-NCR"]
    intl_regions = ["SG-SIN", "AE-DXB", "GB-LHR"]
    os_families = ["Android", "iOS", "Web-Chrome"]

    # 1. Customers (25 customers: 20 normal + 5 planted scenario subjects)
    customers: list[dict[str, Any]] = []
    accounts: list[dict[str, Any]] = []
    devices: list[dict[str, Any]] = []
    ips: list[dict[str, Any]] = []
    counterparties: list[dict[str, Any]] = []

    for i in range(1, 26):
        cid = f"CUST_{i:04d}"
        home_reg = regions[i % len(regions)]
        segment = "commercial" if i % 7 == 0 else ("mass_affluent" if i % 4 == 0 else "retail")
        customers.append(
            {
                "customer_id": cid,
                "segment": segment,
                "home_region": home_reg,
                "masked_name": f"Customer #{i:04d}",
                "created_at": (base_time - timedelta(days=120 + i * 3)).isoformat(),
            }
        )
        accounts.append(
            {
                "account_id": f"ACCT_{i:04d}",
                "customer_id": cid,
                "account_type": "current" if segment == "commercial" else "savings",
                "currency": "INR",
                "status": "active",
            }
        )
        dev_id = f"DEV_{i:04d}"
        devices.append(
            {
                "device_id": dev_id,
                "os_family": os_families[i % len(os_families)],
                "first_seen_at": (base_time - timedelta(days=90)).isoformat(),
                "is_flagged": False,
            }
        )
        ip_id = f"IP_{i:04d}"
        ips.append(
            {
                "ip_id": ip_id,
                "region": home_reg,
                "asn_type": "residential" if i % 3 != 0 else "mobile",
                "is_flagged": False,
            }
        )

    # Counterparties: regular merchants + mule/flagged beneficiaries
    for m in range(1, 16):
        counterparties.append(
            {
                "counterparty_id": f"CP_MERCH_{m:03d}",
                "counterparty_type": "merchant",
                "region": regions[m % len(regions)],
                "is_flagged": False,
            }
        )

    flagged_beneficiaries = ["CP_MULE_001", "CP_MULE_002", "CP_MULE_003"]
    for idx, b_id in enumerate(flagged_beneficiaries):
        counterparties.append(
            {
                "counterparty_id": b_id,
                "counterparty_type": "beneficiary_account",
                "region": intl_regions[idx % len(intl_regions)],
                "is_flagged": True,
            }
        )

    # Shared ring device & IP for planted mule/ring scenario
    ring_device_id = "DEV_RING_901"
    ring_ip_id = "IP_RING_901"
    devices.append(
        {
            "device_id": ring_device_id,
            "os_family": "Android",
            "first_seen_at": (base_time - timedelta(days=5)).isoformat(),
            "is_flagged": True,
        }
    )
    ips.append(
        {
            "ip_id": ring_ip_id,
            "region": "SG-SIN",
            "asn_type": "vpn_datacenter",
            "is_flagged": True,
        }
    )

    flagged_entities = [
        {"entity_type": "counterparty", "entity_id": "CP_MULE_001", "risk_source": "confirmed_mule_network", "flagged_at": (base_time - timedelta(days=10)).isoformat()},
        {"entity_type": "counterparty", "entity_id": "CP_MULE_002", "risk_source": "confirmed_mule_network", "flagged_at": (base_time - timedelta(days=7)).isoformat()},
        {"entity_type": "counterparty", "entity_id": "CP_MULE_003", "risk_source": "sanctions_or_fraud_link", "flagged_at": (base_time - timedelta(days=3)).isoformat()},
        {"entity_type": "device", "entity_id": ring_device_id, "risk_source": "multi_account_fraud_device", "flagged_at": (base_time - timedelta(days=2)).isoformat()},
        {"entity_type": "ip", "entity_id": ring_ip_id, "risk_source": "high_risk_proxy_ip", "flagged_at": (base_time - timedelta(days=2)).isoformat()},
    ]

    # 2. Baseline time-ordered events (Days 0 to 13)
    events: list[dict[str, Any]] = []
    ev_counter = 1

    def add_event(
        ts: datetime,
        cust_idx: int,
        event_type: str,
        amount: float,
        region: str,
        device_id: str,
        ip_id: str,
        cp_id: str | None,
        scenario_tag: str,
    ) -> None:
        nonlocal ev_counter
        events.append(
            {
                "event_id": f"EVT_{ev_counter:06d}",
                "timestamp": ts.isoformat(),
                "customer_id": f"CUST_{cust_idx:04d}",
                "account_id": f"ACCT_{cust_idx:04d}",
                "event_type": event_type,
                "amount": round(float(amount), 2),
                "region": region,
                "device_id": device_id,
                "ip_id": ip_id,
                "counterparty_id": cp_id or "",
                "scenario_tag": scenario_tag,
            }
        )
        ev_counter += 1

    for i in range(1, 26):
        home_reg = regions[i % len(regions)]
        dev_id = f"DEV_{i:04d}"
        ip_id = f"IP_{i:04d}"
        for day in range(14):
            # 1 login + 1-2 routine domestic purchases per day
            login_ts = base_time + timedelta(days=day, hours=int(rng.integers(8, 20)), minutes=int(rng.integers(0, 59)))
            add_event(login_ts, i, "login", 0.0, home_reg, dev_id, ip_id, None, "baseline")

            num_tx = int(rng.integers(1, 3))
            for t in range(num_tx):
                tx_ts = login_ts + timedelta(minutes=10 + t * 25)
                cp_id = f"CP_MERCH_{((i + day + t) % 15) + 1:03d}"
                amt = float(rng.uniform(400.0, 3200.0))
                add_event(tx_ts, i, "domestic_purchase", amt, home_reg, dev_id, ip_id, cp_id, "baseline")

    # 3. Planted Scenario A: High-risk multi-signal fraud sequence on CUST_0002
    # Normal domestic history -> new device + new region login -> rapid high-value intl transfers -> flagged mule payee
    s_a_start = base_time + timedelta(days=14, hours=2)
    new_dev_a = "DEV_NEW_A01"
    new_ip_a = "IP_NEW_A01"
    devices.append({"device_id": new_dev_a, "os_family": "Web-Chrome", "first_seen_at": s_a_start.isoformat(), "is_flagged": False})
    ips.append({"ip_id": new_ip_a, "region": "SG-SIN", "asn_type": "vpn_datacenter", "is_flagged": False})

    add_event(s_a_start, 2, "login", 0.0, "SG-SIN", new_dev_a, new_ip_a, None, "planted_ato_intl_burst")
    add_event(s_a_start + timedelta(minutes=8), 2, "intl_transfer", 85000.0, "SG-SIN", new_dev_a, new_ip_a, "CP_MULE_001", "planted_ato_intl_burst")
    add_event(s_a_start + timedelta(minutes=16), 2, "intl_transfer", 92000.0, "SG-SIN", new_dev_a, new_ip_a, "CP_MULE_002", "planted_ato_intl_burst")
    add_event(s_a_start + timedelta(minutes=24), 2, "p2p_transfer", 64000.0, "SG-SIN", new_dev_a, new_ip_a, "CP_MULE_003", "planted_ato_intl_burst")

    # 4. Planted Scenario B: Shared-device / mule ring across CUST_0005, CUST_0006, CUST_0007
    s_b_start = base_time + timedelta(days=14, hours=4)
    for idx_offset, cust_num in enumerate([5, 6, 7]):
        ev_t = s_b_start + timedelta(minutes=idx_offset * 12)
        add_event(ev_t, cust_num, "login", 0.0, "SG-SIN", ring_device_id, ring_ip_id, None, "planted_shared_device_ring")
        add_event(
            ev_t + timedelta(minutes=5),
            cust_num,
            "p2p_transfer",
            45000.0 + idx_offset * 7500.0,
            "SG-SIN",
            ring_device_id,
            ring_ip_id,
            "CP_MULE_001",
            "planted_shared_device_ring",
        )

    # 5. Planted Scenario C: Benign Travel Look-Alike on CUST_0009
    # Uses a new mobile device in one travel city, moderate/steady spend, NO flagged mule entity or rapid burst
    s_c_start = base_time + timedelta(days=14, hours=10)
    travel_dev = "DEV_TRAVEL_09"
    travel_ip = "IP_TRAVEL_09"
    devices.append({"device_id": travel_dev, "os_family": "iOS", "first_seen_at": s_c_start.isoformat(), "is_flagged": False})
    ips.append({"ip_id": travel_ip, "region": "AE-DXB", "asn_type": "residential", "is_flagged": False})

    add_event(s_c_start, 9, "login", 0.0, "AE-DXB", travel_dev, travel_ip, None, "benign_travel_lookalike")
    add_event(s_c_start + timedelta(hours=2), 9, "domestic_purchase", 2800.0, "AE-DXB", travel_dev, travel_ip, "CP_MERCH_004", "benign_travel_lookalike")
    add_event(s_c_start + timedelta(hours=6), 9, "domestic_purchase", 3400.0, "AE-DXB", travel_dev, travel_ip, "CP_MERCH_008", "benign_travel_lookalike")

    df_events = pd.DataFrame(events).sort_values(["timestamp", "event_id"]).reset_index(drop=True)

    dfs = {
        "customers": pd.DataFrame(customers),
        "accounts": pd.DataFrame(accounts),
        "devices": pd.DataFrame(devices),
        "ips": pd.DataFrame(ips),
        "counterparties": pd.DataFrame(counterparties),
        "flagged_entities": pd.DataFrame(flagged_entities),
        "events": df_events,
    }

    for name, df in dfs.items():
        df.to_csv(output_dir / f"{name}.csv", index=False)

    summary = {
        "seed": seed,
        "counts": {k: int(len(v)) for k, v in dfs.items()},
        "scenario_event_counts": df_events["scenario_tag"].value_counts().to_dict(),
    }
    (output_dir / "seed_manifest.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return dfs


if __name__ == "__main__":
    out_path = Path(os.getenv("SEED_DATA_DIR", "data/seed"))
    result = generate_dataset(out_path, seed=42)
    print(f"Generated deterministic dataset in {out_path}:")
    for k, df in result.items():
        print(f"  - {k}: {len(df)} rows")
