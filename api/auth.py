"""JWT authentication, bcrypt verification, RBAC dependencies, and PII masking helpers."""

from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.database import get_db
from api.models import User

logger = logging.getLogger("context_sentinel.auth")

_PLACEHOLDER_SECRET = "replace-with-strong-32-plus-char-random-secret-in-prod"


def _load_jwt_secret() -> str:
    """Return the configured signing key; never fall back to a publicly known value."""
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if secret and secret != _PLACEHOLDER_SECRET:
        return secret
    if os.getenv("APP_ENV", "development").lower() != "development":
        raise RuntimeError("JWT_SECRET_KEY must be set to a private random value.")
    logger.warning("JWT_SECRET_KEY not set; using a temporary key. Logins reset on restart.")
    return secrets.token_urlsafe(48)


JWT_SECRET_KEY = _load_jwt_secret()
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)


class SentinelAPIError(Exception):
    """Structured domain exception converted into the standard error envelope."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plaintext password against stored bcrypt hash."""
    return pwd_context.verify(plain_password, hashed_password)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return pwd_context.hash(plain_password)


def create_access_token(user: User) -> tuple[str, int]:
    """Create a signed JWT token for an authenticated user."""
    expires_delta = timedelta(minutes=JWT_EXPIRE_MINUTES)
    expire_at = datetime.now(timezone.utc) + expires_delta
    payload = {
        "sub": user.username,
        "uid": user.id,
        "role": user.role,
        "full_name": user.full_name,
        "exp": expire_at,
        "iat": datetime.now(timezone.utc),
    }
    token = jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token, int(expires_delta.total_seconds())


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT bearer token."""
    try:
        return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise SentinelAPIError(
            status_code=401,
            code="TOKEN_EXPIRED",
            message="Authentication token has expired. Please sign in again.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise SentinelAPIError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Authentication token is invalid.",
        ) from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate current operator from Authorization: Bearer <jwt> header."""
    if credentials is None or not credentials.credentials:
        raise SentinelAPIError(
            status_code=401,
            code="AUTH_REQUIRED",
            message="Authentication required. Provide a valid Bearer token.",
        )

    claims = decode_access_token(credentials.credentials)
    username = claims.get("sub")
    if not username:
        raise SentinelAPIError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Token missing subject claim.",
        )

    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active:
        raise SentinelAPIError(
            status_code=401,
            code="INVALID_TOKEN",
            message="User account does not exist or is inactive.",
        )
    return user


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """Build a FastAPI RBAC dependency enforcing allowed roles."""

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise SentinelAPIError(
                status_code=403,
                code="INSUFFICIENT_ROLE",
                message=f"Role '{current_user.role}' is not authorized to perform this action.",
                details={
                    "required_roles": list(allowed_roles),
                    "current_role": current_user.role,
                },
            )
        return current_user

    return _checker


# --- Default PII Masking Helpers ---

def mask_name(full_name: str) -> str:
    """Mask personal name preserving initials only (e.g. 'A*** R***')."""
    tokens = [t.strip() for t in full_name.split() if t.strip()]
    if not tokens:
        return "***"
    return " ".join(f"{t[0]}***" for t in tokens)


def mask_email(email: str) -> str:
    """Mask email local-part while preserving domain (e.g. 'a***@example.in')."""
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    prefix = local[0] if local else "*"
    return f"{prefix}***@{domain}"


def mask_phone(phone: str) -> str:
    """Mask phone digits leaving only the last 4 digits visible."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    last4 = digits[-4:] if len(digits) >= 4 else "XXXX"
    return f"+91-XXXXXX{last4}"
