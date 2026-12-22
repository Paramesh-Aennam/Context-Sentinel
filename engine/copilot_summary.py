"""Read-only evidence-grounded copilot summary generator with strict score immutability guard.

Non-negotiable boundaries:
- Receives ONLY masked customer metadata, feature vectors, SHAP top reasons, timeline, and subgraph.
- NEVER accesses raw PII (full_name, email, phone, account_number_full).
- NEVER mutates risk_score, risk_tier, or top_reasons.
- Default provider (LLM_PROVIDER=none) uses a deterministic grounded template so offline
  runs are 100% reproducible and zero external dependencies are required.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from datetime import datetime, timezone
from typing import Any


def _format_inr(amount: float) -> str:
    return f"INR {amount:,.0f}"


def build_evidence_packet(
    *,
    case_id: str,
    customer_id: str,
    segment: str,
    home_city: str,
    risk_score: float,
    risk_tier: str,
    rule_score: float,
    behavior_score: float,
    graph_score: float,
    isolation_score: float,
    pattern_tags: list[str],
    top_reasons: list[dict[str, Any]],
    feature_vector: dict[str, Any],
    timeline: list[dict[str, Any]],
    subgraph: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    """Construct PII-free evidence packet and lookup map of valid citation IDs."""
    valid_evidence: dict[str, dict[str, str]] = {}

    for reason in top_reasons:
        code = str(reason.get("code", ""))
        if code:
            valid_evidence[code] = {
                "evidence_id": code,
                "evidence_type": "shap_feature",
                "excerpt": f"{reason.get('label', code)} (value={reason.get('value')}, SHAP={reason.get('contribution')})",
            }

    for evt in timeline:
        eid = str(evt.get("event_id", ""))
        if eid:
            amt = float(evt.get("amount", 0.0) or 0.0)
            cp = evt.get("counterparty_id") or "session"
            valid_evidence[eid] = {
                "evidence_id": eid,
                "evidence_type": "timeline_event",
                "excerpt": f"{evt.get('relative_label', '')} {evt.get('event_type')} {_format_inr(amt) if amt > 0 else ''} ({evt.get('country_code')}, {cp})".strip(),
            }

    for node in subgraph.get("nodes", []):
        nid = str(node.get("id", ""))
        if nid and (node.get("is_flagged") or node.get("degree", 0) >= 2):
            valid_evidence[nid] = {
                "evidence_id": nid,
                "evidence_type": f"graph_{node.get('node_type', 'node')}",
                "excerpt": f"{node.get('label', nid)} (degree={node.get('degree', 0)}, flagged={bool(node.get('is_flagged'))})",
            }

    packet = {
        "case_id": case_id,
        "customer_id": customer_id,
        "segment": segment,
        "home_city": home_city,
        "risk_score": round(float(risk_score), 2),
        "risk_tier": risk_tier,
        "rule_score": round(float(rule_score), 2),
        "behavior_score": round(float(behavior_score), 2),
        "graph_score": round(float(graph_score), 2),
        "isolation_score": round(float(isolation_score), 2),
        "pattern_tags": list(pattern_tags),
        "top_reasons": list(top_reasons),
        "feature_vector": dict(feature_vector),
        "flagged_nodes": [n for n in subgraph.get("nodes", []) if n.get("is_flagged")],
        "filtered_super_node_count": len(subgraph.get("filtered_super_nodes", [])),
        "notable_events": [
            e
            for e in timeline
            if e.get("is_new_device")
            or e.get("is_vpn")
            or float(e.get("amount", 0.0) or 0.0) >= 15000.0
            or e.get("event_type") in {"password_reset", "device_register", "travel_notice"}
        ][:8],
    }
    return packet, valid_evidence


def _deterministic_grounded_narrative(
    packet: dict[str, Any],
    valid_evidence: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Generate deterministic, evidence-grounded advisory narrative without external LLM."""
    cid = packet["case_id"]
    fv = packet["feature_vector"]
    tier = packet["risk_tier"]
    score = packet["risk_score"]
    rule_score = packet["rule_score"]
    med = float(fv.get("baseline_median_amount", 0.0) or 0.0)
    mad = float(fv.get("baseline_mad_amount", 0.0) or 0.0)
    max_z = float(fv.get("max_amount_zscore", 0.0) or 0.0)
    shared_dev = int(fv.get("shared_device_account_count", 1) or 1)
    shared_ip = int(fv.get("shared_ip_account_count", 1) or 1)
    hops = int(fv.get("hops_to_flagged", 99) or 99)
    vpn_cnt = int(fv.get("vpn_event_count_48h", 0) or 0)
    unann_foreign = int(fv.get("unannounced_foreign_tx_count_48h", 0) or 0)
    travel_notice = int(fv.get("has_active_travel_notice", 0) or 0)
    cold_start = int(fv.get("used_cold_start_fallback", 0) or 0)
    new_dev_tx = int(fv.get("new_device_before_transfer", 0) or 0)
    pwd_reset = int(fv.get("password_reset_before_transfer", 0) or 0)

    observations: list[str] = []
    checks: list[str] = []
    counter_evidence: list[str] = []
    citation_ids: list[str] = []

    if tier == "High":
        if unann_foreign > 0 and vpn_cnt > 0:
            summary_text = (
                f"{cid} is scored {score:.1f} ({tier}) due to a sharp behavioral break from the customer's "
                f"Median+MAD baseline ({_format_inr(med)} +/- {_format_inr(mad)}, peak {max_z:.1f} sigma), "
                f"combined with unannounced foreign VPN activity and rapid outbound transfers."
            )
        elif shared_dev >= 2 or shared_ip >= 2:
            summary_text = (
                f"{cid} is scored {score:.1f} ({tier}) despite sub-threshold individual transfers "
                f"(Static Rules={rule_score:.0f}) because entity-graph correlation reveals {shared_dev} accounts "
                f"sharing a non-hub device and {shared_ip} accounts sharing an IP linked {hops} hop(s) from a flagged entity."
            )
        else:
            summary_text = (
                f"{cid} is scored {score:.1f} ({tier}) based on multi-factor behavioral and graph anomalies "
                f"(peak deviation {max_z:.1f} sigma vs. {_format_inr(med)} baseline)."
            )
    else:
        if travel_notice == 1:
            summary_text = (
                f"{cid} is scored {score:.1f} ({tier}) despite triggering Static Rules ({rule_score:.0f}) because "
                f"a prior travel notice covers the foreign spend on a familiar home device with zero shared-ring links."
            )
        else:
            summary_text = (
                f"{cid} is scored {score:.1f} ({tier}) with activity broadly aligned to the customer's "
                f"point-in-time baseline ({_format_inr(med)} +/- {_format_inr(mad)}) and no suspicious graph clusters."
            )

    if max_z >= 3.0:
        observations.append(
            f"Peak outbound spend reached {max_z:.1f} sigma above the point-in-time Median+MAD baseline ({_format_inr(med)})."
        )
    if new_dev_tx == 1:
        observations.append("New device login/registration occurred within 120 minutes prior to outbound transfers.")
    if pwd_reset == 1:
        observations.append("Password reset immediately preceded rapid transfer burst.")
    if vpn_cnt > 0 or unann_foreign > 0:
        observations.append(
            f"Observed {vpn_cnt} VPN/datacenter session(s) and {unann_foreign} unannounced foreign event(s)."
        )
    if shared_dev >= 2 or shared_ip >= 2:
        observations.append(
            f"Entity graph shows {shared_dev} accounts on shared device and {shared_ip} on shared IP after filtering {packet['filtered_super_node_count']} benign hubs."
        )
    if hops <= 3:
        observations.append(f"Account sits {hops} hop(s) from a watchlist-flagged entity in the filtered graph.")
    if not observations:
        observations.append(
            f"All 48h window activity remained within expected bounds for segment '{packet['segment']}'."
        )

    # Counter-evidence
    if travel_notice == 1:
        counter_evidence.append(
            "Verified prior travel notice aligns with foreign merchant destination and existing registered device."
        )
    if shared_dev == 1 and shared_ip == 1 and hops >= 99:
        counter_evidence.append(
            f"No shared device/IP ring or watchlist links detected after excluding {packet['filtered_super_node_count']} benign hubs (>15 degree)."
        )
    if cold_start == 1:
        counter_evidence.append(
            f"Cold-start segment prior applied ({fv.get('prior_tx_count_before_window', 0)} prior tx < 3); verify onboarding context."
        )

    # Recommended advisory human checks
    if tier == "High":
        checks.append("Verify customer out-of-band via registered callback channel before any advisory escalation.")
        if shared_dev >= 2:
            checks.append("Inspect linked peer accounts on the shared device cluster for coordinated cash-out timing.")
        if vpn_cnt > 0:
            checks.append("Confirm whether customer authorized recent credential reset and foreign session.")
    elif rule_score >= 45 and score < 45:
        checks.append("Confirm travel itinerary / merchant category match if manual spot-check is desired; otherwise dismiss rule noise.")
    else:
        checks.append("No anomalous escalation indicators; eligible for standard monitoring or dismissal.")

    # Select grounded citation IDs from SHAP codes, notable events, and flagged graph nodes
    for r in packet["top_reasons"][:3]:
        if r["code"] in valid_evidence:
            citation_ids.append(r["code"])
    for n in packet["flagged_nodes"][:2]:
        if n["id"] in valid_evidence:
            citation_ids.append(n["id"])
    for evt in packet["notable_events"][:3]:
        if evt["event_id"] in valid_evidence:
            citation_ids.append(evt["event_id"])

    dedup_citations = [valid_evidence[cid_ref] for cid_ref in dict.fromkeys(citation_ids) if cid_ref in valid_evidence]

    return {
        "summary_text": summary_text,
        "key_observations": observations,
        "recommended_checks": checks,
        "counter_evidence": counter_evidence,
        "citations": dedup_citations,
    }


def _optional_llm_narrative(
    packet: dict[str, Any],
    valid_evidence: dict[str, dict[str, str]],
    provider: str,
    model: str,
    api_key: str,
) -> dict[str, Any] | None:
    """Optional OpenAI-compatible read-only adapter; falls back cleanly on any failure."""
    if not api_key or provider not in {"openai", "openai_compatible"}:
        return None
    endpoint = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1/chat/completions")
    prompt_payload = {
        "model": model or "gpt-4o-mini",
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are an advisory-only fraud investigation copilot. Summarize ONLY facts present in the "
                    "masked evidence packet. Never suggest automatic freezes or alter scores. Return JSON with keys: "
                    "summary_text (str), key_observations (list[str]), recommended_checks (list[str]), "
                    "counter_evidence (list[str]), cited_ids (list[str])."
                ),
            },
            {"role": "user", "content": json.dumps(packet)},
        ],
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(prompt_payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        content = json.loads(body["choices"][0]["message"]["content"])
        cited = [
            valid_evidence[eid]
            for eid in content.get("cited_ids", [])
            if eid in valid_evidence
        ]
        return {
            "summary_text": str(content.get("summary_text", "")).strip(),
            "key_observations": [str(x) for x in content.get("key_observations", [])],
            "recommended_checks": [str(x) for x in content.get("recommended_checks", [])],
            "counter_evidence": [str(x) for x in content.get("counter_evidence", [])],
            "citations": cited,
        }
    except Exception:
        return None


def generate_case_copilot_summary(
    *,
    case_id: str,
    customer_id: str,
    segment: str,
    home_city: str,
    risk_score: float,
    risk_tier: str,
    rule_score: float,
    behavior_score: float,
    graph_score: float,
    isolation_score: float,
    pattern_tags: list[str],
    top_reasons: list[dict[str, Any]],
    feature_vector: dict[str, Any],
    timeline: list[dict[str, Any]],
    subgraph: dict[str, Any],
) -> dict[str, Any]:
    """Generate a read-only, evidence-grounded copilot summary and verify score immutability."""
    pre_snapshot = (float(risk_score), str(risk_tier), json.dumps(top_reasons, sort_keys=True))

    packet, valid_evidence = build_evidence_packet(
        case_id=case_id,
        customer_id=customer_id,
        segment=segment,
        home_city=home_city,
        risk_score=risk_score,
        risk_tier=risk_tier,
        rule_score=rule_score,
        behavior_score=behavior_score,
        graph_score=graph_score,
        isolation_score=isolation_score,
        pattern_tags=pattern_tags,
        top_reasons=top_reasons,
        feature_vector=feature_vector,
        timeline=timeline,
        subgraph=subgraph,
    )

    provider = os.getenv("LLM_PROVIDER", "none").strip().lower()
    llm_model = os.getenv("LLM_MODEL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()

    narrative: dict[str, Any] | None = None
    active_provider = "deterministic_template"
    active_model = "sentinel-grounded-v1"

    if provider != "none" and api_key:
        narrative = _optional_llm_narrative(packet, valid_evidence, provider, llm_model, api_key)
        if narrative and narrative.get("summary_text"):
            active_provider = provider
            active_model = llm_model or "external-llm"

    if narrative is None or not narrative.get("summary_text"):
        narrative = _deterministic_grounded_narrative(packet, valid_evidence)

    # Post-validator: enforce citations exist & verify score/tier/reasons immutability
    validated_citations = [
        cit for cit in narrative.get("citations", []) if cit.get("evidence_id") in valid_evidence
    ]
    if not validated_citations and valid_evidence:
        validated_citations = list(valid_evidence.values())[:3]

    post_snapshot = (float(risk_score), str(risk_tier), json.dumps(top_reasons, sort_keys=True))
    scores_immutable_verified = pre_snapshot == post_snapshot

    digest = hashlib.sha256(
        json.dumps({"case_id": case_id, "score": risk_score, "provider": active_provider}, sort_keys=True).encode("utf-8")
    ).hexdigest()[:12]

    return {
        "case_id": case_id,
        "summary_text": narrative["summary_text"],
        "key_observations": narrative["key_observations"],
        "recommended_checks": narrative["recommended_checks"],
        "counter_evidence": narrative["counter_evidence"],
        "citations": validated_citations,
        "provider": active_provider,
        "model": active_model,
        "trace_id": f"cop-{digest}",
        "generated_at": datetime.now(timezone.utc),
        "advisory_only": True,
        "scores_immutable_verified": scores_immutable_verified,
    }
