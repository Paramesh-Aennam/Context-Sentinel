"""Point-in-time behavioral feature engine with Median+MAD baselines and 48h aggregation.

Strictly enforces zero lookahead bias:
- Events are processed in ascending chronological order (event_time, event_id).
- Features for an event at time t use ONLY events strictly prior to t.
- Segment cold-start fallback activates when prior_tx_count < cold_start_min_tx (default 3).
- Evaluation ground-truth labels are NEVER accessed by this module.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

import numpy as np

MONETARY_OUTBOUND_TYPES = {"transfer_out", "card_purchase", "atm_withdrawal"}

SEGMENT_DEFAULT_PRIORS: dict[str, tuple[float, float]] = {
    "retail_salaried": (2800.0, 900.0),
    "affluent_professional": (17500.0, 5500.0),
    "sme_merchant": (42000.0, 14000.0),
    "student_digital": (1200.0, 450.0),
}


def _ensure_dt(val: datetime | str) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(val)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_median_mad(values: list[float], min_spread: float = 300.0) -> tuple[float, float]:
    """Compute robust Median and scaled MAD (1.4826 * MAD) with stability floor."""
    if not values:
        return 0.0, min_spread
    med = float(median(values))
    deviations = [abs(v - med) for v in values]
    raw_mad = float(median(deviations)) if deviations else 0.0
    scaled_mad = max(1.4826 * raw_mad, 0.25 * max(med, 500.0), min_spread)
    return round(med, 4), round(scaled_mad, 4)


def compute_point_in_time_event_features(
    customers_by_id: dict[str, dict[str, Any]],
    events: list[dict[str, Any]],
    devices_by_id: dict[str, dict[str, Any]] | None = None,
    ips_by_id: dict[str, dict[str, Any]] | None = None,
    cold_start_min_tx: int = 3,
    cutoff_time: datetime | None = None,
) -> list[dict[str, Any]]:
    """Compute strictly chronological point-in-time behavioral features for every event."""
    devices_by_id = devices_by_id or {}
    ips_by_id = ips_by_id or {}

    normalized: list[dict[str, Any]] = []
    for raw in events:
        evt_dt = _ensure_dt(raw["event_time"])
        if cutoff_time is not None and evt_dt > _ensure_dt(cutoff_time):
            continue
        item = dict(raw)
        item["_event_dt"] = evt_dt
        item["_observed_dt"] = _ensure_dt(raw["observed_at"]) if raw.get("observed_at") else evt_dt
        normalized.append(item)

    normalized.sort(key=lambda e: (e["_event_dt"], e["event_id"]))

    cust_amounts: dict[str, list[float]] = {}
    segment_amounts: dict[str, list[float]] = {}
    seen_devices: dict[str, set[str]] = {}
    seen_ips: dict[str, set[str]] = {}
    seen_counterparties: dict[str, set[str]] = {}
    travel_notices: dict[str, list[tuple[str, datetime]]] = {}
    recent_sec_events: dict[str, deque[tuple[datetime, str]]] = {}
    rolling_24h_tx: dict[str, deque[tuple[datetime, float]]] = {}

    enriched: list[dict[str, Any]] = []

    for evt in normalized:
        cid = evt["customer_id"]
        cust = customers_by_id[cid]
        segment = cust.get("segment", "retail_salaried")
        home_country = cust.get("home_country", "IN")
        evt_dt: datetime = evt["_event_dt"]
        evt_type = evt["event_type"]
        amount = float(evt.get("amount", 0.0) or 0.0)

        prior_amts = cust_amounts.setdefault(cid, [])
        seg_amts = segment_amounts.setdefault(segment, [])
        dev_set = seen_devices.setdefault(cid, set())
        ip_set = seen_ips.setdefault(cid, set())
        cp_set = seen_counterparties.setdefault(cid, set())
        notices = travel_notices.setdefault(cid, [])
        sec_q = recent_sec_events.setdefault(cid, deque())
        tx_q = rolling_24h_tx.setdefault(cid, deque())

        # Prune rolling queues strictly relative to evt_dt
        sec_cutoff = evt_dt - timedelta(minutes=120)
        while sec_q and sec_q[0][0] < sec_cutoff:
            sec_q.popleft()

        tx_cutoff = evt_dt - timedelta(hours=24)
        while tx_q and tx_q[0][0] < tx_cutoff:
            tx_q.popleft()

        prior_tx_count = len(prior_amts)
        if prior_tx_count >= cold_start_min_tx:
            baseline_med, baseline_mad = compute_median_mad(prior_amts)
            used_cold_start = False
        else:
            used_cold_start = True
            if len(seg_amts) >= cold_start_min_tx:
                baseline_med, baseline_mad = compute_median_mad(seg_amts)
            else:
                baseline_med, baseline_mad = SEGMENT_DEFAULT_PRIORS.get(segment, (2800.0, 900.0))

        is_outbound_monetary = evt_type in MONETARY_OUTBOUND_TYPES and amount > 0
        amount_zscore = (
            max(0.0, (amount - baseline_med) / baseline_mad) if is_outbound_monetary else 0.0
        )

        # Novelty flags strictly from prior seen entities
        dev_id = evt.get("device_id")
        ip_id = evt.get("ip_id")
        cp_id = evt.get("counterparty_id")

        # Note: if customer has prior events, an unseen device/IP is genuinely new;
        # on the very first observed event for a customer, treat their initial device/IP as onboarding baseline.
        has_prior_history = len(dev_set) > 0
        pit_is_new_device = bool(dev_id and has_prior_history and dev_id not in dev_set)
        pit_is_new_ip = bool(ip_id and len(ip_set) > 0 and ip_id not in ip_set)
        pit_is_new_counterparty = bool(cp_id and cp_id not in cp_set)

        dev_meta = devices_by_id.get(dev_id, {}) if dev_id else {}
        ip_meta = ips_by_id.get(ip_id, {}) if ip_id else {}

        pit_is_vpn = bool(evt.get("is_vpn") or ip_meta.get("is_vpn"))
        pit_is_datacenter = bool(ip_meta.get("is_datacenter"))
        pit_is_emulator = bool(dev_meta.get("is_emulator"))
        country_code = evt.get("country_code", home_country)
        pit_is_foreign = country_code != home_country

        # Active prior travel notice covering this country within 7 days before evt_dt
        notice_cutoff = evt_dt - timedelta(days=7)
        pit_has_travel_notice = any(
            n_country == country_code and notice_cutoff <= n_time <= evt_dt
            for n_country, n_time in notices
        )

        # Sequence checks: new device/register or password reset within 120 mins before transfer
        has_recent_new_dev_or_reg = any(
            kind in {"device_register", "new_device_login"} for _, kind in sec_q
        )
        has_recent_pwd_reset = any(kind == "password_reset" for _, kind in sec_q)

        pit_new_device_before_transfer = bool(
            is_outbound_monetary and (has_recent_new_dev_or_reg or pit_is_new_device)
        )
        pit_password_reset_before_transfer = bool(is_outbound_monetary and has_recent_pwd_reset)

        rolling_count = len(tx_q) + (1 if is_outbound_monetary else 0)
        rolling_vol = sum(v for _, v in tx_q) + (amount if is_outbound_monetary else 0.0)

        enriched.append(
            {
                **evt,
                "pit_prior_tx_count": prior_tx_count,
                "pit_used_cold_start": used_cold_start,
                "pit_baseline_median": round(baseline_med, 2),
                "pit_baseline_mad": round(baseline_mad, 2),
                "pit_amount_zscore": round(amount_zscore, 4),
                "pit_rolling_24h_count": rolling_count,
                "pit_rolling_24h_volume": round(rolling_vol, 2),
                "pit_is_new_device": pit_is_new_device,
                "pit_is_new_ip": pit_is_new_ip,
                "pit_is_new_counterparty": pit_is_new_counterparty,
                "pit_is_vpn": pit_is_vpn,
                "pit_is_datacenter": pit_is_datacenter,
                "pit_is_emulator": pit_is_emulator,
                "pit_is_foreign": pit_is_foreign,
                "pit_has_travel_notice": pit_has_travel_notice,
                "pit_new_device_before_transfer": pit_new_device_before_transfer,
                "pit_password_reset_before_transfer": pit_password_reset_before_transfer,
            }
        )

        # Strictly AFTER feature extraction, update historical state for future timestamps
        if is_outbound_monetary:
            prior_amts.append(amount)
            seg_amts.append(amount)
            tx_q.append((evt_dt, amount))

        if dev_id:
            if pit_is_new_device:
                sec_q.append((evt_dt, "new_device_login"))
            dev_set.add(dev_id)
        if ip_id:
            ip_set.add(ip_id)
        if cp_id:
            cp_set.add(cp_id)

        if evt_type == "travel_notice":
            notices.append((country_code, evt_dt))
        elif evt_type in {"device_register", "password_reset"}:
            sec_q.append((evt_dt, evt_type))

    return enriched


def aggregate_48h_case_features(
    customers_by_id: dict[str, dict[str, Any]],
    enriched_events: list[dict[str, Any]],
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    cold_start_min_tx: int = 3,
) -> dict[str, dict[str, Any]]:
    """Aggregate chronological point-in-time event features into a 48h case summary per customer."""
    if not enriched_events:
        raise ValueError("Cannot aggregate 48h case features from an empty event stream.")

    all_dts = [e["_event_dt"] if "_event_dt" in e else _ensure_dt(e["event_time"]) for e in enriched_events]
    w_end = _ensure_dt(window_end) if window_end is not None else max(all_dts)
    w_start = _ensure_dt(window_start) if window_start is not None else (w_end - timedelta(hours=48))

    prior_tx_counts: dict[str, int] = {cid: 0 for cid in customers_by_id}
    prior_amounts_map: dict[str, list[float]] = {cid: [] for cid in customers_by_id}
    seg_prior_map: dict[str, list[float]] = {}
    window_events_by_cust: dict[str, list[dict[str, Any]]] = {cid: [] for cid in customers_by_id}

    for evt in enriched_events:
        cid = evt["customer_id"]
        if cid not in customers_by_id:
            continue
        evt_dt = evt["_event_dt"] if "_event_dt" in evt else _ensure_dt(evt["event_time"])
        is_outbound = evt["event_type"] in MONETARY_OUTBOUND_TYPES and float(evt.get("amount", 0.0) or 0.0) > 0
        if evt_dt < w_start:
            if is_outbound:
                amt = float(evt["amount"])
                prior_tx_counts[cid] += 1
                prior_amounts_map[cid].append(amt)
                seg = customers_by_id[cid].get("segment", "retail_salaried")
                seg_prior_map.setdefault(seg, []).append(amt)
        elif w_start <= evt_dt <= w_end:
            window_events_by_cust[cid].append(evt)

    aggregated: dict[str, dict[str, Any]] = {}
    for cid, cust in customers_by_id.items():
        win_evts = window_events_by_cust[cid]
        prior_cnt = prior_tx_counts[cid]
        seg = cust.get("segment", "retail_salaried")
        if prior_cnt >= cold_start_min_tx:
            base_med, base_mad = compute_median_mad(prior_amounts_map[cid])
            cold_start_flag = 0
        else:
            cold_start_flag = 1
            seg_vals = seg_prior_map.get(seg, [])
            if len(seg_vals) >= cold_start_min_tx:
                base_med, base_mad = compute_median_mad(seg_vals)
            else:
                base_med, base_mad = SEGMENT_DEFAULT_PRIORS.get(seg, (2800.0, 900.0))

        monetary_evts = [
            e for e in win_evts
            if e["event_type"] in MONETARY_OUTBOUND_TYPES and float(e.get("amount", 0.0) or 0.0) > 0
        ]
        outbound_amounts = [float(e["amount"]) for e in monetary_evts]
        zscores = [float(e["pit_amount_zscore"]) for e in monetary_evts]

        new_device_cnt = sum(1 for e in win_evts if e.get("pit_is_new_device"))
        new_ip_cnt = sum(1 for e in win_evts if e.get("pit_is_new_ip"))
        new_cp_cnt = sum(1 for e in win_evts if e.get("pit_is_new_counterparty"))
        vpn_cnt = sum(1 for e in win_evts if e.get("pit_is_vpn") or e.get("pit_is_datacenter"))
        foreign_cnt = sum(
            1 for e in win_evts if e.get("pit_is_foreign") and e["event_type"] != "travel_notice"
        )
        unannounced_foreign_cnt = sum(
            1
            for e in win_evts
            if e.get("pit_is_foreign")
            and e["event_type"] != "travel_notice"
            and not e.get("pit_has_travel_notice")
        )
        has_travel_notice = 1 if any(e.get("pit_has_travel_notice") for e in win_evts) else 0
        new_dev_before_tx = 1 if any(e.get("pit_new_device_before_transfer") for e in win_evts) else 0
        pwd_reset_before_tx = 1 if any(e.get("pit_password_reset_before_transfer") for e in win_evts) else 0
        emulator_cnt = sum(1 for e in win_evts if e.get("pit_is_emulator"))

        max_vel_24h = max((int(e.get("pit_rolling_24h_count", 0)) for e in win_evts), default=0)
        max_out_24h = max((float(e.get("pit_rolling_24h_volume", 0.0)) for e in win_evts), default=0.0)
        total_out_48h = round(sum(outbound_amounts), 2)
        max_amt_48h = round(max(outbound_amounts, default=0.0), 2)
        max_z = round(max(zscores, default=0.0), 4)
        mean_z = round(float(np.mean(zscores)) if zscores else 0.0, 4)

        pattern_tags: list[str] = []
        if new_dev_before_tx and unannounced_foreign_cnt > 0 and vpn_cnt > 0:
            pattern_tags.append("ato_intl_burst")
        if new_dev_before_tx:
            pattern_tags.append("new_device_transfer")
        if pwd_reset_before_tx:
            pattern_tags.append("post_reset_burst")
        if has_travel_notice and foreign_cnt > 0:
            pattern_tags.append("declared_travel")
        if cold_start_flag:
            pattern_tags.append("cold_start_segment_prior")
        if max_z >= 4.0:
            pattern_tags.append("amount_outlier")

        features = {
            "max_amount_zscore": max_z,
            "mean_amount_zscore": mean_z,
            "max_velocity_24h": max_vel_24h,
            "max_outbound_24h": round(max_out_24h, 2),
            "new_device_count_48h": new_device_cnt,
            "new_ip_count_48h": new_ip_cnt,
            "new_counterparty_count_48h": new_cp_cnt,
            "vpn_event_count_48h": vpn_cnt,
            "foreign_tx_count_48h": foreign_cnt,
            "unannounced_foreign_tx_count_48h": unannounced_foreign_cnt,
            "has_active_travel_notice": has_travel_notice,
            "new_device_before_transfer": new_dev_before_tx,
            "password_reset_before_transfer": pwd_reset_before_tx,
            "emulator_event_count_48h": emulator_cnt,
            "used_cold_start_fallback": cold_start_flag,
            "prior_tx_count_before_window": prior_cnt,
            "baseline_median_amount": round(base_med, 2),
            "baseline_mad_amount": round(base_mad, 2),
            "max_amount_48h": max_amt_48h,
            "outbound_tx_count_48h": len(monetary_evts),
        }

        aggregated[cid] = {
            "customer_id": cid,
            "window_start": w_start,
            "window_end": w_end,
            "event_count_48h": len(win_evts),
            "total_outbound_48h": total_out_48h,
            "features": features,
            "pattern_tags": pattern_tags,
        }

    return aggregated
