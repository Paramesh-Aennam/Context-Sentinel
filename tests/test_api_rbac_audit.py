"""API RBAC, PII masking, standardized error envelope, rate limiting, and audit_logs immutability tests."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from api.models import AuditLog


def _login(client, username: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_unauthenticated_and_error_envelope(api_client) -> None:
    """Verify 401/404/422 conform to standardized {"error": {"code", "message", "details"}}."""
    res = api_client.get("/api/v1/cases")
    assert res.status_code == 401
    body = res.json()
    assert set(body.keys()) == {"error"}
    assert body["error"]["code"] == "AUTH_REQUIRED"

    bad_login = api_client.post("/api/v1/auth/login", json={"username": "analyst", "password": "wrong"})
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "INVALID_CREDENTIALS"

    tok = _login(api_client, "analyst", "SentinelAnalyst!2026")
    not_found = api_client.get("/api/v1/cases/CASE_9999", headers={"Authorization": f"Bearer {tok}"})
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "CASE_NOT_FOUND"

    invalid_decision = api_client.post(
        "/api/v1/cases/CASE_0002/decision",
        headers={"Authorization": f"Bearer {tok}"},
        json={"action": "Confirm", "reason": "x"},
    )
    assert invalid_decision.status_code == 422
    assert invalid_decision.json()["error"]["code"] == "VALIDATION_ERROR"


def test_default_pii_masking_and_reveal_rbac(api_client) -> None:
    """Verify PII masked by default; analyst gets 403 on reveal-pii; investigator succeeds + audits."""
    tok_analyst = _login(api_client, "analyst", "SentinelAnalyst!2026")
    tok_inv = _login(api_client, "investigator", "SentinelInvestigator!2026")

    queue = api_client.get("/api/v1/cases", headers={"Authorization": f"Bearer {tok_analyst}"}).json()
    assert queue["pii_masked"] is True
    assert queue["total"] == 25
    assert "***" in queue["items"][0]["customer_name_masked"]
    assert "full_name" not in queue["items"][0]

    detail = api_client.get("/api/v1/cases/CASE_0002", headers={"Authorization": f"Bearer {tok_analyst}"}).json()
    assert "full_name" not in detail["case"]
    assert "***" in detail["case"]["customer_name_masked"]

    forbid = api_client.post("/api/v1/cases/CASE_0002/reveal-pii", headers={"Authorization": f"Bearer {tok_analyst}"})
    assert forbid.status_code == 403
    assert forbid.json()["error"]["code"] == "INSUFFICIENT_ROLE"

    ok = api_client.post(
        "/api/v1/cases/CASE_0002/reveal-pii",
        headers={"Authorization": f"Bearer {tok_inv}"},
        json={"reason": "Pytest authorized PII reveal"},
    )
    assert ok.status_code == 200
    revealed = ok.json()
    assert "***" not in revealed["full_name"]
    assert revealed["audit_log_id"] > 0

    logs = api_client.get("/api/v1/audit-logs?action=PII_REVEAL", headers={"Authorization": f"Bearer {tok_inv}"}).json()
    assert any(item["id"] == revealed["audit_log_id"] for item in logs["items"])


def test_fde_tune_rbac_and_version_increment(api_client) -> None:
    """Verify analyst/investigator get 403 on /fde/tune; risk_lead succeeds and logs TUNE_MODEL."""
    tok_analyst = _login(api_client, "analyst", "SentinelAnalyst!2026")
    tok_inv = _login(api_client, "investigator", "SentinelInvestigator!2026")
    tok_lead = _login(api_client, "risk_lead", "SentinelLead!2026")

    assert api_client.post("/api/v1/fde/tune", headers={"Authorization": f"Bearer {tok_analyst}"}, json={}).status_code == 403
    assert api_client.post("/api/v1/fde/tune", headers={"Authorization": f"Bearer {tok_inv}"}, json={}).status_code == 403

    # Confirm one case and dismiss one benign case first
    api_client.post(
        "/api/v1/cases/CASE_0002/decision",
        headers={"Authorization": f"Bearer {tok_inv}", "Idempotency-Key": "tune-test-1"},
        json={"action": "Confirm", "reason": "Confirmed ATO burst"},
    )
    api_client.post(
        "/api/v1/cases/CASE_0009/decision",
        headers={"Authorization": f"Bearer {tok_inv}", "Idempotency-Key": "tune-test-2"},
        json={"action": "Dismiss", "reason": "Verified travel notice"},
    )

    res = api_client.post(
        "/api/v1/fde/tune",
        headers={"Authorization": f"Bearer {tok_lead}"},
        json={"notes": "Pytest FDE tune cycle"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["previous_version"] == "v1.0.0"
    assert body["new_version"] == "v1.1.0"
    assert body["feedback_counts"] == {"confirmed": 1, "dismissed": 1}

    logs = api_client.get("/api/v1/audit-logs?action=TUNE_MODEL", headers={"Authorization": f"Bearer {tok_lead}"}).json()
    assert any(item["id"] == body["audit_log_id"] for item in logs["items"])


def test_audit_logs_strict_immutability(test_db_session_factory) -> None:
    """Both ORM listeners and DB triggers must reject UPDATE and DELETE on audit_logs."""
    TestSessionLocal, _ = test_db_session_factory
    with TestSessionLocal() as db:
        row = AuditLog(
            case_id="CASE_0002",
            actor_username="analyst",
            actor_role="analyst",
            action="DECISION_CONFIRM",
            reason="Immutable test entry",
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        # 1. ORM update blocked
        row.reason = "Tampered reason"
        with pytest.raises(RuntimeError, match="append-only"):
            db.commit()
        db.rollback()

        # 2. ORM delete blocked
        with pytest.raises(RuntimeError, match="append-only"):
            db.delete(row)
            db.commit()
        db.rollback()

        # 3. Direct SQL UPDATE blocked by DB trigger
        with pytest.raises(Exception, match="append-only"):
            db.execute(text("UPDATE audit_logs SET reason='sql_tamper' WHERE id=:id"), {"id": row.id})
            db.commit()
        db.rollback()

        # 4. Direct SQL DELETE blocked by DB trigger
        with pytest.raises(Exception, match="append-only"):
            db.execute(text("DELETE FROM audit_logs WHERE id=:id"), {"id": row.id})
            db.commit()
        db.rollback()


def test_auth_rate_limiting_returns_429(api_client) -> None:
    """Bursting /auth/login beyond limit must trigger 429 RATE_LIMIT_EXCEEDED."""
    statuses = []
    for _ in range(25):
        r = api_client.post("/api/v1/auth/login", json={"username": "analyst", "password": "wrong"})
        statuses.append(r.status_code)
        if r.status_code == 429:
            assert r.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
            break
    assert 429 in statuses
