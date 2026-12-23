"""FastAPI application entrypoint with CORS, SlowAPI rate limiting, structured logging, and RBAC auth."""

from __future__ import annotations

import json
import logging
import os
import time
import uuid

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.auth import (
    SentinelAPIError,
    create_access_token,
    get_current_user,
    verify_password,
)
from api.database import get_db
from api.limiter import limiter
from api.models import User
from api.routes.audit import router as audit_router
from api.routes.cases import router as cases_router
from api.routes.fde import router as fde_router
from api.routes.ingest import router as ingest_router
from api.schemas import (
    ErrorDetail,
    ErrorEnvelope,
    HealthResponse,
    LoginRequest,
    TokenResponse,
    UserProfile,
)

load_dotenv()

logger = logging.getLogger("context_sentinel.api")
if not logger.handlers:
    handler = logging.StreamHandler()
    logger.addHandler(handler)
logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict | None = None,
) -> JSONResponse:
    body = ErrorEnvelope(
        error=ErrorDetail(code=code, message=message, details=details or {})
    ).model_dump()
    return JSONResponse(status_code=status_code, content=body)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Context Sentinel API",
        version="1.0.0",
        description="Behavioral & Graph Fraud Investigation Workbench (Advisory-Only).",
    )

    app.state.limiter = limiter

    cors_raw = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
    )
    allow_origins = [origin.strip() for origin in cors_raw.split(",") if origin.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SlowAPIMiddleware)

    @app.middleware("http")
    async def structured_logging_middleware(request: Request, call_next):
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        logger.info(
            json.dumps(
                {
                    "event": "http_request",
                    "correlation_id": correlation_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                }
            )
        )
        return response

    @app.exception_handler(SentinelAPIError)
    async def sentinel_error_handler(_request: Request, exc: SentinelAPIError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(
            422,
            "VALIDATION_ERROR",
            "Request validation failed.",
            {"errors": exc.errors()},
        )

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(_request: Request, exc: RateLimitExceeded) -> JSONResponse:
        return _error_response(
            429,
            "RATE_LIMIT_EXCEEDED",
            "Too many requests. Please retry shortly.",
            {"limit": str(exc.detail)},
        )

    @app.exception_handler(StarletteHTTPException)
    async def starlette_http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error_response(
            exc.status_code,
            f"HTTP_{exc.status_code}",
            str(exc.detail),
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        return _error_response(
            exc.status_code,
            f"HTTP_{exc.status_code}",
            str(exc.detail),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            json.dumps(
                {
                    "event": "unhandled_exception",
                    "path": request.url.path,
                    "error": str(exc),
                }
            )
        )
        return _error_response(
            500,
            "INTERNAL_SERVER_ERROR",
            "An unexpected internal error occurred.",
        )

    @app.get("/health", response_model=HealthResponse, tags=["health"])
    def health_check(db: Session = Depends(get_db)) -> HealthResponse:
        try:
            db.execute(text("SELECT 1"))
        except Exception as exc:
            raise SentinelAPIError(
                status_code=503,
                code="DATABASE_UNAVAILABLE",
                message="Database connectivity check failed.",
            ) from exc
        return HealthResponse(status="ok", database="connected")

    limiter._route_limits.pop("api.main.login", None)

    @app.post("/api/v1/auth/login", response_model=TokenResponse, tags=["auth"])
    @limiter.limit(os.getenv("RATE_LIMIT_AUTH", "20/minute"))
    def login(
        request: Request,
        payload: LoginRequest,
        db: Session = Depends(get_db),
    ) -> TokenResponse:
        user = db.scalar(select(User).where(User.username == payload.username.strip()))
        if user is None or not verify_password(payload.password, user.hashed_password):
            raise SentinelAPIError(
                status_code=401,
                code="INVALID_CREDENTIALS",
                message="Invalid username or password.",
            )
        if not user.is_active:
            raise SentinelAPIError(
                status_code=401,
                code="INVALID_CREDENTIALS",
                message="User account is inactive.",
            )
        token, expires_in = create_access_token(user)
        return TokenResponse(
            access_token=token,
            token_type="bearer",
            expires_in=expires_in,
            user=UserProfile(
                id=user.id,
                username=user.username,
                full_name=user.full_name,
                role=user.role,  # type: ignore[arg-type]
            ),
        )

    @app.get("/api/v1/auth/me", response_model=UserProfile, tags=["auth"])
    def auth_me(current_user: User = Depends(get_current_user)) -> UserProfile:
        return UserProfile(
            id=current_user.id,
            username=current_user.username,
            full_name=current_user.full_name,
            role=current_user.role,  # type: ignore[arg-type]
        )

    app.include_router(cases_router)
    app.include_router(audit_router)
    app.include_router(fde_router)
    app.include_router(ingest_router)

    return app


app = create_app()
