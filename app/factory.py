"""Dependency assembly kept outside HTTP routes and business logic."""

from __future__ import annotations

from app.agents import ReActAgent
from app.config import Settings
from app.integrations import EnterpriseHTTPAdapter, FixtureOperationsAdapter
from app.llm import DemoIncidentLLMClient, OpenAICompatibleLLMClient
from app.services.diagnosis import SYSTEM_PROMPT, DiagnosisService
from app.storage import InvestigationRepository
from app.tools import ErrorLogTool, KnowledgeSearchTool, ServiceHealthTool, ToolRegistry


def build_diagnosis_service(settings: Settings) -> DiagnosisService:
    repository = InvestigationRepository(settings.database_path)
    repository.initialize()
    if settings.agent_mode == "demo":
        llm = DemoIncidentLLMClient()
    else:
        llm = OpenAICompatibleLLMClient(
            api_key=settings.llm_api_key or "",
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            timeout=settings.llm_timeout,
        )
    if settings.tool_backend == "enterprise_http":
        operations = EnterpriseHTTPAdapter(
            base_url=settings.enterprise_base_url or "",
            api_token=settings.enterprise_api_token or "",
            timeout=settings.enterprise_timeout,
            max_retries=settings.enterprise_max_retries,
        )
    else:
        operations = FixtureOperationsAdapter()
    registry = ToolRegistry(
        [
            ServiceHealthTool(operations),
            ErrorLogTool(operations),
            KnowledgeSearchTool(operations),
        ]
    )
    agent = ReActAgent(
        llm=llm,
        registry=registry,
        system_prompt=SYSTEM_PROMPT,
        max_steps=settings.max_agent_steps,
        allow_write_tools=False,
    )
    return DiagnosisService(agent=agent, repository=repository)
