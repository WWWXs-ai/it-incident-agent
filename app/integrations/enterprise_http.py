"""Read-only HTTP adapter for an enterprise operations gateway."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

from pydantic import TypeAdapter, ValidationError

from app.integrations.base import IntegrationError
from app.models import KnowledgeDocument, LogEvent, ServiceHealth

Transport = Callable[[Request, float], bytes]


def _default_transport(request: Request, timeout: float) -> bytes:
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - base URL is trusted config.
        return response.read()


@dataclass
class EnterpriseHTTPAdapter:
    """Map a stable gateway contract to the Agent's domain models.

    The gateway is expected to expose three read-only endpoints. Company-specific
    monitoring, logging, and knowledge APIs stay behind that gateway or a custom
    implementation of ``OperationsAdapter``.
    """

    base_url: str
    api_token: str
    timeout: float = 5.0
    max_retries: int = 2
    retry_backoff_seconds: float = 0.1
    max_response_bytes: int = 1_000_000
    transport: Transport = _default_transport

    def __post_init__(self) -> None:
        parsed = urlparse(self.base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("enterprise base_url must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password:
            raise ValueError("enterprise base_url must not contain credentials")
        if not self.api_token.strip():
            raise ValueError("enterprise api_token must not be empty")
        if self.timeout <= 0:
            raise ValueError("enterprise timeout must be positive")
        if self.max_retries < 0:
            raise ValueError("enterprise max_retries must not be negative")
        if self.max_response_bytes < 1:
            raise ValueError("enterprise max_response_bytes must be positive")

    def get_service_health(self, service: str) -> ServiceHealth:
        data = self._get_json(f"/v1/services/{quote(service, safe='')}/health")
        try:
            return ServiceHealth.model_validate(data)
        except ValidationError as exc:
            raise IntegrationError("enterprise health response failed schema validation") from exc

    def query_error_logs(self, service: str, limit: int) -> list[LogEvent]:
        data = self._get_json(
            "/v1/logs",
            {"service": service, "levels": "ERROR,WARNING", "limit": limit},
        )
        return self._validate_items(data, LogEvent, "log")

    def search_knowledge(self, query: str, limit: int) -> list[KnowledgeDocument]:
        data = self._get_json("/v1/knowledge/search", {"q": query, "limit": limit})
        return self._validate_items(data, KnowledgeDocument, "knowledge")

    def _get_json(self, path: str, query: dict[str, str | int] | None = None) -> Any:
        url = f"{self.base_url.rstrip('/')}{path}"
        if query:
            url = f"{url}?{urlencode(query)}"
        request = Request(
            url,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self.api_token}",
                "User-Agent": "it-incident-agent/0.1",
            },
            method="GET",
        )
        body = self._send_with_retry(request)
        if len(body) > self.max_response_bytes:
            raise IntegrationError("enterprise API response exceeded the configured size limit")
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise IntegrationError("enterprise API returned invalid JSON") from exc

    def _send_with_retry(self, request: Request) -> bytes:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return self.transport(request, self.timeout)
            except HTTPError as exc:
                last_error = exc
                retryable = exc.code == 429 or 500 <= exc.code < 600
                if not retryable or attempt == self.max_retries:
                    raise IntegrationError(
                        f"enterprise API request failed with HTTP {exc.code}"
                    ) from exc
            except URLError as exc:
                last_error = exc
                if attempt == self.max_retries:
                    raise IntegrationError("enterprise API request failed after retries") from exc
            time.sleep(self.retry_backoff_seconds * (2**attempt))
        raise IntegrationError("enterprise API request failed after retries") from last_error

    @staticmethod
    def _validate_items(data: Any, model: type[Any], resource: str) -> list[Any]:
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise IntegrationError(f"enterprise {resource} response must contain an items list")
        try:
            return TypeAdapter(list[model]).validate_python(items)
        except ValidationError as exc:
            raise IntegrationError(
                f"enterprise {resource} response failed schema validation"
            ) from exc
