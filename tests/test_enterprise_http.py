from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request

import pytest

from app.config import Settings
from app.factory import build_diagnosis_service
from app.integrations import EnterpriseHTTPAdapter, IntegrationError
from app.models import DiagnosisRequest


class OperationsGatewayHandler(BaseHTTPRequestHandler):
    requests: list[tuple[str, dict[str, list[str]]]] = []

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        if self.headers.get("Authorization") != "Bearer integration-token":
            self.send_error(401)
            return

        parsed = urlparse(self.path)
        self.__class__.requests.append((parsed.path, parse_qs(parsed.query)))
        now = datetime.now(timezone.utc).isoformat()
        if parsed.path == "/v1/services/order-service/health":
            self._json(
                {
                    "service": "order-service",
                    "status": "degraded",
                    "error_rate": 0.18,
                    "latency_ms": 910,
                    "checked_at": now,
                    "active_release": "v2.4.1",
                }
            )
        elif parsed.path == "/v1/logs":
            self._json(
                {
                    "items": [
                        {
                            "timestamp": now,
                            "service": "order-service",
                            "level": "ERROR",
                            "message": "upstream returned 502",
                            "trace_id": "trace-http-1",
                        }
                    ]
                }
            )
        elif parsed.path == "/v1/knowledge/search":
            self._json(
                {
                    "items": [
                        {
                            "document_id": "sop-http-502",
                            "title": "502 response procedure",
                            "content": "Compare the active release and request human rollback approval.",
                            "tags": ["502", "release"],
                        }
                    ]
                }
            )
        else:
            self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:
        return

    def _json(self, payload: object) -> None:
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def operations_gateway() -> Iterator[str]:
    OperationsGatewayHandler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), OperationsGatewayHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_enterprise_adapter_maps_all_gateway_resources() -> None:
    with operations_gateway() as base_url:
        adapter = EnterpriseHTTPAdapter(base_url, "integration-token")

        health = adapter.get_service_health("order-service")
        logs = adapter.query_error_logs("order-service", 5)
        documents = adapter.search_knowledge("order 502 release", 3)

    assert health.status == "degraded"
    assert logs[0].trace_id == "trace-http-1"
    assert documents[0].document_id == "sop-http-502"
    assert OperationsGatewayHandler.requests == [
        ("/v1/services/order-service/health", {}),
        (
            "/v1/logs",
            {"service": ["order-service"], "levels": ["ERROR,WARNING"], "limit": ["5"]},
        ),
        ("/v1/knowledge/search", {"q": ["order 502 release"], "limit": ["3"]}),
    ]


def test_demo_agent_can_use_enterprise_http_tools_end_to_end(tmp_path: Path) -> None:
    with operations_gateway() as base_url:
        settings = Settings(
            database_path=tmp_path / "agent.db",
            tool_backend="enterprise_http",
            enterprise_base_url=base_url,
            enterprise_api_token="integration-token",
        )
        service = build_diagnosis_service(settings)
        report = service.diagnose(
            DiagnosisRequest(
                title="Order service returns 502",
                description="Errors started after the latest release.",
                service="order-service",
                severity="P1",
            )
        )

    assert report.status == "completed"
    assert report.tool_calls == 3
    assert [item.source for item in report.evidence] == [
        "get_service_health",
        "query_error_logs",
        "search_knowledge",
    ]
    assert len(OperationsGatewayHandler.requests) == 3


def test_enterprise_adapter_retries_transient_http_failure() -> None:
    calls = 0

    def transport(request: Request, timeout: float) -> bytes:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise HTTPError(request.full_url, 503, "unavailable", {}, None)
        return json.dumps(
            {
                "service": "order-service",
                "status": "healthy",
                "error_rate": 0,
                "latency_ms": 30,
                "checked_at": datetime.now(timezone.utc).isoformat(),
            }
        ).encode()

    adapter = EnterpriseHTTPAdapter(
        "https://operations.example.internal",
        "token",
        max_retries=1,
        retry_backoff_seconds=0,
        transport=transport,
    )

    assert adapter.get_service_health("order-service").status == "healthy"
    assert calls == 2


def test_enterprise_adapter_rejects_invalid_schema_and_oversized_response() -> None:
    malformed = EnterpriseHTTPAdapter(
        "https://operations.example.internal",
        "token",
        transport=lambda request, timeout: b'{"unexpected": true}',
    )
    oversized = EnterpriseHTTPAdapter(
        "https://operations.example.internal",
        "token",
        max_response_bytes=3,
        transport=lambda request, timeout: b"{}  ",
    )

    with pytest.raises(IntegrationError, match="schema validation"):
        malformed.get_service_health("order-service")
    with pytest.raises(IntegrationError, match="size limit"):
        oversized.get_service_health("order-service")
