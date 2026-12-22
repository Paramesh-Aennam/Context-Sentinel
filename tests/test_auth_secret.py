"""The JWT signing key must never fall back to a publicly known value."""

import pytest

from api import auth


def test_missing_secret_is_rejected_outside_development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        auth._load_jwt_secret()


def test_placeholder_secret_is_replaced_in_development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("JWT_SECRET_KEY", auth._PLACEHOLDER_SECRET)
    assert auth._load_jwt_secret() != auth._PLACEHOLDER_SECRET
