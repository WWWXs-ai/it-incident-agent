"""Deterministic model used for local demos and offline evaluation."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from app.llm.client import ChatMessage, LLMClient, LLMResponse, ToolCall


class DemoIncidentLLMClient(LLMClient):
    """Follow a fixed evidence-gathering policy without external API calls."""

    def complete(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        user_text = "\n".join(message.content or "" for message in messages if message.role == "user")
        service = self._extract_service(user_text)
        completed = {message.name for message in messages if message.role == "tool"}

        if "get_service_health" not in completed:
            return self._call("health-1", "get_service_health", {"service": service})
        if "query_error_logs" not in completed:
            return self._call("logs-1", "query_error_logs", {"service": service, "limit": 20})
        if "search_knowledge" not in completed:
            return self._call("knowledge-1", "search_knowledge", {"query": user_text, "limit": 3})

        tool_payloads = self._tool_payloads(messages)
        health = tool_payloads.get("get_service_health", {})
        logs = tool_payloads.get("query_error_logs", [])
        documents = tool_payloads.get("search_knowledge", [])
        error_rate = health.get("error_rate", "unknown") if isinstance(health, dict) else "unknown"
        active_release = health.get("active_release", "unknown") if isinstance(health, dict) else "unknown"
        log_count = len(logs) if isinstance(logs, list) else 0
        document_ids = [item.get("document_id") for item in documents if isinstance(item, dict)]
        summary = (
            f"Service {service} requires human review. Health error_rate={error_rate}, "
            f"active_release={active_release}; collected {log_count} error logs and "
            f"matched knowledge documents {document_ids}. Do not restart or roll back "
            "automatically; confirm the evidence with the on-call engineer."
        )
        return LLMResponse(content=summary, finish_reason="stop")

    @staticmethod
    def _call(call_id: str, name: str, arguments: dict[str, Any]) -> LLMResponse:
        return LLMResponse(
            tool_calls=[ToolCall(id=call_id, name=name, arguments=arguments)],
            finish_reason="tool_calls",
        )

    @staticmethod
    def _extract_service(text: str) -> str:
        match = re.search(r"\b([a-z][a-z0-9-]*-service)\b", text.lower())
        return match.group(1) if match else "order-service"

    @staticmethod
    def _tool_payloads(messages: Sequence[ChatMessage]) -> dict[str, Any]:
        payloads: dict[str, Any] = {}
        for message in messages:
            if message.role != "tool" or not message.name or not message.content:
                continue
            try:
                payloads[message.name] = json.loads(message.content)
            except json.JSONDecodeError:
                payloads[message.name] = message.content
        return payloads
