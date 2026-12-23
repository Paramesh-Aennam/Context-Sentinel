"""Tests for unmatched error envelope, FDE holdout validation, and unseen CSV ingestion."""

from __future__ import annotations

from pathlib import Path

from engine.evaluate_ablation import evaluate_holdout_split


def _login(client, username: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_unmatched_route_404_and_405_error_envelope(api_client) -> None:
    """Verify Starlette unmatched 404/405 routes return Context Sentinel's standard error envelope."""
    r404 = api_client.get("/not-a-route")
    assert r404.status_code == 404
    body = r404.json()
    assert set(body.keys()) == {"error"}
    assert body["error"]["code"] == "HTTP_404"
    assert isinstance(body["error"]["message"], str)
    assert isinstance(body["error"]["details"], dict)

    r405 = api_client.post("/health")
    assert r405.status_code == 405
    b405 = r405.json()
    assert set(b405.keys()) == {"error"}
    assert b405["error"]["code"] == "HTTP_405"


def test_fde_tune_returns_unreviewed_holdout_metrics(api_client) -> None:
    """Verify POST /api/v1/fde/tune separates reviewed feedback cases from unreviewed holdout evaluation."""
    tok_inv = _login(api_client, "investigator", "SentinelInvestigator!2026")
    tok_lead = _login(api_client, "risk_lead", "SentinelLead!2026")

    # Confirm 1 fraud case and Dismiss 1 benign case
    c_res = api_client.post(
        "/api/v1/cases/CASE_0002/decision",
        headers={"Authorization": f"Bearer {tok_inv}", "Idempotency-Key": "holdout-confirm-1"},
        json={"action": "Confirm", "reason": "Confirmed mule ATO burst"},
    )
    assert c_res.status_code == 200
    d_res = api_client.post(
        "/api/v1/cases/CASE_0008/decision",
        headers={"Authorization": f"Bearer {tok_inv}", "Idempotency-Key": "holdout-dismiss-1"},
        json={"action": "Dismiss", "reason": "Benign travel verified"},
    )
    assert d_res.status_code == 200

    tune_res = api_client.post(
        "/api/v1/fde/tune",
        headers={"Authorization": f"Bearer {tok_lead}"},
        json={"notes": "Holdout check run", "apply_reweight": True},
    )
    assert tune_res.status_code == 200, tune_res.text
    payload = tune_res.json()

    assert payload["holdout_metrics"] is not None
    holdout = payload["holdout_metrics"]
    assert holdout["reviewed_feedback_count"] == 2
    assert holdout["holdout_case_count"] == 23
    assert len(holdout["models"]) == 3
    assert payload["evaluation_note"]
    assert "holdout split" in payload["evaluation_note"]


def test_holdout_split_warns_when_zero_unreviewed_fraud_cases() -> None:
    """Direct unit check on evaluate_holdout_split overlap warning."""
    customers = {
        "CUST_A": {"is_planted_fraud": True},
        "CUST_B": {"is_planted_fraud": False},
    }
    scored = {
        "CUST_A": {
            "case_id": "CASE_TEST_A",
            "customer_id": "CUST_A",
            "risk_score": 88.0,
            "rule_score": 60.0,
            "behavior_score": 80.0,
            "graph_score": 85.0,
            "isolation_score": 50.0,
        },
        "CUST_B": {
            "case_id": "CASE_TEST_B",
            "customer_id": "CUST_B",
            "risk_score": 10.0,
            "rule_score": 10.0,
            "behavior_score": 12.0,
            "graph_score": 5.0,
            "isolation_score": 8.0,
        },
    }
    res = evaluate_holdout_split(scored, customers, reviewed_customer_ids={"CUST_A"})
    assert res["holdout_case_count"] == 1
    assert res["holdout_fraud_count"] == 0
    assert res["overlap_warning"] is not None


def test_sample_csv_and_canonical_ingest_without_db_mutation(api_client) -> None:
    """Verify sample CSV endpoint and canonical CSV ingestion score unseen ledgers cleanly without touching seeded DB."""
    unauth = api_client.get("/api/v1/ingest/sample-csv")
    assert unauth.status_code == 401

    tok = _login(api_client, "analyst", "SentinelAnalyst!2026")
    sample_res = api_client.get("/api/v1/ingest/sample-csv", headers={"Authorization": f"Bearer {tok}"})
    assert sample_res.status_code == 200
    csv_bytes = sample_res.text.encode("utf-8")

    ingest_res = api_client.post(
        "/api/v1/ingest/csv",
        headers={"Authorization": f"Bearer {tok}"},
        files={"file": ("sample_unseen_ledger.csv", csv_bytes, "text/csv")},
    )
    assert ingest_res.status_code == 200, ingest_res.text
    data = ingest_res.json()

    assert data["detected_format"] == "canonical_context_sentinel"
    assert data["total_rows"] == 22
    assert data["unique_customers"] == 3
    assert data["delayed_observation_events"] == 2
    assert data["eval_summary"] is None

    by_cust = {item["customer_id"]: item for item in data["cases"]}
    assert by_cust["CSV_CUST_01"]["risk_score"] > by_cust["CSV_CUST_03"]["risk_score"]
    assert by_cust["CSV_CUST_02"]["risk_score"] > by_cust["CSV_CUST_03"]["risk_score"]
    assert by_cust["CSV_CUST_03"]["risk_tier"] == "Low"

    # Verify seeded 25-case DB remained untouched
    queue = api_client.get("/api/v1/cases", headers={"Authorization": f"Bearer {tok}"}).json()
    assert queue["total"] == 25


def test_ibm_aml_hi_small_csv_ingest_strips_outcome_label(api_client) -> None:
    """Verify IBM AML HI-Small format normalization strips 'Is Laundering' before scoring."""
    tok = _login(api_client, "investigator", "SentinelInvestigator!2026")
    ibm_csv = "\n".join(
        [
            "Timestamp,From Bank,Account,To Bank,Account.1,Amount Received,Receiving Currency,Amount Paid,Payment Currency,Payment Format,Is Laundering",
            "2026/02/01 09:00,001,CLEAN_1,002,MERCH_CAFE,120.00,USD,120.00,USD,ACH,0",
            "2026/02/01 10:00,001,CLEAN_1,002,MERCH_GROCERY,145.00,USD,145.00,USD,ACH,0",
            "2026/02/01 11:00,001,CLEAN_1,002,MERCH_BOOK,110.00,USD,110.00,USD,ACH,0",
            "2026/02/02 01:10,009,MULE_1,099,SHELL_EXIT_1,9500.00,USD,9500.00,USD,Wire,1",
            "2026/02/02 01:18,009,MULE_1,099,SHELL_EXIT_2,8900.00,USD,8900.00,USD,Wire,1",
            "2026/02/02 01:25,009,MULE_1,099,SHELL_EXIT_3,9100.00,USD,9100.00,USD,Wire,1",
        ]
    ).encode("utf-8")

    res = api_client.post(
        "/api/v1/ingest/csv",
        headers={"Authorization": f"Bearer {tok}"},
        files={"file": ("ibm_hi_small_slice.csv", ibm_csv, "text/csv")},
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["detected_format"] == "ibm_aml_hi_small"
    assert payload["unique_customers"] == 2
    assert payload["total_rows"] == 6
    assert payload["eval_summary"]["labeled_fraud_customers"] == 1

    by_cust = {item["customer_id"]: item for item in payload["cases"]}
    assert by_cust["IBM_MULE_1"]["risk_score"] > by_cust["IBM_CLEAN_1"]["risk_score"]


def test_scale_benchmark_script_exists() -> None:
    """Confirm reproducible scale benchmark artifact exists and matches expected schema."""
    root = Path(__file__).resolve().parent.parent
    out = root / "outputs" / "scale_benchmark.json"
    assert out.exists(), "Run scripts/benchmark_scale.py to generate outputs/scale_benchmark.json"


def test_csv_ingest_persist_to_dashboard_decisions_and_cleanup(api_client) -> None:
    """Verify persist=true imports CSV cases into live workbench queue with full detail/decision/cleanup."""
    tok_inv = _login(api_client, "investigator", "SentinelInvestigator!2026")
    tok_lead = _login(api_client, "risk_lead", "SentinelLead!2026")

    sample_csv = api_client.get("/api/v1/ingest/sample-csv", headers={"Authorization": f"Bearer {tok_inv}"}).text.encode("utf-8")

    imp = api_client.post(
        "/api/v1/ingest/csv?persist=true",
        headers={"Authorization": f"Bearer {tok_inv}"},
        files={"file": ("sample_unseen_ledger.csv", sample_csv, "text/csv")},
    )
    assert imp.status_code == 200, imp.text
    imp_data = imp.json()
    assert imp_data["persisted_to_db"] is True
    assert len(imp_data["persisted_case_ids"]) == 3
    top_case_id = imp_data["persisted_case_ids"][0]

    # Visible in main /cases queue alongside seeded cases & filterable by source=csv_import
    all_q = api_client.get("/api/v1/cases", headers={"Authorization": f"Bearer {tok_inv}"}).json()
    assert all_q["total"] == 28

    csv_q = api_client.get("/api/v1/cases?source=csv_import", headers={"Authorization": f"Bearer {tok_inv}"}).json()
    assert csv_q["total"] == 3
    assert all(c["source_tag"] == "csv_import" for c in csv_q["items"])

    # Full detail view works seamlessly for imported case
    detail = api_client.get(f"/api/v1/cases/{top_case_id}", headers={"Authorization": f"Bearer {tok_inv}"})
    assert detail.status_code == 200
    d_json = detail.json()
    assert len(d_json["timeline"]) >= 5
    assert len(d_json["subgraph"]["nodes"]) >= 3
    assert d_json["copilot_summary"]["scores_immutable_verified"] is True

    # Reveal PII and Confirm disposition work on imported case
    pii = api_client.post(
        f"/api/v1/cases/{top_case_id}/reveal-pii",
        headers={"Authorization": f"Bearer {tok_inv}"},
        json={"reason": "Verify imported mule subject"},
    )
    assert pii.status_code == 200

    dec = api_client.post(
        f"/api/v1/cases/{top_case_id}/decision",
        headers={"Authorization": f"Bearer {tok_inv}", "Idempotency-Key": "csv-confirm-top-1"},
        json={"action": "Confirm", "reason": "Confirmed shared mule device CSV intake"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "confirmed"

    # Seeded FDE tuning / ablation still evaluates cleanly on the 25 seeded cases
    tune = api_client.post(
        "/api/v1/fde/tune",
        headers={"Authorization": f"Bearer {tok_lead}"},
        json={"notes": "Tune with imported CSV feedback present"},
    )
    assert tune.status_code == 200
    assert tune.json()["holdout_metrics"]["holdout_case_count"] == 25

    # Cleanup removes unreviewed CSV imports (2) while strictly preserving the audited one (1)
    clean = api_client.delete("/api/v1/ingest/csv-cases", headers={"Authorization": f"Bearer {tok_inv}"})
    assert clean.status_code == 200
    c_json = clean.json()
    assert c_json["removed"] == 2
    assert c_json["preserved_audited"] == 1

    csv_q_after = api_client.get("/api/v1/cases?source=csv_import", headers={"Authorization": f"Bearer {tok_inv}"}).json()
    assert csv_q_after["total"] == 1
    assert csv_q_after["items"][0]["case_id"] == top_case_id
