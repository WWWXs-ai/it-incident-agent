"""FastAPI transport layer for the incident diagnosis service."""

from __future__ import annotations

import hmac
import logging
import time
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse

from app.audit import AuditEvent
from app.config import Settings
from app.factory import build_diagnosis_service
from app.models import DiagnosisReport, DiagnosisRequest
from app.services.diagnosis import DiagnosisService
from app.storage import IdempotencyConflictError, InvestigationNotFoundError

logger = logging.getLogger("incident_agent.api")


def create_app(
    settings: Settings | None = None,
    service: DiagnosisService | None = None,
) -> FastAPI:
    resolved_settings = settings or Settings.from_env()
    resolved_service = service or build_diagnosis_service(resolved_settings)
    app = FastAPI(
        title=resolved_settings.app_name,
        version="0.1.0",
        description="Evidence-driven IT incident diagnosis with bounded tool use.",
    )
    app.state.settings = resolved_settings
    app.state.diagnosis_service = resolved_service

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid4().hex
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled request error", extra={"request_id": request_id})
            raise
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        logger.info(
            "request completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        return response

    def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
        configured = resolved_settings.api_key
        if configured is None:
            return
        if x_api_key is None or not hmac.compare_digest(x_api_key, configured):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid API key")

    @app.get("/", tags=["meta"])
    def index() -> dict[str, str]:
        return {
            "name": resolved_settings.app_name,
            "version": "0.1.0",
            "documentation": "/docs",
            "readiness": "/health/ready",
        }

    @app.exception_handler(InvestigationNotFoundError)
    async def investigation_not_found(_: Request, exc: InvestigationNotFoundError):
        return JSONResponse(status_code=404, content={"detail": f"investigation not found: {exc}"})

    @app.exception_handler(IdempotencyConflictError)
    async def idempotency_conflict(_: Request, exc: IdempotencyConflictError):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.get("/health/live", tags=["health"])
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    def ready() -> dict[str, str]:
        if not resolved_service.repository.ping():
            raise HTTPException(status_code=503, detail="database is unavailable")
        return {
            "status": "ready",
            "agent_mode": resolved_settings.agent_mode,
            "tool_backend": resolved_settings.tool_backend,
        }

    @app.post(
        "/v1/investigations",
        response_model=DiagnosisReport,
        status_code=status.HTTP_201_CREATED,
        tags=["investigations"],
        dependencies=[Depends(require_api_key)],
    )
    def create_investigation(
        payload: DiagnosisRequest,
        idempotency_key: str | None = Header(default=None, max_length=200),
    ) -> DiagnosisReport:
        return resolved_service.diagnose(payload, idempotency_key=idempotency_key)

    @app.get(
        "/v1/investigations",
        response_model=list[DiagnosisReport],
        tags=["investigations"],
        dependencies=[Depends(require_api_key)],
    )
    def list_investigations(limit: int = Query(default=20, ge=1, le=100)) -> list[DiagnosisReport]:
        return resolved_service.repository.list(limit=limit)

    @app.get(
        "/v1/investigations/{investigation_id}",
        response_model=DiagnosisReport,
        tags=["investigations"],
        dependencies=[Depends(require_api_key)],
    )
    def get_investigation(investigation_id: str) -> DiagnosisReport:
        return resolved_service.repository.get(investigation_id)

    @app.get(
        "/v1/investigations/{investigation_id}/audit",
        response_model=list[AuditEvent],
        tags=["audit"],
        dependencies=[Depends(require_api_key)],
    )
    def get_audit(investigation_id: str) -> list[AuditEvent]:
        return resolved_service.repository.get_audit_events(investigation_id)

    return app
