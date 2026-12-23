"""Unseen CSV ledger ingestion endpoint (supports Context Sentinel CSV and IBM AML HI-Small)."""

from __future__ import annotations

import csv
import hashlib
import io
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import PlainTextResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from api.auth import SentinelAPIError, get_current_user
from api.database import get_db
from api.limiter import limiter
from api.models import (
    Account,
    AuditLog,
    Case,
    Counterparty,
    Customer,
    Device,
    Event,
    IPAddress,
    User,
    utcnow,
)
from api.schemas import (
    CaseEventItem,
    CopilotSummary,
    CsvIngestResponse,
    IngestedCaseItem,
    SubgraphPayload,
    TopReason,
)
from engine.behavior_features import (
    aggregate_48h_case_features,
    compute_point_in_time_event_features,
)
from engine.copilot_summary import generate_case_copilot_summary
from engine.graph_features import compute_graph_features_and_subgraphs
from engine.score_explain import ModelParams, score_and_explain_cases

router = APIRouter(prefix="/api/v1/ingest", tags=["ingest"])

MAX_CSV_BYTES = 8 * 1024 * 1024
MAX_CSV_ROWS = 5000
SAMPLE_CSV_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "sample_unseen_ledger.csv"


def _parse_dt(raw: str) -> datetime:
    val = raw.strip()
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    for fmt in (None, "%Y/%m/%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.fromisoformat(val) if fmt is None else datetime.strptime(val, fmt)
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise SentinelAPIError(
        status_code=422,
        code="VALIDATION_ERROR",
        message=f"Invalid timestamp format in CSV: '{raw}'. Use ISO-8601 UTC or YYYY/MM/DD HH:MM.",
    )


def _parse_bool(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    return str(raw or "").strip().lower() in {"1", "true", "yes", "y"}


def _relative_label(evt_time: datetime, window_end: datetime) -> str:
    delta_hrs = (window_end - evt_time).total_seconds() / 3600.0
    if abs(delta_hrs) < 0.05:
        return "T-0h"
    return f"T-{delta_hrs:.1f}h"


def _safe_id(prefix: str, raw: str, max_len: int = 32) -> str:
    """Ensure DB identifier fits within String(max_len) cleanly without collisions."""
    clean = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in raw.strip())
    full = f"{prefix}{clean}"
    if len(full) <= max_len:
        return full
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    keep = max(4, max_len - len(prefix) - 9)
    return f"{prefix}{clean[:keep]}_{digest}"


def _persist_ingested_cases(
    db: Session,
    *,
    filename: str,
    detected_format: str,
    actor: User,
    customers_clean: dict[str, dict[str, Any]],
    accounts_by_cust: dict[str, dict[str, Any]],
    devices_by_id: dict[str, dict[str, Any]],
    ips_by_id: dict[str, dict[str, Any]],
    cps_by_id: dict[str, dict[str, Any]],
    enriched_by_cust: dict[str, list[dict[str, Any]]],
    beh_cases: dict[str, dict[str, Any]],
    graph_cases: dict[str, dict[str, Any]],
    combined: dict[str, dict[str, Any]],
    scored: dict[str, dict[str, Any]],
    ingested_items: list[IngestedCaseItem],
) -> list[str]:
    """Upsert scored unseen CSV entities, events, and cases into PostgreSQL idempotently."""
    cid_map: dict[str, str] = {}
    aid_map: dict[str, str] = {}
    dev_map: dict[str, str] = {}
    ip_map: dict[str, str] = {}
    cp_map: dict[str, str] = {}

    # 1. Devices
    for raw_dev_id, d in devices_by_id.items():
        safe_dev_id = _safe_id("", raw_dev_id, 32)
        dev_map[raw_dev_id] = safe_dev_id
        fp = _safe_id("FP_", raw_dev_id, 64)
        existing_dev = db.get(Device, safe_dev_id) or db.scalar(
            select(Device).where(Device.device_fingerprint == fp)
        )
        if existing_dev is not None:
            dev_map[raw_dev_id] = existing_dev.device_id
        else:
            db.add(
                Device(
                    device_id=safe_dev_id,
                    device_fingerprint=fp,
                    os_type=str(d.get("os_type", "Imported"))[:32],
                    device_model=str(d.get("device_model", "CSV Device"))[:64],
                    is_emulator=bool(d.get("is_emulator", False)),
                )
            )

    # 2. IPs
    for raw_ip_id, ip in ips_by_id.items():
        safe_ip_id = _safe_id("", raw_ip_id, 32)
        ip_map[raw_ip_id] = safe_ip_id
        if db.get(IPAddress, safe_ip_id) is None:
            h = int(hashlib.sha1(raw_ip_id.encode("utf-8")).hexdigest()[:6], 16)
            db.add(
                IPAddress(
                    ip_id=safe_ip_id,
                    ip_address=f"10.{(h >> 8) % 250}.{h % 250}.1",
                    country_code=str(ip.get("country_code", "IN"))[:8],
                    city=str(ip.get("city", "Unknown"))[:64],
                    asn="AS_CSV_IMPORT",
                    is_vpn=bool(ip.get("is_vpn", False)),
                    is_datacenter=bool(ip.get("is_datacenter", False)),
                )
            )

    # 3. Counterparties
    for raw_cp_id, cp in cps_by_id.items():
        safe_cp_id = _safe_id("", raw_cp_id, 32)
        cp_map[raw_cp_id] = safe_cp_id
        if db.get(Counterparty, safe_cp_id) is None:
            db.add(
                Counterparty(
                    counterparty_id=safe_cp_id,
                    name=str(cp.get("name", raw_cp_id))[:128],
                    counterparty_type=str(cp.get("counterparty_type", "p2p_beneficiary"))[:32],
                    country_code=str(cp.get("country_code", "IN"))[:8],
                    bank_code="CSV_BANK",
                    is_super_node_candidate=False,
                )
            )

    db.flush()

    persisted_case_ids: list[str] = []
    # 4. Customers, Accounts, Events & Cases
    for item in ingested_items:
        raw_cid = item.customer_id
        safe_cid = _safe_id("", raw_cid, 28)
        cid_map[raw_cid] = safe_cid
        case_id = _safe_id("CSV_", safe_cid, 32)
        persisted_case_ids.append(case_id)

        raw_aid = accounts_by_cust[raw_cid]["account_id"]
        safe_aid = _safe_id("", raw_aid, 32)
        aid_map[raw_cid] = safe_aid

        c_meta = customers_clean[raw_cid]
        hash_num = int(hashlib.sha1(raw_cid.encode("utf-8")).hexdigest()[:8], 16)
        cust_row = db.get(Customer, safe_cid)
        if cust_row is None:
            db.add(
                Customer(
                    customer_id=safe_cid,
                    full_name=f"CSV Subject {raw_cid}"[:128],
                    email=f"{safe_cid.lower()}@csv-intake.local"[:128],
                    phone=f"+91-9000{hash_num % 1000000:06d}",
                    segment=str(c_meta["segment"])[:32],
                    home_country=str(c_meta.get("home_country", "IN"))[:8],
                    home_city=str(c_meta.get("home_city", "Unknown"))[:64],
                    kyc_tier="tier_2",
                    risk_segment_prior=0.05,
                    scenario_tag="csv_import",
                    is_planted_fraud=False,
                )
            )
            db.flush()

        acct_row = db.get(Account, safe_aid)
        if acct_row is None:
            tail4 = f"{hash_num % 10000:04d}"
            db.add(
                Account(
                    account_id=safe_aid,
                    customer_id=safe_cid,
                    account_number_masked=f"XXXX-XXXX-{tail4}",
                    account_number_full=f"409000{(hash_num % 1000000):06d}{tail4}",
                    account_type="savings",
                    currency="INR",
                    balance=round(max(25000.0, item.total_outbound_48h * 1.4), 2),
                    status="active",
                )
            )
            db.flush()

        for e in enriched_by_cust.get(raw_cid, []):
            safe_evt_id = _safe_id("CE_", f"{safe_cid}:{e['event_id']}", 36)
            mapped_dev = dev_map.get(e["device_id"]) if e["device_id"] else None
            mapped_ip = ip_map.get(e["ip_id"]) if e["ip_id"] else None
            mapped_cp = cp_map.get(e["counterparty_id"]) if e["counterparty_id"] else None

            existing_evt = db.get(Event, safe_evt_id)
            if existing_evt is None:
                db.add(
                    Event(
                        event_id=safe_evt_id,
                        customer_id=safe_cid,
                        account_id=safe_aid,
                        device_id=mapped_dev,
                        ip_id=mapped_ip,
                        counterparty_id=mapped_cp,
                        event_type=str(e["event_type"])[:32],
                        amount=float(e["amount"]),
                        currency=str(e["currency"])[:8],
                        channel=str(e["channel"])[:24],
                        country_code=str(e["country_code"])[:8],
                        city=str(e["city"])[:64],
                        is_new_device=bool(e.get("pit_is_new_device")),
                        is_new_ip=bool(e.get("pit_is_new_ip")),
                        is_new_counterparty=bool(e.get("pit_is_new_counterparty")),
                        is_vpn=bool(e.get("pit_is_vpn")),
                        event_time=e["_event_dt"],
                        observed_at=e["_observed_dt"],
                        metadata_json=dict(e.get("metadata_json") or {}),
                        is_fraud_signal_gt=False,
                    )
                )

        beh = beh_cases[raw_cid]
        gr = graph_cases[raw_cid]
        sc = scored[raw_cid]
        existing_case = db.get(Case, case_id)
        # Keep case_id field returned in response aligned with persisted DB case_id
        item.case_id = case_id
        item.customer_id = safe_cid
        item.copilot_summary.case_id = case_id

        if existing_case is None:
            db.add(
                Case(
                    case_id=case_id,
                    customer_id=safe_cid,
                    account_id=safe_aid,
                    window_start=beh["window_start"],
                    window_end=beh["window_end"],
                    status="open",
                    risk_score=sc["risk_score"],
                    risk_tier=sc["risk_tier"],
                    rule_score=sc["rule_score"],
                    behavior_score=sc["behavior_score"],
                    graph_score=sc["graph_score"],
                    isolation_score=sc["isolation_score"],
                    pattern_tags=item.pattern_tags,
                    top_reasons=sc["top_reasons"],
                    feature_vector=combined[raw_cid]["features"],
                    subgraph_json=gr["subgraph_json"],
                    copilot_summary=item.copilot_summary.model_dump(mode="json"),
                    model_version="csv_ingest_v1",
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
            existing_case.pattern_tags = item.pattern_tags
            existing_case.top_reasons = sc["top_reasons"]
            existing_case.feature_vector = combined[raw_cid]["features"]
            existing_case.subgraph_json = gr["subgraph_json"]
            existing_case.copilot_summary = item.copilot_summary.model_dump(mode="json")
            existing_case.event_count_48h = beh["event_count_48h"]
            existing_case.total_outbound_48h = beh["total_outbound_48h"]

    db.add(
        AuditLog(
            case_id=None,
            actor_username=actor.username,
            actor_role=actor.role,
            action="CSV_IMPORT",
            reason=f"Imported {len(persisted_case_ids)} CSV case(s) from '{filename}' into live workbench",
            after_state={"case_ids": persisted_case_ids[:25], "total_cases": len(persisted_case_ids)},
            metadata_json={"filename": filename, "detected_format": detected_format},
            created_at=utcnow(),
        )
    )
    db.commit()
    return persisted_case_ids


def _normalize_csv_rows(csv_text: str) -> tuple[str, list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Parse canonical Context Sentinel CSV or IBM AML HI-Small CSV, stripping ground-truth labels."""
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise SentinelAPIError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="CSV file has no header row.",
        )

    fields = set(reader.fieldnames)
    is_ibm = {"Timestamp", "Account", "Amount Paid"}.issubset(fields)
    is_canonical = {"customer_id", "event_type", "event_time"}.issubset(fields)

    if not is_ibm and not is_canonical:
        raise SentinelAPIError(
            status_code=422,
            code="VALIDATION_ERROR",
            message=(
                "Unsupported CSV columns. Expected canonical Context Sentinel headers "
                "(customer_id, event_type, event_time, amount, ...) or IBM AML HI-Small headers "
                "(Timestamp, Account, Account.1, Amount Paid, ...)."
            ),
            details={"headers": list(reader.fieldnames)},
        )

    detected_format = "ibm_aml_hi_small" if is_ibm else "canonical_context_sentinel"
    rows: list[dict[str, Any]] = []
    gt_labels_by_cid: dict[str, dict[str, Any]] = {}

    for idx, raw in enumerate(reader, start=1):
        if idx > MAX_CSV_ROWS:
            raise SentinelAPIError(
                status_code=422,
                code="VALIDATION_ERROR",
                message=f"CSV exceeds maximum supported limit of {MAX_CSV_ROWS} rows.",
            )

        if is_ibm:
            cid = f"IBM_{str(raw.get('Account', '')).strip()}"
            if not cid or cid == "IBM_":
                continue
            evt_dt = _parse_dt(str(raw.get("Timestamp", "")))
            obs_raw = str(raw.get("Observed At", "") or "").strip()
            obs_dt = _parse_dt(obs_raw) if obs_raw else evt_dt
            cp_raw = str(raw.get("Account.1", "") or "").strip()
            cp_id = f"CP_IBM_{cp_raw}" if cp_raw else None
            amt = max(0.0, float(raw.get("Amount Paid", 0.0) or 0.0))
            fmt = str(raw.get("Payment Format", "wire") or "wire").strip().lower()
            rows.append(
                {
                    "event_id": f"ING_{idx:05d}",
                    "customer_id": cid,
                    "account_id": f"ACCT_{cid}",
                    "device_id": f"DEV_{str(raw.get('From Bank', '000')).strip()}",
                    "ip_id": None,
                    "counterparty_id": cp_id,
                    "event_type": "transfer_out",
                    "amount": round(amt, 2),
                    "currency": str(raw.get("Payment Currency", "USD") or "USD").strip()[:8],
                    "channel": fmt[:24],
                    "country_code": "IN",
                    "city": "Imported",
                    "is_vpn": False,
                    "event_time": evt_dt,
                    "observed_at": obs_dt,
                    "segment": "retail_salaried",
                    "metadata_json": {"source": "ibm_csv", "to_bank": raw.get("To Bank", "")},
                }
            )
            # Strip outcome label from detection stream; retain only for post-hoc eval summary
            if "Is Laundering" in raw and raw["Is Laundering"] != "":
                flagged = _parse_bool(raw["Is Laundering"])
                prev = gt_labels_by_cid.get(cid, {"is_planted_fraud": False})
                gt_labels_by_cid[cid] = {"is_planted_fraud": bool(prev["is_planted_fraud"] or flagged)}
        else:
            cid = str(raw.get("customer_id", "")).strip()
            if not cid:
                continue
            evt_dt = _parse_dt(str(raw.get("event_time", "")))
            obs_raw = str(raw.get("observed_at", "") or "").strip()
            obs_dt = _parse_dt(obs_raw) if obs_raw else evt_dt
            amt = max(0.0, float(raw.get("amount", 0.0) or 0.0))
            dev_id = str(raw.get("device_id", "") or "").strip() or None
            ip_id = str(raw.get("ip_id", "") or "").strip() or None
            cp_id = str(raw.get("counterparty_id", "") or "").strip() or None
            rows.append(
                {
                    "event_id": str(raw.get("event_id", "") or f"ING_{idx:05d}").strip(),
                    "customer_id": cid,
                    "account_id": str(raw.get("account_id", "") or f"ACCT_{cid}").strip(),
                    "device_id": dev_id,
                    "ip_id": ip_id,
                    "counterparty_id": cp_id,
                    "event_type": str(raw.get("event_type", "transfer_out")).strip(),
                    "amount": round(amt, 2),
                    "currency": str(raw.get("currency", "INR") or "INR").strip()[:8],
                    "channel": str(raw.get("channel", "upi") or "upi").strip()[:24],
                    "country_code": str(raw.get("country_code", "IN") or "IN").strip()[:8],
                    "city": str(raw.get("city", "Unknown") or "Unknown").strip()[:64],
                    "is_vpn": _parse_bool(raw.get("is_vpn", False)),
                    "event_time": evt_dt,
                    "observed_at": obs_dt,
                    "segment": str(raw.get("segment", "retail_salaried") or "retail_salaried").strip(),
                    "metadata_json": {"source": "canonical_csv"},
                }
            )
            if "is_fraud" in raw and raw["is_fraud"] != "":
                flagged = _parse_bool(raw["is_fraud"])
                prev = gt_labels_by_cid.get(cid, {"is_planted_fraud": False})
                gt_labels_by_cid[cid] = {"is_planted_fraud": bool(prev["is_planted_fraud"] or flagged)}

    if not rows:
        raise SentinelAPIError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="No valid event rows found in uploaded CSV.",
        )

    return detected_format, rows, gt_labels_by_cid


def run_csv_discovery(
    filename: str,
    csv_text: str,
    *,
    db: Session | None = None,
    actor: User | None = None,
    persist: bool = False,
) -> CsvIngestResponse:
    """Score an unseen CSV ledger cohort using the production behavioral, graph, and ML engines."""
    detected_format, events, gt_labels = _normalize_csv_rows(csv_text)

    customers_clean: dict[str, dict[str, Any]] = {}
    accounts_by_cust: dict[str, dict[str, Any]] = {}
    devices_by_id: dict[str, dict[str, Any]] = {}
    ips_by_id: dict[str, dict[str, Any]] = {}
    cps_by_id: dict[str, dict[str, Any]] = {}

    for e in events:
        cid = e["customer_id"]
        aid = e["account_id"]
        if cid not in customers_clean:
            customers_clean[cid] = {
                "customer_id": cid,
                "full_name": f"Imported {cid}",
                "segment": e["segment"],
                "home_country": "IN",
                "home_city": e["city"],
            }
            accounts_by_cust[cid] = {
                "account_id": aid,
                "customer_id": cid,
                "account_number_masked": f"XXXX-XXXX-{cid[-4:].rjust(4, '0')}",
                "account_type": "savings",
            }
        if e["device_id"] and e["device_id"] not in devices_by_id:
            devices_by_id[e["device_id"]] = {
                "device_id": e["device_id"],
                "os_type": "Imported",
                "device_model": "CSV Device",
                "is_emulator": "emu" in e["device_id"].lower(),
            }
        if e["ip_id"] and e["ip_id"] not in ips_by_id:
            ips_by_id[e["ip_id"]] = {
                "ip_id": e["ip_id"],
                "country_code": e["country_code"],
                "city": e["city"],
                "is_vpn": e["is_vpn"],
                "is_datacenter": False,
            }
        if e["counterparty_id"] and e["counterparty_id"] not in cps_by_id:
            cps_by_id[e["counterparty_id"]] = {
                "counterparty_id": e["counterparty_id"],
                "name": e["counterparty_id"],
                "counterparty_type": "p2p_beneficiary",
                "country_code": e["country_code"],
            }

    cold_start_min = int(os.getenv("COLD_START_MIN_TX", "3"))
    super_limit = int(os.getenv("SUPER_NODE_DEGREE_LIMIT", "15"))

    enriched = compute_point_in_time_event_features(
        customers_clean,
        events,
        devices_by_id=devices_by_id,
        ips_by_id=ips_by_id,
        cold_start_min_tx=cold_start_min,
    )
    beh_cases = aggregate_48h_case_features(customers_clean, enriched, cold_start_min_tx=cold_start_min)
    graph_cases = compute_graph_features_and_subgraphs(
        customers_clean,
        accounts_by_cust,
        devices_by_id,
        ips_by_id,
        cps_by_id,
        [],
        events,
        super_node_degree_limit=super_limit,
    )

    combined = {
        cid: {"customer_id": cid, "features": {**beh_cases[cid]["features"], **graph_cases[cid]["features"]}}
        for cid in customers_clean
    }
    scored = score_and_explain_cases(combined, params=ModelParams(super_node_degree_limit=super_limit))

    enriched_by_cust: dict[str, list[dict[str, Any]]] = {}
    for evt in enriched:
        enriched_by_cust.setdefault(evt["customer_id"], []).append(evt)

    pruned_hubs: set[str] = set()
    ingested_items: list[IngestedCaseItem] = []

    for cid, sc in scored.items():
        beh = beh_cases[cid]
        gr = graph_cases[cid]
        for h in gr["subgraph_json"].get("filtered_super_nodes", []):
            pruned_hubs.add(h["id"])

        w_end = beh["window_end"]
        cust_evts = enriched_by_cust.get(cid, [])
        timeline_items = [
            CaseEventItem(
                event_id=e["event_id"],
                event_type=e["event_type"],
                amount=float(e["amount"]),
                currency=e["currency"],
                channel=e["channel"],
                country_code=e["country_code"],
                city=e["city"],
                device_id=e["device_id"],
                ip_id=e["ip_id"],
                counterparty_id=e["counterparty_id"],
                counterparty_name=e["counterparty_id"],
                is_new_device=bool(e.get("pit_is_new_device")),
                is_new_ip=bool(e.get("pit_is_new_ip")),
                is_new_counterparty=bool(e.get("pit_is_new_counterparty")),
                is_vpn=bool(e.get("pit_is_vpn")),
                event_time=e["_event_dt"],
                observed_at=e["_observed_dt"],
                relative_label=_relative_label(e["_event_dt"], w_end),
                metadata=dict(e.get("metadata_json") or {}),
            )
            for e in cust_evts
        ]

        tags = list(dict.fromkeys(beh["pattern_tags"] + gr["pattern_tags"]))
        case_id = f"CSV_{cid}"
        copilot_raw = generate_case_copilot_summary(
            case_id=case_id,
            customer_id=cid,
            segment=customers_clean[cid]["segment"],
            home_city=customers_clean[cid]["home_city"],
            risk_score=sc["risk_score"],
            risk_tier=sc["risk_tier"],
            rule_score=sc["rule_score"],
            behavior_score=sc["behavior_score"],
            graph_score=sc["graph_score"],
            isolation_score=sc["isolation_score"],
            pattern_tags=tags,
            top_reasons=sc["top_reasons"],
            feature_vector=combined[cid]["features"],
            timeline=[t.model_dump() for t in timeline_items],
            subgraph=gr["subgraph_json"],
        )

        ingested_items.append(
            IngestedCaseItem(
                case_id=case_id,
                customer_id=cid,
                segment=customers_clean[cid]["segment"],
                risk_score=sc["risk_score"],
                risk_tier=sc["risk_tier"],  # type: ignore[arg-type]
                rule_score=sc["rule_score"],
                behavior_score=sc["behavior_score"],
                graph_score=sc["graph_score"],
                isolation_score=sc["isolation_score"],
                pattern_tags=tags,
                top_reasons=[TopReason(**r) for r in sc["top_reasons"]],
                event_count_48h=beh["event_count_48h"],
                total_outbound_48h=beh["total_outbound_48h"],
                timeline=timeline_items,
                subgraph=SubgraphPayload(**gr["subgraph_json"]),
                copilot_summary=CopilotSummary(**copilot_raw),
            )
        )

    ingested_items.sort(key=lambda item: (-item.risk_score, item.case_id))
    delayed_cnt = sum(
        1 for e in events if (e["observed_at"] - e["event_time"]).total_seconds() >= 60
    )

    eval_summary = None
    if gt_labels:
        positives = sum(1 for v in gt_labels.values() if v["is_planted_fraud"])
        flagged_high_med = sum(
            1
            for item in ingested_items
            if item.risk_score >= 45.0 and gt_labels.get(item.customer_id, {}).get("is_planted_fraud")
        )
        eval_summary = {
            "labeled_customers": len(gt_labels),
            "labeled_fraud_customers": positives,
            "flagged_true_positives": flagged_high_med,
        }

    persisted_case_ids: list[str] = []
    if persist and db is not None and actor is not None:
        persisted_case_ids = _persist_ingested_cases(
            db,
            filename=filename,
            detected_format=detected_format,
            actor=actor,
            customers_clean=customers_clean,
            accounts_by_cust=accounts_by_cust,
            devices_by_id=devices_by_id,
            ips_by_id=ips_by_id,
            cps_by_id=cps_by_id,
            enriched_by_cust=enriched_by_cust,
            beh_cases=beh_cases,
            graph_cases=graph_cases,
            combined=combined,
            scored=scored,
            ingested_items=ingested_items,
        )

    return CsvIngestResponse(
        filename=filename,
        detected_format=detected_format,
        total_rows=len(events),
        unique_customers=len(customers_clean),
        delayed_observation_events=delayed_cnt,
        super_nodes_pruned=sorted(pruned_hubs),
        persisted_to_db=bool(persisted_case_ids),
        persisted_case_ids=persisted_case_ids,
        cases=ingested_items,
        eval_summary=eval_summary,
    )


@router.get("/sample-csv", response_class=PlainTextResponse)
def get_sample_unseen_csv(_user: User = Depends(get_current_user)) -> PlainTextResponse:
    """Return the built-in unseen sample ledger CSV for quick demonstration."""
    if not SAMPLE_CSV_PATH.exists():
        raise SentinelAPIError(
            status_code=404,
            code="RESOURCE_NOT_FOUND",
            message="Sample CSV file not found.",
        )
    return PlainTextResponse(SAMPLE_CSV_PATH.read_text(encoding="utf-8"), media_type="text/csv")


@router.post("/csv", response_model=CsvIngestResponse)
@limiter.limit("20/minute")
async def ingest_csv_ledger(
    request: Request,
    file: UploadFile = File(...),
    persist: bool = Query(default=False, description="Persist scored CSV cases into live PostgreSQL queue"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CsvIngestResponse:
    """Upload and score an unseen CSV transaction/telemetry ledger (in-memory or persisted to queue)."""
    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise SentinelAPIError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Uploaded CSV exceeds 8 MB size limit.",
        )
    try:
        csv_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SentinelAPIError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="CSV file must be UTF-8 encoded.",
        ) from exc

    return run_csv_discovery(
        file.filename or "uploaded.csv",
        csv_text,
        db=db,
        actor=current_user,
        persist=persist,
    )


@router.delete("/csv-cases")
def clear_unreviewed_csv_cases(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Remove only unreviewed CSV-imported cases (those with zero audit_logs entries)."""
    audited_case_ids = {
        row for row in db.scalars(select(AuditLog.case_id).where(AuditLog.case_id.is_not(None))).all()
    }
    csv_customers = db.scalars(select(Customer).where(Customer.scenario_tag == "csv_import")).all()
    removable_cids: list[str] = []
    removable_case_ids: list[str] = []
    preserved = 0
    for cust in csv_customers:
        c = cust.case
        if c is not None and c.case_id in audited_case_ids:
            preserved += 1
            continue
        removable_cids.append(cust.customer_id)
        if c is not None:
            removable_case_ids.append(c.case_id)

    if removable_case_ids:
        db.execute(delete(Case).where(Case.case_id.in_(removable_case_ids)))
    if removable_cids:
        db.execute(delete(Event).where(Event.customer_id.in_(removable_cids)))
        db.execute(delete(Account).where(Account.customer_id.in_(removable_cids)))
        db.execute(delete(Customer).where(Customer.customer_id.in_(removable_cids)))

    removed = len(removable_cids)
    db.add(
        AuditLog(
            case_id=None,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="CSV_CLEANUP",
            reason=f"Cleared {removed} unreviewed CSV-imported customer(s); preserved {preserved} audited case(s)",
            after_state={"removed": removed, "preserved_audited": preserved},
            created_at=utcnow(),
        )
    )
    db.commit()
    return {"removed": removed, "preserved_audited": preserved}
