from pathlib import Path

import pytest

from app.config import Settings


def test_real_mode_requires_model_key() -> None:
    with pytest.raises(ValueError, match="LLM_API_KEY"):
        Settings(agent_mode="real", llm_api_key=None).validate()


def test_demo_settings_accept_temporary_database(tmp_path: Path) -> None:
    settings = Settings(agent_mode="demo", database_path=tmp_path / "test.db")

    settings.validate()


def test_production_requires_api_key() -> None:
    with pytest.raises(ValueError, match="APP_API_KEY"):
        Settings(environment="production", api_key=None).validate()


def test_enterprise_http_backend_requires_url_and_token() -> None:
    with pytest.raises(ValueError, match="ENTERPRISE_BASE_URL"):
        Settings(tool_backend="enterprise_http").validate()
    with pytest.raises(ValueError, match="ENTERPRISE_API_TOKEN"):
        Settings(
            tool_backend="enterprise_http",
            enterprise_base_url="https://operations.example.internal",
        ).validate()


def test_production_enterprise_backend_requires_https() -> None:
    with pytest.raises(ValueError, match="HTTPS"):
        Settings(
            environment="production",
            api_key="app-key",
            tool_backend="enterprise_http",
            enterprise_base_url="http://operations.example.internal",
            enterprise_api_token="operations-key",
        ).validate()
