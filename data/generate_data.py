"""Deterministic synthetic dataset generator for Context Sentinel (seed=42).

Generates:
- 25 customers across 4 behavioral segments
- 14 days of chronological domestic activity (950+ total events)
- 2 benign super-node hubs (degree > 15) and 1 benign corporate NAT IP (degree > 15)
- 1 cold-start customer (CUST_0021, prior_tx_count < 3)
- 1 benign new-device upgrade customer (CUST_0014, degree=1 private device)
- 3 planted investigation scenarios:
    1. CUST_0002: planted_ato_intl_burst (is_planted_fraud=True)
    2. CUST_0005, CUST_0006, CUST_0007: planted_shared_device_ring (is_planted_fraud=True)
    3. CUST_0009: benign_travel_lookalike (is_planted_fraud=False)
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_PATH = BASE_DIR / "data" / "generated" / "synthetic_dataset.json"

SIM_START = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
CASE_WINDOW_START = datetime(2026, 12, 13, 0, 0, 0, tzinfo=timezone.utc)
SIM_END = datetime(2026, 12, 15, 0, 0, 0, tzinfo=timezone.utc)

CITIES = [
    ("Bengaluru", "KA"),
    ("Mumbai", "MH"),
    ("Chennai", "TN"),
    ("Hyderabad", "TS"),
    ("Pune", "MH"),
    ("Delhi", "DL"),
    ("Kolkata", "WB"),
    ("Ahmedabad", "GJ"),
]

FIRST_NAMES = [
    "Aarav", "Ananya", "Rohan", "Priya", "Vikram",
    "Sneha", "Karthik", "Meera", "Arjun", "Divya",
    "Siddharth", "Kavya", "Nikhil", "Pooja", "Aditya",
    "Neha", "Rahul", "Shreya", "Varun", "Isha",
    "Pranav", "Tanvi", "Harsh", "Riya", "Manish",
]

LAST_NAMES = [
    "Sharma", "Rao", "Nair", "Iyer", "Kulkarni",
    "Patel", "Reddy", "Verma", "Menon", "Gupta",
    "Joshi", "Bose", "Kapoor", "Desai", "Agarwal",
    "Bhat", "Chopra", "Sinha", "Pillai", "Mehta",
    "Banerjee", "Saxena", "Tiwari", "Kaur", "Malhotra",
]

SEGMENTS = [
    "retail_salaried",
    "affluent_professional",
    "sme_merchant",
    "student_digital",
]

SEGMENT_CONFIG: dict[str, dict[str, Any]] = {
    "retail_salaried": {"median": 2800.0, "spread": 900.0, "prior": 0.04, "balance": 145000.0},
    "affluent_professional": {"median": 17500.0, "spread": 5500.0, "prior": 0.03, "balance": 920000.0},
    "sme_merchant": {"median": 42000.0, "spread": 14000.0, "prior": 0.06, "balance": 1650000.0},
    "student_digital": {"median": 1200.0, "spread": 450.0, "prior": 0.05, "balance": 28000.0},
}


def _mask_acct(idx: int) -> tuple[str, str]:
    suffix = f"{1000 + idx:04d}"
    return f"XXXX-XXXX-{suffix}", f"4910-8821-{suffix}"


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def generate_dataset(seed: int = 42, write_file: bool = True) -> dict[str, Any]:
    """Deterministically build the full 25-customer synthetic dataset."""
    rng = random.Random(seed)

    customers: list[dict[str, Any]] = []
    accounts: list[dict[str, Any]] = []
    devices: list[dict[str, Any]] = []
    ips: list[dict[str, Any]] = []
    counterparties: list[dict[str, Any]] = []
    flagged_entities: list[dict[str, Any]] = []
    raw_events: list[dict[str, Any]] = []

    # 1. Counterparties: regular merchants + 2 benign super-nodes + scenario nodes
    regular_merchants = [
        ("CP_GROCERY_01", "FreshBasket Supermarket", "merchant", "IN", "HDFC0001", False),
        ("CP_DINING_01", "SpiceRoute Bistro", "merchant", "IN", "ICIC0002", False),
        ("CP_ECOM_01", "IndiCart Retail", "merchant", "IN", "AXIS0003", False),
        ("CP_PHARMA_01", "MedPlus Pharmacy", "merchant", "IN", "SBIN0004", False),
        ("CP_FUEL_01", "Bharat Highway Fuels", "merchant", "IN", "HDFC0005", False),
        ("CP_TRAVEL_AIR", "Vistara Skyways", "merchant", "IN", "KOTAK006", False),
        ("CP_SME_SUP_01", "Deccan Wholesale Steel", "merchant", "IN", "YESB0007", False),
        ("CP_SME_SUP_02", "Kaveri Packaging Corp", "merchant", "IN", "ICIC0008", False),
        ("CP_SME_SUP_03", "Western Logistics India", "merchant", "IN", "AXIS0009", False),
        ("CP_P2P_BEN_01", "Ramesh Family Rent", "p2p_beneficiary", "IN", "SBIN0010", False),
        ("CP_P2P_BEN_02", "Vidya Tuition Trust", "p2p_beneficiary", "IN", "HDFC0011", False),
    ]
    super_node_hubs = [
        ("CP_HUB_UTILITY", "National Unified Utility Hub", "utility_hub", "IN", "NPCI0001", True),
        ("CP_HUB_PAYROLL", "Apex Enterprise Payroll Clearing", "payroll_hub", "IN", "NPCI0002", True),
    ]
    scenario_counterparties = [
        ("CP_ATO_DEST_01", "SGP FastRemit Clearing", "intl_remittance", "SG", "DBSSGSG0", False),
        ("CP_ATO_DEST_02", "Apex Digital Assets SG", "crypto_exchange", "SG", "SGCRYPTO", False),
        ("CP_RING_HUB_01", "Vikram Trading & Logistics", "p2p_beneficiary", "IN", "IDFC0088", False),
        ("CP_RING_HUB_02", "Deccan Cashout Services", "p2p_beneficiary", "IN", "INDB0099", False),
        ("CP_UK_HOTEL", "Thames Grand Hotel London", "merchant", "GB", "BARCGB22", False),
        ("CP_UK_RETAIL", "Mayfair Luxury Retail", "merchant", "GB", "HSBCGB2L", False),
    ]

    for cp_id, name, cp_type, country, bank_code, is_super in (
        regular_merchants + super_node_hubs + scenario_counterparties
    ):
        counterparties.append(
            {
                "counterparty_id": cp_id,
                "name": name,
                "counterparty_type": cp_type,
                "country_code": country,
                "bank_code": bank_code,
                "is_super_node_candidate": is_super,
                "created_at": _iso(SIM_START - timedelta(days=90)),
            }
        )

    # 2. Shared / Special Devices & IPs
    special_devices = [
        ("DEV_ATO_01", "fp_ato_emu_991a", "Web-Chrome", "Headless Linux Emulator", True, CASE_WINDOW_START),
        ("DEV_RING_99", "fp_ring_ctrl_772c", "Android", "Xiaomi Redmi Note 13", False, CASE_WINDOW_START),
        ("DEV_0014_NEW", "fp_upgrade_0014_b", "iOS", "iPhone 16", False, CASE_WINDOW_START),
    ]
    for dev_id, fp, os_type, model, is_emu, first_seen in special_devices:
        devices.append(
            {
                "device_id": dev_id,
                "device_fingerprint": fp,
                "os_type": os_type,
                "device_model": model,
                "is_emulator": is_emu,
                "first_seen_at": _iso(first_seen),
            }
        )

    special_ips = [
        ("IP_CORP_NAT", "203.0.113.200", "IN", "Bengaluru", "AS55836", False, False, SIM_START - timedelta(days=60)),
        ("IP_ATO_VPN_01", "198.51.100.44", "SG", "Singapore", "AS14061", True, True, CASE_WINDOW_START),
        ("IP_RING_99", "198.51.100.88", "IN", "Delhi", "AS55836", False, False, CASE_WINDOW_START),
        ("IP_0014_NEW", "203.0.113.140", "IN", "Mumbai", "AS55836", False, False, CASE_WINDOW_START),
        ("IP_UK_HOTEL", "192.0.2.77", "GB", "London", "AS2856", False, False, CASE_WINDOW_START),
    ]
    for ip_id, addr, country, city, asn, is_vpn, is_dc, first_seen in special_ips:
        ips.append(
            {
                "ip_id": ip_id,
                "ip_address": addr,
                "country_code": country,
                "city": city,
                "asn": asn,
                "is_vpn": is_vpn,
                "is_datacenter": is_dc,
                "first_seen_at": _iso(first_seen),
            }
        )

    # 3. Flagged Entities Watchlist
    flagged_entities.extend(
        [
            {
                "flagged_id": "FLG_0001",
                "entity_type": "counterparty",
                "entity_id": "CP_ATO_DEST_02",
                "flag_reason": "Consortium watchlist: rapid crypto off-ramp linked to ATO clusters",
                "severity": "critical",
                "source": "consortium_watchlist",
                "flagged_at": _iso(SIM_START - timedelta(days=5)),
            },
            {
                "flagged_id": "FLG_0002",
                "entity_type": "ip",
                "entity_id": "IP_ATO_VPN_01",
                "flag_reason": "Known credential-stuffing and ATO exit node",
                "severity": "high",
                "source": "internal_intel",
                "flagged_at": _iso(SIM_START - timedelta(days=3)),
            },
            {
                "flagged_id": "FLG_0003",
                "entity_type": "counterparty",
                "entity_id": "CP_RING_HUB_02",
                "flag_reason": "Prior confirmed mule cashout aggregator",
                "severity": "critical",
                "source": "prior_confirmed_case",
                "flagged_at": _iso(SIM_START - timedelta(days=7)),
            },
        ]
    )

    # 4. 25 Customers, Accounts, Home Devices, Home IPs
    cust_segments: dict[str, str] = {}
    cust_cities: dict[str, str] = {}

    for i in range(1, 26):
        cid = f"CUST_{i:04d}"
        aid = f"ACCT_{i:04d}"
        did = f"DEV_{i:04d}"
        ipid = f"IP_{i:04d}"

        fname = FIRST_NAMES[i - 1]
        lname = LAST_NAMES[i - 1]
        full_name = f"{fname} {lname}"
        email = f"{fname.lower()}.{lname.lower()}@example.in"
        phone = f"+91-98{10000000 + i * 31337 % 89999999:08d}"
        city, _ = CITIES[(i - 1) % len(CITIES)]
        cust_cities[cid] = city

        if i == 2:
            segment = "retail_salaried"
            scenario_tag, is_fraud = "planted_ato_intl_burst", True
        elif i in (5, 6, 7):
            segment = "retail_salaried" if i in (5, 6) else "student_digital"
            scenario_tag, is_fraud = "planted_shared_device_ring", True
        elif i == 9:
            segment = "affluent_professional"
            scenario_tag, is_fraud = "benign_travel_lookalike", False
        elif i in (12, 15, 18):
            segment = "sme_merchant"
            scenario_tag, is_fraud = "benign_high_spend_sme", False
        elif i == 14:
            segment = "retail_salaried"
            scenario_tag, is_fraud = "benign_device_upgrade", False
        elif i == 21:
            segment = "student_digital"
            scenario_tag, is_fraud = "benign_cold_start", False
        else:
            segment = SEGMENTS[(i - 1) % len(SEGMENTS)]
            scenario_tag, is_fraud = "baseline", False

        cust_segments[cid] = segment
        seg_cfg = SEGMENT_CONFIG[segment]

        customers.append(
            {
                "customer_id": cid,
                "full_name": full_name,
                "email": email,
                "phone": phone,
                "segment": segment,
                "home_country": "IN",
                "home_city": city,
                "kyc_tier": "tier_3" if segment == "affluent_professional" else "tier_2",
                "risk_segment_prior": seg_cfg["prior"],
                "scenario_tag": scenario_tag,
                "is_planted_fraud": is_fraud,
                "created_at": _iso(SIM_START - timedelta(days=180 + i * 5)),
            }
        )

        masked_acct, full_acct = _mask_acct(i)
        accounts.append(
            {
                "account_id": aid,
                "customer_id": cid,
                "account_number_masked": masked_acct,
                "account_number_full": full_acct,
                "account_type": "current" if segment == "sme_merchant" else "savings",
                "currency": "INR",
                "balance": seg_cfg["balance"],
                "status": "active",
                "opened_at": _iso(SIM_START - timedelta(days=180 + i * 5)),
            }
        )

        devices.append(
            {
                "device_id": did,
                "device_fingerprint": f"fp_home_{i:04d}_{seed}",
                "os_type": "iOS" if segment == "affluent_professional" else "Android",
                "device_model": "iPhone 15" if segment == "affluent_professional" else "Pixel 8",
                "is_emulator": False,
                "first_seen_at": _iso(SIM_START - timedelta(days=90 + i)),
            }
        )

        ips.append(
            {
                "ip_id": ipid,
                "ip_address": f"203.0.113.{10 + i}",
                "country_code": "IN",
                "city": city,
                "asn": f"AS{24000 + i}",
                "is_vpn": False,
                "is_datacenter": False,
                "first_seen_at": _iso(SIM_START - timedelta(days=90 + i)),
            }
        )

    # 5. Helper to append raw event
    def add_event(
        *,
        customer_id: str,
        account_id: str,
        device_id: str | None,
        ip_id: str | None,
        counterparty_id: str | None,
        event_type: str,
        amount: float,
        channel: str,
        country_code: str,
        city: str,
        is_vpn: bool,
        event_time: datetime,
        observed_delay_sec: int = 15,
        metadata: dict[str, Any] | None = None,
        is_fraud_signal_gt: bool = False,
    ) -> None:
        raw_events.append(
            {
                "customer_id": customer_id,
                "account_id": account_id,
                "device_id": device_id,
                "ip_id": ip_id,
                "counterparty_id": counterparty_id,
                "event_type": event_type,
                "amount": round(float(amount), 2),
                "currency": "INR",
                "channel": channel,
                "country_code": country_code,
                "city": city,
                "is_vpn": is_vpn,
                "event_time": event_time,
                "observed_at": event_time + timedelta(seconds=observed_delay_sec),
                "metadata_json": metadata or {},
                "is_fraud_signal_gt": is_fraud_signal_gt,
            }
        )

    # 6. Generate 14-day domestic baselines + 48h window activity for all 25 customers
    retail_cps = ["CP_GROCERY_01", "CP_DINING_01", "CP_ECOM_01", "CP_PHARMA_01", "CP_FUEL_01", "CP_P2P_BEN_01"]
    affluent_cps = retail_cps + ["CP_TRAVEL_AIR", "CP_P2P_BEN_02"]
    sme_cps = ["CP_SME_SUP_01", "CP_SME_SUP_02", "CP_SME_SUP_03", "CP_ECOM_01"]

    for i in range(1, 26):
        cid = f"CUST_{i:04d}"
        aid = f"ACCT_{i:04d}"
        home_dev = f"DEV_{i:04d}"
        home_ip = f"IP_{i:04d}"
        city = cust_cities[cid]
        segment = cust_segments[cid]
        seg_cfg = SEGMENT_CONFIG[segment]

        if segment == "sme_merchant":
            cp_pool = sme_cps
        elif segment == "affluent_professional":
            cp_pool = affluent_cps
        else:
            cp_pool = retail_cps

        # Special cold-start customer (CUST_0021): strictly 2 prior events before 48h window
        if i == 21:
            add_event(
                customer_id=cid, account_id=aid, device_id=home_dev, ip_id=home_ip,
                counterparty_id="CP_GROCERY_01", event_type="card_purchase", amount=950.0,
                channel="card", country_code="IN", city=city, is_vpn=False,
                event_time=SIM_START + timedelta(days=9, hours=11),
                metadata={"note": "initial onboarding spend"},
            )
            add_event(
                customer_id=cid, account_id=aid, device_id=home_dev, ip_id=home_ip,
                counterparty_id="CP_DINING_01", event_type="transfer_out", amount=1150.0,
                channel="upi", country_code="IN", city=city, is_vpn=False,
                event_time=SIM_START + timedelta(days=10, hours=14),
                metadata={"note": "second historical tx"},
            )
            add_event(
                customer_id=cid, account_id=aid, device_id=home_dev, ip_id=home_ip,
                counterparty_id="CP_ECOM_01", event_type="card_purchase", amount=1450.0,
                channel="card", country_code="IN", city=city, is_vpn=False,
                event_time=CASE_WINDOW_START + timedelta(hours=14),
                metadata={"note": "cold-start benign purchase"},
            )
            add_event(
                customer_id=cid, account_id=aid, device_id=home_dev, ip_id=home_ip,
                counterparty_id="CP_HUB_UTILITY", event_type="transfer_out", amount=890.0,
                channel="upi", country_code="IN", city=city, is_vpn=False,
                event_time=CASE_WINDOW_START + timedelta(hours=30),
                metadata={"note": "utility bill via super-node"},
            )
            continue

        # Days 1-12 baseline events (~34-36 events per customer to exceed 897 total events)
        n_baseline = 36 if i not in (2, 5, 6, 7) else 34
        for idx_evt in range(n_baseline):
            day_offset = (idx_evt * 12.0) / n_baseline + rng.uniform(0.02, 0.25)
            day_offset = min(day_offset, 11.92)
            evt_time = SIM_START + timedelta(days=day_offset, hours=rng.randint(8, 21), minutes=rng.randint(0, 59))
            if evt_time >= CASE_WINDOW_START:
                evt_time = CASE_WINDOW_START - timedelta(minutes=rng.randint(15, 180))

            if idx_evt % 7 == 0:
                use_ip = "IP_CORP_NAT" if (i not in (2, 5, 6, 7, 9) and idx_evt == 14) else home_ip
                add_event(
                    customer_id=cid, account_id=aid, device_id=home_dev, ip_id=use_ip,
                    counterparty_id=None, event_type="login", amount=0.0,
                    channel="mobile_app", country_code="IN", city=city, is_vpn=False,
                    event_time=evt_time,
                )
            elif idx_evt == 3 and i <= 22:
                # Utility hub (degree > 15 super-node!)
                amt = round(max(450.0, rng.gauss(seg_cfg["median"] * 0.4, seg_cfg["spread"] * 0.2)), 2)
                add_event(
                    customer_id=cid, account_id=aid, device_id=home_dev, ip_id=home_ip,
                    counterparty_id="CP_HUB_UTILITY", event_type="transfer_out", amount=amt,
                    channel="upi", country_code="IN", city=city, is_vpn=False,
                    event_time=evt_time, metadata={"category": "utility"},
                )
            elif idx_evt == 10 and i <= 19:
                # Payroll clearing hub (degree > 15 super-node!)
                amt = round(seg_cfg["median"] * 3.5, 2)
                add_event(
                    customer_id=cid, account_id=aid, device_id=None, ip_id=None,
                    counterparty_id="CP_HUB_PAYROLL", event_type="transfer_in", amount=amt,
                    channel="wire", country_code="IN", city=city, is_vpn=False,
                    event_time=evt_time, metadata={"category": "payroll_credit"},
                )
            else:
                cp = rng.choice(cp_pool)
                evt_type = "transfer_out" if cp.startswith("CP_SME") or cp.startswith("CP_P2P") else "card_purchase"
                channel = "wire" if segment == "sme_merchant" else ("upi" if evt_type == "transfer_out" else "card")
                amt = round(max(250.0, rng.gauss(seg_cfg["median"], seg_cfg["spread"] * 0.6)), 2)
                if i == 2:
                    amt = round(rng.uniform(1200.0, 4200.0), 2)
                elif i in (5, 6, 7, 14):
                    amt = round(rng.uniform(1400.0, 4800.0), 2)
                use_ip = "IP_CORP_NAT" if (i in range(10, 20) and idx_evt == 21) else home_ip
                add_event(
                    customer_id=cid, account_id=aid, device_id=home_dev, ip_id=use_ip,
                    counterparty_id=cp, event_type=evt_type, amount=amt,
                    channel=channel, country_code="IN", city=city, is_vpn=False,
                    event_time=evt_time,
                )

        # Days 13-14 (48h Case Evaluation Window)
        if i == 2:
            # SCENARIO 1: CUST_0002 — planted_ato_intl_burst
            add_event(
                customer_id=cid, account_id=aid, device_id=home_dev, ip_id=home_ip,
                counterparty_id="CP_GROCERY_01", event_type="card_purchase", amount=1650.0,
                channel="card", country_code="IN", city=city, is_vpn=False,
                event_time=CASE_WINDOW_START + timedelta(hours=10),
            )
            t0 = CASE_WINDOW_START + timedelta(hours=26, minutes=15)
            add_event(
                customer_id=cid, account_id=aid, device_id="DEV_ATO_01", ip_id="IP_ATO_VPN_01",
                counterparty_id=None, event_type="login", amount=0.0,
                channel="web", country_code="SG", city="Singapore", is_vpn=True,
                event_time=t0, metadata={"ua": "headless-chrome", "risk_hint": "vpn_datacenter"},
                is_fraud_signal_gt=True,
            )
            add_event(
                customer_id=cid, account_id=aid, device_id="DEV_ATO_01", ip_id="IP_ATO_VPN_01",
                counterparty_id=None, event_type="password_reset", amount=0.0,
                channel="web", country_code="SG", city="Singapore", is_vpn=True,
                event_time=t0 + timedelta(minutes=3),
                is_fraud_signal_gt=True,
            )
            add_event(
                customer_id=cid, account_id=aid, device_id="DEV_ATO_01", ip_id="IP_ATO_VPN_01",
                counterparty_id=None, event_type="device_register", amount=0.0,
                channel="web", country_code="SG", city="Singapore", is_vpn=True,
                event_time=t0 + timedelta(minutes=6),
                is_fraud_signal_gt=True,
            )
            for idx_burst, (mins, amt, dest_cp) in enumerate(
                [
                    (12, 48000.0, "CP_ATO_DEST_01"),
                    (20, 62000.0, "CP_ATO_DEST_02"),
                    (29, 55000.0, "CP_ATO_DEST_01"),
                    (41, 74000.0, "CP_ATO_DEST_02"),
                ]
            ):
                add_event(
                    customer_id=cid, account_id=aid, device_id="DEV_ATO_01", ip_id="IP_ATO_VPN_01",
                    counterparty_id=dest_cp, event_type="transfer_out", amount=amt,
                    channel="wire", country_code="SG", city="Singapore", is_vpn=True,
                    event_time=t0 + timedelta(minutes=mins),
                    metadata={"burst_seq": idx_burst + 1},
                    is_fraud_signal_gt=True,
                )

        elif i in (5, 6, 7):
            # SCENARIO 2: CUST_0005-0007 — planted_shared_device_ring (structured < 50k INR!)
            offset_hr = {5: 18, 6: 21, 7: 24}[i]
            t0 = CASE_WINDOW_START + timedelta(hours=offset_hr)
            add_event(
                customer_id=cid, account_id=aid, device_id="DEV_RING_99", ip_id="IP_RING_99",
                counterparty_id=None, event_type="login", amount=0.0,
                channel="mobile_app", country_code="IN", city="Delhi", is_vpn=False,
                event_time=t0,
                is_fraud_signal_gt=True,
            )
            add_event(
                customer_id=cid, account_id=aid, device_id="DEV_RING_99", ip_id="IP_RING_99",
                counterparty_id=None, event_type="device_register", amount=0.0,
                channel="mobile_app", country_code="IN", city="Delhi", is_vpn=False,
                event_time=t0 + timedelta(minutes=4),
                is_fraud_signal_gt=True,
            )
            ring_transfers = [
                (14, 18500.0, "CP_RING_HUB_01"),
                (32, 22000.0, "CP_RING_HUB_01"),
                (55, 24500.0, "CP_RING_HUB_02" if i == 7 else "CP_RING_HUB_01"),
            ]
            for mins, amt, dest_cp in ring_transfers:
                add_event(
                    customer_id=cid, account_id=aid, device_id="DEV_RING_99", ip_id="IP_RING_99",
                    counterparty_id=dest_cp, event_type="transfer_out", amount=amt,
                    channel="upi", country_code="IN", city="Delhi", is_vpn=False,
                    event_time=t0 + timedelta(minutes=mins),
                    metadata={"structured_below_50k": True},
                    is_fraud_signal_gt=True,
                )

        elif i == 9:
            # SCENARIO 3: CUST_0009 — benign_travel_lookalike
            add_event(
                customer_id=cid, account_id=aid, device_id=home_dev, ip_id=home_ip,
                counterparty_id=None, event_type="travel_notice", amount=0.0,
                channel="mobile_app", country_code="GB", city="London", is_vpn=False,
                event_time=CASE_WINDOW_START - timedelta(hours=8),
                metadata={"destination_country": "GB", "destination_city": "London", "trip_days": 5},
            )
            add_event(
                customer_id=cid, account_id=aid, device_id=home_dev, ip_id="IP_UK_HOTEL",
                counterparty_id=None, event_type="login", amount=0.0,
                channel="mobile_app", country_code="GB", city="London", is_vpn=False,
                event_time=CASE_WINDOW_START + timedelta(hours=11, minutes=30),
                metadata={"travel_verified": True},
            )
            add_event(
                customer_id=cid, account_id=aid, device_id=home_dev, ip_id="IP_UK_HOTEL",
                counterparty_id="CP_UK_HOTEL", event_type="card_purchase", amount=52000.0,
                channel="card", country_code="GB", city="London", is_vpn=False,
                event_time=CASE_WINDOW_START + timedelta(hours=13, minutes=15),
                metadata={"mcc": "7011_lodging"},
            )
            add_event(
                customer_id=cid, account_id=aid, device_id=home_dev, ip_id="IP_UK_HOTEL",
                counterparty_id="CP_UK_RETAIL", event_type="card_purchase", amount=34000.0,
                channel="card", country_code="GB", city="London", is_vpn=False,
                event_time=CASE_WINDOW_START + timedelta(hours=36, minutes=20),
                metadata={"mcc": "5651_retail"},
            )

        elif i == 14:
            # Benign personal phone upgrade on private device & private mobile 5G IP (degree=1)
            t0 = CASE_WINDOW_START + timedelta(hours=16)
            add_event(
                customer_id=cid, account_id=aid, device_id="DEV_0014_NEW", ip_id="IP_0014_NEW",
                counterparty_id=None, event_type="login", amount=0.0,
                channel="mobile_app", country_code="IN", city=city, is_vpn=False,
                event_time=t0, metadata={"note": "benign_device_upgrade"},
            )
            add_event(
                customer_id=cid, account_id=aid, device_id="DEV_0014_NEW", ip_id="IP_0014_NEW",
                counterparty_id=None, event_type="device_register", amount=0.0,
                channel="mobile_app", country_code="IN", city=city, is_vpn=False,
                event_time=t0 + timedelta(minutes=5), metadata={"note": "benign_device_upgrade"},
            )
            for mins, amt, cp_dest in [
                (16, 19500.0, "CP_P2P_BEN_01"),
                (35, 22500.0, "CP_ECOM_01"),
                (58, 24000.0, "CP_DINING_01"),
            ]:
                add_event(
                    customer_id=cid, account_id=aid, device_id="DEV_0014_NEW", ip_id="IP_0014_NEW",
                    counterparty_id=cp_dest, event_type="transfer_out", amount=amt,
                    channel="upi", country_code="IN", city=city, is_vpn=False,
                    event_time=t0 + timedelta(minutes=mins),
                )

        else:
            # Benign 48h window events (5 normal events per customer)
            n_window = 5
            for w in range(n_window):
                evt_time = CASE_WINDOW_START + timedelta(hours=4 + w * 8, minutes=rng.randint(0, 45))
                if w == 0:
                    add_event(
                        customer_id=cid, account_id=aid, device_id=home_dev, ip_id=home_ip,
                        counterparty_id=None, event_type="login", amount=0.0,
                        channel="mobile_app", country_code="IN", city=city, is_vpn=False,
                        event_time=evt_time,
                    )
                else:
                    cp = cp_pool[(i + w) % len(cp_pool)]
                    evt_type = "transfer_out" if cp.startswith("CP_SME") or cp.startswith("CP_P2P") else "card_purchase"
                    channel = "wire" if segment == "sme_merchant" else ("upi" if evt_type == "transfer_out" else "card")
                    if i in (12, 15, 18) and w == 2:
                        amt = round(rng.uniform(56000.0, 72000.0), 2)
                    else:
                        amt = round(max(300.0, rng.gauss(seg_cfg["median"], seg_cfg["spread"] * 0.4)), 2)
                    add_event(
                        customer_id=cid, account_id=aid, device_id=home_dev, ip_id=home_ip,
                        counterparty_id=cp, event_type=evt_type, amount=amt,
                        channel=channel, country_code="IN", city=city, is_vpn=False,
                        event_time=evt_time,
                    )

    # 7. Sort strictly chronologically & compute point-in-time novelty flags + deterministic IDs
    raw_events.sort(key=lambda e: (e["event_time"], e["customer_id"]))
    seen_devices: dict[str, set[str]] = {}
    seen_ips: dict[str, set[str]] = {}
    seen_cps: dict[str, set[str]] = {}

    events: list[dict[str, Any]] = []
    for idx, evt in enumerate(raw_events, start=1):
        cid = evt["customer_id"]
        dev_set = seen_devices.setdefault(cid, {f"DEV_{int(cid.split('_')[1]):04d}"})
        ip_set = seen_ips.setdefault(cid, {f"IP_{int(cid.split('_')[1]):04d}"})
        cp_set = seen_cps.setdefault(cid, set())

        dev_id = evt["device_id"]
        ip_id = evt["ip_id"]
        cp_id = evt["counterparty_id"]

        is_new_dev = bool(dev_id and dev_id not in dev_set)
        is_new_ip = bool(ip_id and ip_id not in ip_set)
        is_new_cp = bool(cp_id and cp_id not in cp_set)

        if dev_id:
            dev_set.add(dev_id)
        if ip_id:
            ip_set.add(ip_id)
        if cp_id:
            cp_set.add(cp_id)

        events.append(
            {
                "event_id": f"EVT_{idx:06d}",
                "customer_id": cid,
                "account_id": evt["account_id"],
                "device_id": dev_id,
                "ip_id": ip_id,
                "counterparty_id": cp_id,
                "event_type": evt["event_type"],
                "amount": evt["amount"],
                "currency": evt["currency"],
                "channel": evt["channel"],
                "country_code": evt["country_code"],
                "city": evt["city"],
                "is_new_device": is_new_dev,
                "is_new_ip": is_new_ip,
                "is_new_counterparty": is_new_cp,
                "is_vpn": evt["is_vpn"],
                "event_time": _iso(evt["event_time"]),
                "observed_at": _iso(evt["observed_at"]),
                "metadata_json": evt["metadata_json"],
                "is_fraud_signal_gt": evt["is_fraud_signal_gt"],
            }
        )

    dataset = {
        "metadata": {
            "seed": seed,
            "simulation_start": _iso(SIM_START),
            "case_window_start": _iso(CASE_WINDOW_START),
            "simulation_end": _iso(SIM_END),
            "total_customers": len(customers),
            "total_events": len(events),
            "planted_fraud_customers": [c["customer_id"] for c in customers if c["is_planted_fraud"]],
            "scenarios": {
                "planted_ato_intl_burst": ["CUST_0002"],
                "planted_shared_device_ring": ["CUST_0005", "CUST_0006", "CUST_0007"],
                "benign_travel_lookalike": ["CUST_0009"],
            },
        },
        "customers": customers,
        "accounts": accounts,
        "devices": devices,
        "ips": ips,
        "counterparties": counterparties,
        "flagged_entities": flagged_entities,
        "events": events,
    }

    if write_file:
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(json.dumps(dataset, indent=2), encoding="utf-8")

    return dataset


def main() -> None:
    dataset = generate_dataset(seed=42, write_file=True)
    meta = dataset["metadata"]
    print(
        f"Generated deterministic dataset (seed={meta['seed']}): "
        f"{meta['total_customers']} customers, {meta['total_events']} events, "
        f"planted_fraud={meta['planted_fraud_customers']}"
    )
    print(f"Saved to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
