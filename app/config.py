"""Environment-backed application configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class Settings:
    app_name: str = "IT Incident Agent"
    environment: str = "development"
    agent_mode: Literal["demo", "real"] = "demo"
    database_path: Path = Path("data/incident_agent.db")
    api_key: str | None = None
    llm_api_key: str | None = None
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_timeout: float = 60.0
    max_agent_steps: int = 8
    tool_backend: Literal["fixture", "enterprise_http"] = "fixture"
    enterprise_base_url: str | None = None
    enterprise_api_token: str | None = None
    enterprise_timeout: float = 5.0
    enterprise_max_retries: int = 2

    @classmethod
    def from_env(cls) -> Settings:
        mode = os.getenv("AGENT_MODE", "demo").lower()
        if mode not in {"demo", "real"}:
            raise ValueError("AGENT_MODE must be demo or real")
        tool_backend = os.getenv("TOOL_BACKEND", "fixture").lower()
        if tool_backend not in {"fixture", "enterprise_http"}:
            raise ValueError("TOOL_BACKEND must be fixture or enterprise_http")
        settings = cls(
            app_name=os.getenv("APP_NAME", "IT Incident Agent"),
            environment=os.getenv("APP_ENV", "development"),
            agent_mode=mode,  # type: ignore[arg-type]
            database_path=Path(os.getenv("DATABASE_PATH", "data/incident_agent.db")),
            api_key=os.getenv("APP_API_KEY") or None,
            llm_api_key=os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or None,
            llm_model=os.getenv("LLM_MODEL_ID", "gpt-4o-mini"),
            llm_base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
            llm_timeout=float(os.getenv("LLM_TIMEOUT", "60")),
            max_agent_steps=int(os.getenv("MAX_AGENT_STEPS", "8")),
            tool_backend=tool_backend,  # type: ignore[arg-type]
            enterprise_base_url=os.getenv("ENTERPRISE_BASE_URL") or None,
            enterprise_api_token=os.getenv("ENTERPRISE_API_TOKEN") or None,
            enterprise_timeout=float(os.getenv("ENTERPRISE_TIMEOUT", "5")),
            enterprise_max_retries=int(os.getenv("ENTERPRISE_MAX_RETRIES", "2")),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.environment.lower() == "production" and not self.api_key:
            raise ValueError("APP_API_KEY is required when APP_ENV=production")
        if self.agent_mode == "real" and not self.llm_api_key:
            raise ValueError("LLM_API_KEY is required when AGENT_MODE=real")
        if self.llm_timeout <= 0:
            raise ValueError("LLM_TIMEOUT must be positive")
        if not 1 <= self.max_agent_steps <= 30:
            raise ValueError("MAX_AGENT_STEPS must be between 1 and 30")
        if self.tool_backend == "enterprise_http":
            if not self.enterprise_base_url:
                raise ValueError("ENTERPRISE_BASE_URL is required for enterprise_http tools")
            if not self.enterprise_api_token:
                raise ValueError("ENTERPRISE_API_TOKEN is required for enterprise_http tools")
            if self.environment.lower() == "production" and not self.enterprise_base_url.startswith(
                "https://"
            ):
                raise ValueError("ENTERPRISE_BASE_URL must use HTTPS in production")
        if self.enterprise_timeout <= 0:
            raise ValueError("ENTERPRISE_TIMEOUT must be positive")
        if not 0 <= self.enterprise_max_retries <= 5:
            raise ValueError("ENTERPRISE_MAX_RETRIES must be between 0 and 5")
