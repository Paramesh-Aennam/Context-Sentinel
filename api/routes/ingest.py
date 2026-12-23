"""Unseen CSV ledger ingestion endpoint (supports Context Sentinel CSV and IBM AML HI-Small)."""

from __future__ import annotations

import csv
import io
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import PlainTextResponse

from api.auth import SentinelAPIError, get_current_user
from api.limiter import limiter
from api.models import User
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


def run_csv_discovery(filename: str, csv_text: str) -> CsvIngestResponse:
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

    return CsvIngestResponse(
        filename=filename,
        detected_format=detected_format,
        total_rows=len(events),
        unique_customers=len(customers_clean),
        delayed_observation_events=delayed_cnt,
        super_nodes_pruned=sorted(pruned_hubs),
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
    _user: User = Depends(get_current_user),
) -> CsvIngestResponse:
    """Upload and score an unseen CSV transaction/telemetry ledger in-memory."""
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

    return run_csv_discovery(file.filename or "uploaded.csv", csv_text)
