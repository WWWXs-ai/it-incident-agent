"""Bounded ReAct-style execution loop with tool policy and audit events."""

from __future__ import annotations

import hashlib
import json
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from app.audit import AuditEvent, InMemoryAuditSink
from app.llm import ChatMessage, LLMClient, LLMError
from app.tools import ToolError, ToolRegistry
from app.tools.registry import to_jsonable


class AgentRunStatus(str, Enum):
    COMPLETED = "completed"
    MAX_STEPS = "max_steps"
    FAILED = "failed"
    POLICY_BLOCKED = "policy_blocked"


class ToolExecution(BaseModel):
    call_id: str
    tool_name: str
    arguments: dict[str, Any]
    success: bool
    result: Any = None
    error: str | None = None


class AgentRunResult(BaseModel):
    status: AgentRunStatus
    final_answer: str
    messages: list[ChatMessage]
    tool_executions: list[ToolExecution] = Field(default_factory=list)
    audit_events: list[AuditEvent] = Field(default_factory=list)
    model_calls: int = 0


class ReActAgent:
    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        system_prompt: str,
        max_steps: int = 8,
        max_tool_errors: int = 3,
        max_identical_calls: int = 2,
        allow_write_tools: bool = False,
    ) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        self.llm = llm
        self.registry = registry
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        self.max_tool_errors = max_tool_errors
        self.max_identical_calls = max_identical_calls
        self.allow_write_tools = allow_write_tools

    def run(self, task: str) -> AgentRunResult:
        if not task.strip():
            raise ValueError("task must not be empty")

        audit = InMemoryAuditSink()
        messages = [
            ChatMessage(role="system", content=self.system_prompt),
            ChatMessage(role="user", content=task),
        ]
        executions: list[ToolExecution] = []
        signatures: dict[str, int] = {}
        tool_errors = 0
        audit.emit("run_started", {"task": task, "tool_count": len(self.registry)})

        for step in range(1, self.max_steps + 1):
            audit.emit("model_requested", {"step": step, "message_count": len(messages)})
            try:
                response = self.llm.complete(messages, tools=self.registry.definitions())
            except LLMError as exc:
                audit.emit("model_failed", {"step": step, "error": str(exc)})
                return self._result(
                    AgentRunStatus.FAILED,
                    f"Model request failed: {exc}",
                    messages,
                    executions,
                    audit,
                    step,
                )

            messages.append(
                ChatMessage(
                    role="assistant",
                    content=response.content,
                    tool_calls=response.tool_calls,
                )
            )
            audit.emit(
                "model_responded",
                {"step": step, "tool_calls": [call.name for call in response.tool_calls]},
            )

            if not response.requests_tool_calls:
                answer = (response.content or "").strip()
                if not answer:
                    audit.emit("run_failed", {"reason": "empty final response"})
                    return self._result(
                        AgentRunStatus.FAILED,
                        "Model returned an empty final response.",
                        messages,
                        executions,
                        audit,
                        step,
                    )
                audit.emit("run_completed", {"step": step, "tool_calls": len(executions)})
                return self._result(
                    AgentRunStatus.COMPLETED,
                    answer,
                    messages,
                    executions,
                    audit,
                    step,
                )

            for call in response.tool_calls:
                signature = self._signature(call.name, call.arguments)
                signatures[signature] = signatures.get(signature, 0) + 1
                if signatures[signature] > self.max_identical_calls:
                    audit.emit("policy_blocked", {"tool": call.name, "reason": "repeated call"})
                    return self._result(
                        AgentRunStatus.POLICY_BLOCKED,
                        f"Repeated tool call blocked: {call.name}",
                        messages,
                        executions,
                        audit,
                        step,
                    )

                audit.emit("tool_requested", {"tool": call.name, "arguments": call.arguments})
                try:
                    result = self.registry.invoke(
                        call.name,
                        call.arguments,
                        allow_write=self.allow_write_tools,
                    )
                    json_result = json.dumps(to_jsonable(result), ensure_ascii=True, sort_keys=True)
                    execution = ToolExecution(
                        call_id=call.id,
                        tool_name=call.name,
                        arguments=call.arguments,
                        success=True,
                        result=to_jsonable(result),
                    )
                    audit.emit("tool_succeeded", {"tool": call.name})
                except ToolError as exc:
                    tool_errors += 1
                    json_result = json.dumps({"error": str(exc)}, ensure_ascii=True)
                    execution = ToolExecution(
                        call_id=call.id,
                        tool_name=call.name,
                        arguments=call.arguments,
                        success=False,
                        error=str(exc),
                    )
                    audit.emit("tool_failed", {"tool": call.name, "error": str(exc)})

                executions.append(execution)
                messages.append(
                    ChatMessage(
                        role="tool",
                        name=call.name,
                        tool_call_id=call.id,
                        content=json_result,
                    )
                )
                if tool_errors > self.max_tool_errors:
                    audit.emit("run_failed", {"reason": "tool error budget exceeded"})
                    return self._result(
                        AgentRunStatus.FAILED,
                        "Tool error budget exceeded.",
                        messages,
                        executions,
                        audit,
                        step,
                    )

        audit.emit("run_stopped", {"reason": "maximum steps reached"})
        return self._result(
            AgentRunStatus.MAX_STEPS,
            "Agent stopped after reaching the maximum number of steps.",
            messages,
            executions,
            audit,
            self.max_steps,
        )

    @staticmethod
    def _signature(name: str, arguments: dict[str, Any]) -> str:
        raw = f"{name}:{json.dumps(arguments, sort_keys=True, ensure_ascii=True)}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def _result(
        status: AgentRunStatus,
        answer: str,
        messages: list[ChatMessage],
        executions: list[ToolExecution],
        audit: InMemoryAuditSink,
        model_calls: int,
    ) -> AgentRunResult:
        return AgentRunResult(
            status=status,
            final_answer=answer,
            messages=messages,
            tool_executions=executions,
            audit_events=audit.events,
            model_calls=model_calls,
        )
