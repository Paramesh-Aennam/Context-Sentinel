"""Concurrency and Idempotency-Key deduplication tests for atomic case dispositions."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import select

from api.database import get_db
from api.limiter import limiter
from api.main import create_app
from api.models import AuditLog, Case


def _login(client, username: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def test_idempotency_replay_and_conflict(api_client) -> None:
    """Same Idempotency-Key + same payload replays safely; different payload returns 409."""
    tok = _login(api_client, "analyst", "SentinelAnalyst!2026")
    key = "idem-unique-key-101"

    r1 = api_client.post(
        "/api/v1/cases/CASE_0005/decision",
        headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": key},
        json={"action": "Escalate", "reason": "Shared device ring detected"},
    )
    assert r1.status_code == 200
    assert r1.json()["idempotent_replay"] is False

    r2 = api_client.post(
        "/api/v1/cases/CASE_0005/decision",
        headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": key},
        json={"action": "Escalate", "reason": "Shared device ring detected"},
    )
    assert r2.status_code == 200
    assert r2.json()["idempotent_replay"] is True
    assert r2.json()["audit_log_id"] == r1.json()["audit_log_id"]

    conflict = api_client.post(
        "/api/v1/cases/CASE_0005/decision",
        headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": key},
        json={"action": "Dismiss", "reason": "Different payload should conflict"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_concurrent_same_idempotency_key_and_distinct_dispositions(test_db_session_factory) -> None:
    """Concurrent requests with identical Idempotency-Key must produce exactly 1 audit row."""
    TestSessionLocal, _ = test_db_session_factory
    app = create_app()

    def _override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    limiter.reset()

    with TestClient(app) as base_client:
        tok = _login(base_client, "investigator", "SentinelInvestigator!2026")

    shared_key = "concurrent-race-key-888"

    def _worker_same_key(_idx: int):
        with TestClient(app) as c:
            return c.post(
                "/api/v1/cases/CASE_0006/decision",
                headers={"Authorization": f"Bearer {tok}", "Idempotency-Key": shared_key},
                json={"action": "Confirm", "reason": "Concurrent atomic lock verification"},
            )

    with ThreadPoolExecutor(max_workers=6) as pool:
        responses = list(pool.map(_worker_same_key, range(6)))

    assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
    audit_ids = {r.json()["audit_log_id"] for r in responses}
    assert len(audit_ids) == 1

    with TestSessionLocal() as db:
        case = db.get(Case, "CASE_0006")
        assert case is not None and case.status == "confirmed"
        rows = db.scalars(
            select(AuditLog).where(AuditLog.case_id == "CASE_0006", AuditLog.idempotency_key == shared_key)
        ).all()
        assert len(rows) == 1
