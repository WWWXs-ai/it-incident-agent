import json
from urllib.error import HTTPError

import pytest

from app.llm import (
    ChatMessage,
    FakeLLMClient,
    LLMError,
    LLMResponse,
    OpenAICompatibleLLMClient,
    ToolCall,
)


def test_fake_client_returns_responses_in_order_and_records_context() -> None:
    client = FakeLLMClient(
        [
            LLMResponse(content="first"),
            LLMResponse(content="second"),
        ]
    )
    messages = [ChatMessage(role="user", content="diagnose this")]

    assert client.complete(messages).content == "first"
    assert client.complete(messages).content == "second"
    assert len(client.requests) == 2


def test_fake_client_fails_when_responses_are_exhausted() -> None:
    client = FakeLLMClient([])

    with pytest.raises(LLMError, match="no remaining"):
        client.complete([ChatMessage(role="user", content="hello")])


def test_tool_call_response_is_normalized() -> None:
    response = LLMResponse(
        content=None,
        tool_calls=[
            ToolCall(
                id="call-1",
                name="get_service_health",
                arguments={"service": "order-service"},
            )
        ],
    )

    assert response.requests_tool_calls is True
    assert response.tool_calls[0].arguments["service"] == "order-service"


def test_openai_compatible_client_builds_request_and_parses_tool_call() -> None:
    captured: dict[str, object] = {}

    def transport(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["auth"] = request.headers["Authorization"]
        return json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "function": {
                                        "name": "get_service_health",
                                        "arguments": '{"service":"order-service"}',
                                    },
                                }
                            ],
                        }
                    }
                ]
            }
        ).encode("utf-8")

    client = OpenAICompatibleLLMClient(
        api_key="test-key",
        model="test-model",
        base_url="https://example.test/v1",
        timeout=12,
        transport=transport,
    )
    response = client.complete([ChatMessage(role="user", content="check order")])

    assert captured["url"] == "https://example.test/v1/chat/completions"
    assert captured["timeout"] == 12
    assert captured["auth"] == "Bearer test-key"
    assert captured["body"]["model"] == "test-model"
    assert response.tool_calls[0].name == "get_service_health"


def test_openai_compatible_client_rejects_invalid_configuration() -> None:
    with pytest.raises(ValueError, match="api_key"):
        OpenAICompatibleLLMClient(api_key="", model="test-model")


def test_openai_client_serializes_assistant_tool_calls() -> None:
    captured = {}

    def transport(request, _timeout):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return json.dumps(
            {"choices": [{"message": {"content": "done"}, "finish_reason": "stop"}]}
        ).encode()

    client = OpenAICompatibleLLMClient(
        api_key="test-key",
        model="test-model",
        transport=transport,
    )
    client.complete(
        [
            ChatMessage(
                role="assistant",
                tool_calls=[
                    ToolCall(
                        id="call-1",
                        name="get_service_health",
                        arguments={"service": "order-service"},
                    )
                ],
            ),
            ChatMessage(
                role="tool",
                name="get_service_health",
                tool_call_id="call-1",
                content='{"status":"degraded"}',
            ),
        ]
    )

    assistant = captured["body"]["messages"][0]
    assert assistant["tool_calls"][0]["function"]["name"] == "get_service_health"
    assert captured["body"]["messages"][1]["tool_call_id"] == "call-1"


def test_openai_client_retries_rate_limit_then_succeeds() -> None:
    attempts = 0

    def transport(_request, _timeout):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise HTTPError("https://example.test", 429, "rate limited", {}, None)
        return json.dumps({"choices": [{"message": {"content": "done"}}]}).encode()

    client = OpenAICompatibleLLMClient(
        api_key="test-key",
        model="test-model",
        transport=transport,
        max_retries=1,
        retry_backoff_seconds=0,
    )

    assert client.complete([ChatMessage(role="user", content="hello")]).content == "done"
    assert attempts == 2


def test_openai_client_does_not_retry_bad_request() -> None:
    def transport(_request, _timeout):
        raise HTTPError("https://example.test", 400, "bad request", {}, None)

    client = OpenAICompatibleLLMClient(
        api_key="test-key",
        model="test-model",
        transport=transport,
        max_retries=2,
        retry_backoff_seconds=0,
    )

    with pytest.raises(LLMError, match="HTTP 400"):
        client.complete([ChatMessage(role="user", content="hello")])


def test_openai_client_rejects_invalid_json_response() -> None:
    client = OpenAICompatibleLLMClient(
        api_key="test-key",
        model="test-model",
        transport=lambda _request, _timeout: b"not-json",
    )

    with pytest.raises(LLMError, match="invalid JSON"):
        client.complete([ChatMessage(role="user", content="hello")])
