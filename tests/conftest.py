"""Shared pytest fixtures for FinAgent test suite."""

from typing import Generator

from fastapi.testclient import TestClient
import pytest

from finagent.api.main import create_app
from finagent.core.config import Settings, get_settings


def get_test_settings() -> Settings:
    """Return isolated Settings instance configured for automated testing."""
    return Settings(
        ENVIRONMENT="testing",
        DEBUG=True,
        LOG_LEVEL="WARNING",
        LLM_PROVIDER="mock",
    )


@pytest.fixture(scope="module")
def client() -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient with overridden test settings."""
    app = create_app()
    app.dependency_overrides[get_settings] = get_test_settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
