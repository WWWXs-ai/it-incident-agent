import asyncio
from pathlib import Path

import httpx
from fastapi import FastAPI

from app.api import create_app
from app.config import Settings


def build_app(tmp_path: Path, api_key: str | None = "test-api-key") -> FastAPI:
    settings = Settings(
        agent_mode="demo",
        database_path=tmp_path / "api.db",
        api_key=api_key,
    )
    return create_app(settings=settings)


def request(app: FastAPI, method: str, path: str, **kwargs) -> httpx.Response:
    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def incident_payload() -> dict[str, str]:
    return {
        "title": "Order service returns 502",
        "description": "Errors started after the latest release.",
        "service": "order-service",
        "severity": "P1",
    }


def test_health_endpoints_do_not_require_authentication(tmp_path: Path) -> None:
    app = build_app(tmp_path)

    index = request(app, "GET", "/")
    assert request(app, "GET", "/health/live").json() == {"status": "ok"}
    ready = request(app, "GET", "/health/ready")
    assert index.status_code == 200
    assert index.json()["documentation"] == "/docs"
    assert ready.status_code == 200
    assert ready.json()["agent_mode"] == "demo"
    assert ready.json()["tool_backend"] == "fixture"


def test_investigation_endpoint_requires_configured_api_key(tmp_path: Path) -> None:
    app = build_app(tmp_path)

    response = request(app, "POST", "/v1/investigations", json=incident_payload())

    assert response.status_code == 401


def test_complete_investigation_api_flow(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    headers = {"X-API-Key": "test-api-key", "X-Request-ID": "request-123"}

    created = request(app, "POST", "/v1/investigations", json=incident_payload(), headers=headers)

    assert created.status_code == 201
    assert created.headers["X-Request-ID"] == "request-123"
    report = created.json()
    assert report["status"] == "completed"
    assert report["tool_calls"] == 3
    assert len(report["evidence"]) == 3

    investigation_id = report["investigation_id"]
    fetched = request(app, "GET", f"/v1/investigations/{investigation_id}", headers=headers)
    audit = request(app, "GET", f"/v1/investigations/{investigation_id}/audit", headers=headers)
    listed = request(app, "GET", "/v1/investigations", headers=headers)

    assert fetched.json()["investigation_id"] == investigation_id
    assert audit.status_code == 200
    assert audit.json()[-1]["event_type"] == "run_completed"
    assert listed.json()[0]["investigation_id"] == investigation_id


def test_api_rejects_invalid_payload(tmp_path: Path) -> None:
    app = build_app(tmp_path, api_key=None)

    response = request(
        app,
        "POST",
        "/v1/investigations",
        json={"title": "x", "description": "bad", "service": ""},
    )

    assert response.status_code == 422


def test_api_returns_404_for_unknown_investigation(tmp_path: Path) -> None:
    app = build_app(tmp_path, api_key=None)

    response = request(app, "GET", "/v1/investigations/INV-MISSING")

    assert response.status_code == 404


def test_api_reuses_result_for_idempotent_retry(tmp_path: Path) -> None:
    app = build_app(tmp_path, api_key=None)
    headers = {"Idempotency-Key": "client-request-1"}

    first = request(app, "POST", "/v1/investigations", json=incident_payload(), headers=headers)
    second = request(app, "POST", "/v1/investigations", json=incident_payload(), headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["investigation_id"] == second.json()["investigation_id"]
    assert len(request(app, "GET", "/v1/investigations").json()) == 1


def test_api_rejects_reused_idempotency_key_with_different_payload(tmp_path: Path) -> None:
    app = build_app(tmp_path, api_key=None)
    headers = {"Idempotency-Key": "client-request-1"}
    request(app, "POST", "/v1/investigations", json=incident_payload(), headers=headers)
    changed = incident_payload()
    changed["description"] = "A different incident description."

    response = request(app, "POST", "/v1/investigations", json=changed, headers=headers)

    assert response.status_code == 409
