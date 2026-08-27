"""Run a repeatable HTTP smoke test against a running local agent service."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from typing import Any

BASE_URL = os.getenv("SMOKE_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
API_KEY = os.getenv("SMOKE_API_KEY")


def request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> tuple[int, dict[str, Any] | list[Any]]:
    headers = {"Accept": "application/json"}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    if API_KEY:
        headers["X-API-Key"] = API_KEY
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(f"{BASE_URL}{path}", data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            content = json.loads(raw)
        except json.JSONDecodeError:
            content = {"detail": raw}
        return exc.code, content


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    key = f"smoke-{uuid.uuid4().hex}"
    payload = {
        "title": "Order service returns 502",
        "description": "Errors started after the latest release.",
        "service": "order-service",
        "severity": "P1",
    }

    status, body = request("GET", "/")
    check(status == 200 and body.get("documentation") == "/docs", "service index failed")
    status, body = request("GET", "/health/live")
    check(status == 200 and body.get("status") == "ok", "liveness check failed")
    status, body = request("GET", "/health/ready")
    check(status == 200 and body.get("status") == "ready", "readiness check failed")

    status, report = request("POST", "/v1/investigations", payload, key)
    check(status == 201, f"investigation creation failed: {status} {report}")
    investigation_id = report["investigation_id"]
    check(report["status"] == "completed", "investigation did not complete")
    check(report["tool_calls"] >= 1, "agent did not call any tool")
    check(len(report["evidence"]) >= 1, "investigation has no evidence")

    status, retry = request("POST", "/v1/investigations", payload, key)
    check(status == 201 and retry["investigation_id"] == investigation_id, "idempotent retry failed")

    changed = {**payload, "description": "A different request with the same key."}
    status, body = request("POST", "/v1/investigations", changed, key)
    check(status == 409, f"idempotency conflict was not rejected: {status} {body}")

    status, stored = request("GET", f"/v1/investigations/{investigation_id}")
    check(status == 200 and stored["investigation_id"] == investigation_id, "report persistence failed")
    status, audit = request("GET", f"/v1/investigations/{investigation_id}/audit")
    check(status == 200 and audit[-1]["event_type"] == "run_completed", "audit persistence failed")

    status, _ = request("POST", "/v1/investigations", {"title": "invalid"})
    check(status == 422, "invalid payload was not rejected")

    print(json.dumps({
        "base_url": BASE_URL,
        "status": "pass",
        "investigation_id": investigation_id,
        "tool_calls": report["tool_calls"],
        "evidence_items": len(report["evidence"]),
        "checks": [
            "service_index",
            "live",
            "ready",
            "diagnosis",
            "idempotent_retry",
            "idempotency_conflict",
            "report_persistence",
            "audit_persistence",
            "validation_error",
        ],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, urllib.error.URLError) as exc:
        print(f"SMOKE TEST FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
