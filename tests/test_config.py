"""Unit tests for configuration loading and validation."""

import os
from unittest import mock

from finagent.core.config import Settings, get_settings


def test_default_settings_values() -> None:
    """Verify that default settings conform to the project specifications."""
    settings = Settings(_env_file=None)

    assert settings.PROJECT_NAME == "FinAgent"
    assert settings.PROJECT_VERSION == "0.1.0"
    assert settings.INITIAL_VIRTUAL_CAPITAL == 1_000_000.0
    assert settings.BASE_CURRENCY == "USD"
    assert settings.MAX_POSITION_WEIGHT == 0.20
    assert settings.MIN_CASH_WEIGHT == 0.05
    assert settings.MAX_DRAWDOWN_LIMIT == 0.15
    assert settings.VAR_CONFIDENCE_LEVEL == 0.95
    assert settings.LLM_PROVIDER == "mock"


def test_settings_environment_override() -> None:
    """Verify that environment variables cleanly override defaults."""
    custom_env = {
        "INITIAL_VIRTUAL_CAPITAL": "500000.0",
        "MAX_POSITION_WEIGHT": "0.10",
        "ENVIRONMENT": "production",
    }
    with mock.patch.dict(os.environ, custom_env):
        settings = Settings()
        assert settings.INITIAL_VIRTUAL_CAPITAL == 500_000.0
        assert settings.MAX_POSITION_WEIGHT == 0.10
        assert settings.ENVIRONMENT == "production"


def test_get_settings_caching() -> None:
    """Verify that get_settings returns a cached instance."""
    s1 = get_settings()
    s2 = get_settings()
    assert s1 is s2


def test_setup_logging_creates_log_file(tmp_path) -> None:
    """Verify that setup_logging configures handlers and creates a log file."""
    from finagent.core.logging import setup_logging

    log_dir = tmp_path / "logs"
    setup_logging(log_level="INFO", log_dir=log_dir, log_to_file=True)

    log_file = log_dir / "finagent.log"
    assert log_file.exists()
    assert "FinAgent logging initialized" in log_file.read_text(encoding="utf-8")

