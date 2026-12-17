"""Application settings and configuration management for FinAgent.

Uses Pydantic BaseSettings to read environment variables with sensible defaults
suitable for local development, testing, and research environments.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """FinAgent global application configuration."""

    # Application Metadata
    PROJECT_NAME: str = "FinAgent"
    PROJECT_VERSION: str = "0.1.0"
    ENVIRONMENT: Literal["development", "testing", "production"] = "development"
    DEBUG: bool = True
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_DIR: Path = Path("logs")

    # Virtual Portfolio & Paper Trading Limits
    INITIAL_VIRTUAL_CAPITAL: float = 1_000_000.0
    BASE_CURRENCY: str = "USD"
    DEFAULT_TRANSACTION_COST_BPS: float = 10.0  # 10 basis points (0.10%)
    DEFAULT_SLIPPAGE_BPS: float = 5.0  # 5 basis points (0.05%)

    # Risk Management Gate Constraints
    MAX_POSITION_WEIGHT: float = 0.20  # Max 20% in any single asset
    MIN_CASH_WEIGHT: float = 0.05  # Keep at least 5% cash buffer
    MAX_DRAWDOWN_LIMIT: float = 0.15  # 15% maximum portfolio drawdown limit
    VAR_CONFIDENCE_LEVEL: float = 0.95  # 95% Value at Risk confidence

    # Public Data Feeds (SEC EDGAR, FRED, Market Data)
    SEC_EDGAR_USER_AGENT: str = "FinAgentAcademicProject student@example.edu"
    FRED_API_KEY: str = Field(default="", description="St. Louis Fed economic data key")

    # LLM Provider Configuration
    LLM_PROVIDER: str = "mock"
    OPENAI_API_KEY: str = Field(default="", description="OpenAI-compatible API key")
    OPENAI_MODEL: str = "gpt-4o-mini"
    LLM_BASE_URL: str = Field(
        default="",
        description="Optional custom OpenAI-compatible base URL (e.g., Groq, Ollama, or Gemini)",
    )
    GEMINI_API_KEY: str = Field(
        default="",
        description="Google Gemini API key (can also be supplied via GOOGLE_API_KEY)",
    )
    GOOGLE_API_KEY: str = Field(
        default="",
        description="Alternative environment variable for Google Gemini API key",
    )
    GEMINI_MODEL: str = Field(
        default="gemini-2.5-flash",
        description="Google Gemini model identifier (e.g. gemini-2.5-flash, gemini-2.5-pro, gemini-flash-latest)",
    )
    FINBERT_LOCAL_ONLY: bool = Field(
        default=True,
        description="Restrict Hugging Face FinBERT loading to locally cached weights",
    )

    # Database and Vector Index
    PORTFOLIO_STORE_BACKEND: Literal["auto", "memory", "mongodb"] = "auto"
    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DATABASE: str = "finagent_dev"
    FAISS_INDEX_DIR: Path = Path("./data/faiss_index")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache()
def get_settings() -> Settings:
    """Return a cached singleton instance of application settings."""
    return Settings()
