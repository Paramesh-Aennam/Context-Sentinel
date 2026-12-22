"""Shared pytest fixtures using an isolated SQLite database seeded identically to production."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ["CONTEXT_SENTINEL_TEST_MODE"] = "1"

from api.database import Base, create_db_engine, get_db
from api.limiter import limiter
from api.main import create_app
from data.generate_data import generate_dataset
from scripts.run_pipeline import execute_pipeline
from scripts.seed_db import seed_database


@pytest.fixture(scope="session")
def synthetic_dataset() -> dict:
    return generate_dataset(seed=42, write_file=False)


@pytest.fixture()
def test_db_session_factory(tmp_path: Path, synthetic_dataset: dict):
    db_file = tmp_path / "test_sentinel.db"
    db_url = f"sqlite:///{db_file}"
    test_engine = create_db_engine(db_url)

    @event.listens_for(test_engine, "connect")
    def _set_sqlite_busy_timeout(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

    Base.metadata.create_all(bind=test_engine)
    TestSessionLocal = sessionmaker(
        bind=test_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    with TestSessionLocal() as db:
        seed_database(db, dataset=synthetic_dataset)
        execute_pipeline(
            db,
            model_version="v1.0.0",
            run_type="initial_pipeline",
            triggered_by="pytest",
            write_ablation_file=False,
        )

    yield TestSessionLocal, test_engine
    test_engine.dispose()


@pytest.fixture()
def api_client(test_db_session_factory):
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
    with TestClient(app) as client:
        yield client
    limiter.reset()
