"""A small provider-neutral interface for chat-completion models.

The agent layer depends on ``LLMClient.complete`` only. Provider-specific HTTP
details stay inside ``OpenAICompatibleLLMClient``.
"""

from __future__ import annotations

import json
import os
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class LLMError(RuntimeError):
    """Raised when a model request or response cannot be handled."""


class ToolCall(BaseModel):
    """A structured request from a model to execute one registered tool."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    arguments: dict[str, Any]

    model_config = ConfigDict(extra="forbid")


class ChatMessage(BaseModel):
    """A provider-neutral message passed to a chat model."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")


class LLMResponse(BaseModel):
    """Normalized model output consumed by the Agent runtime."""

    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    raw: dict[str, Any] | None = None
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None

    model_config = ConfigDict(extra="forbid")

    @property
    def requests_tool_calls(self) -> bool:
        return bool(self.tool_calls)


class LLMClient(ABC):
    """Provider-independent interface used by agents."""

    @abstractmethod
    def complete(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        """Return one normalized response for a conversation."""


class FakeLLMClient(LLMClient):
    """Deterministic client for unit and integration tests.

    Responses are returned in order. Every request is recorded so tests can
    assert that the agent appended the expected context.
    """

    def __init__(self, responses: Iterable[LLMResponse]) -> None:
        self._responses = list(responses)
        self.requests: list[tuple[list[ChatMessage], list[dict[str, Any]]]] = []

    def complete(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        if not self._responses:
            raise LLMError("FakeLLMClient has no remaining responses")

        self.requests.append((list(messages), list(tools or [])))
        return self._responses.pop(0)


Transport = Callable[[Request, float], bytes]


def _default_transport(request: Request, timeout: float) -> bytes:
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - URL is configured by the caller.
        return response.read()


@dataclass
class OpenAICompatibleLLMClient(LLMClient):
    """Client for OpenAI-compatible ``/chat/completions`` endpoints."""

    api_key: str
    model: str
    base_url: str = "https://api.openai.com/v1"
    timeout: float = 60.0
    max_retries: int = 2
    retry_backoff_seconds: float = 0.25
    transport: Transport = _default_transport

    def __post_init__(self) -> None:
        if not self.api_key.strip():
            raise ValueError("api_key must not be empty")
        if not self.model.strip():
            raise ValueError("model must not be empty")
        if not self.base_url.strip():
            raise ValueError("base_url must not be empty")
        if self.timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        if self.max_retries < 0:
            raise ValueError("max_retries must not be negative")

    @classmethod
    def from_env(cls) -> OpenAICompatibleLLMClient:
        """Build a client from conventional environment variables."""

        api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("set LLM_API_KEY or OPENAI_API_KEY")
        return cls(
            api_key=api_key,
            model=os.getenv("LLM_MODEL_ID", "gpt-4o-mini"),
            base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
            timeout=float(os.getenv("LLM_TIMEOUT", "60")),
            max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
        )

    def complete(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        payload = {
            "model": self.model,
            "messages": [self._serialize_message(message) for message in messages],
        }
        if tools:
            payload["tools"] = list(tools)

        request = Request(
            self._endpoint(),
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        body = self._send_with_retry(request)
        try:
            decoded = json.loads(body.decode("utf-8"))
            return self._parse_response(decoded)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LLMError("model returned invalid JSON") from exc
        except (KeyError, IndexError, TypeError, ValidationError) as exc:
            raise LLMError("model response has an unexpected shape") from exc

    def _endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        return base if base.endswith("/chat/completions") else f"{base}/chat/completions"

    @staticmethod
    def _serialize_message(message: ChatMessage) -> dict[str, Any]:
        serialized: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.name:
            serialized["name"] = message.name
        if message.tool_call_id:
            serialized["tool_call_id"] = message.tool_call_id
        if message.tool_calls:
            serialized["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.arguments, ensure_ascii=True),
                    },
                }
                for call in message.tool_calls
            ]
        return serialized

    def _send_with_retry(self, request: Request) -> bytes:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return self.transport(request, self.timeout)
            except HTTPError as exc:
                last_error = exc
                retryable = exc.code == 429 or 500 <= exc.code < 600
                if not retryable or attempt == self.max_retries:
                    raise LLMError(f"model request failed with HTTP {exc.code}") from exc
            except URLError as exc:
                last_error = exc
                if attempt == self.max_retries:
                    raise LLMError(f"model request failed: {exc.reason}") from exc
            time.sleep(self.retry_backoff_seconds * (2**attempt))
        raise LLMError("model request failed after retries") from last_error

    @staticmethod
    def _parse_response(data: dict[str, Any]) -> LLMResponse:
        choice = data["choices"][0]
        message = choice["message"]
        tool_calls: list[ToolCall] = []
        for item in message.get("tool_calls", []) or []:
            function = item["function"]
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                arguments = json.loads(arguments)
            if not isinstance(arguments, dict):
                raise TypeError("tool arguments must be an object")
            tool_calls.append(
                ToolCall(
                    id=item["id"],
                    name=function["name"],
                    arguments=arguments,
                )
            )

        usage = data.get("usage") or {}
        return LLMResponse(
            content=message.get("content"),
            tool_calls=tool_calls,
            raw=data,
            finish_reason=choice.get("finish_reason"),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )
