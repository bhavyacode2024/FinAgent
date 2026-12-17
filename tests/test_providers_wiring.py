"""Offline unit tests for Milestone 2 provider, sentiment/macro wiring, and persistence factories."""

from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import pytest

from finagent.agents.llm import (
    CallableMockLLMProvider,
    GeminiLLMProvider,
    OpenAICompatibleLLMProvider,
    UnconfiguredLLMProvider,
    create_llm_provider,
)
from finagent.agents.orchestrator import build_configured_orchestrator
from finagent.agents.sentiment_model import (
    DeterministicTestFinBERTModel,
    NewsArticleItem,
)
from finagent.core.config import Settings
from finagent.dashboard.live_feed import execute_live_ticker_simulation
from finagent.data.fred import MacroDataProvider, MacroObservation
from finagent.data.providers.base import MarketDataProvider
from finagent.data.service import MarketDataService
from finagent.portfolio.persistence import (
    InMemoryPortfolioStore,
    PersistenceUnavailableError,
    create_portfolio_store,
)


class _FixtureMarketProvider(MarketDataProvider):
    """TEST FIXTURE market provider for deterministic multi-asset simulations."""

    @property
    def provider_name(self) -> str:
        return "test_fixture_market"

    def fetch_ohlcv(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:
        dates = pd.date_range(start=start_date, end=end_date, freq="B", tz="UTC")
        sym = symbol.strip().upper()
        base = 120.0 if sym == "AAPL" else 220.0
        n = len(dates)
        closes = base + np.linspace(0.0, 12.0, n) + np.sin(np.arange(n) * 0.4) * 1.5
        return pd.DataFrame(
            {
                "timestamp": dates,
                "symbol": sym,
                "open": closes - 0.5,
                "high": closes + 1.0,
                "low": closes - 1.0,
                "close": closes,
                "volume": np.full(n, 1_500_000.0),
            }
        )


class _FixtureMacroProvider(MacroDataProvider):
    """TEST FIXTURE FRED-compatible provider with deterministic historical observations."""

    @property
    def provider_name(self) -> str:
        return "test_fixture_macro"

    def fetch_series_observations(
        self,
        series_id: str,
        start_date: date,
        end_date: date,
        as_of: datetime,
    ) -> list[MacroObservation]:
        base_vals = {
            "FEDFUNDS": (5.25, 5.00),
            "CPIAUCSL": (310.0, 311.5),
            "GDPC1": (22500.0, 22700.0),
            "UNRATE": (3.9, 4.0),
        }
        v0, v1 = base_vals.get(series_id, (100.0, 101.0))
        d0 = date(as_of.year - 1 if as_of.month <= 2 else as_of.year, max(1, as_of.month - 2), 1)
        d1 = date(as_of.year, as_of.month, 1)
        return [
            MacroObservation(
                series_id=series_id,
                observation_date=d0,
                available_at=datetime(d0.year, d0.month, 5, tzinfo=timezone.utc),
                value=v0,
                frequency="monthly",
                source=f"FIXTURE:{series_id}",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id=series_id,
                observation_date=d1,
                available_at=datetime(d1.year, d1.month, 5, tzinfo=timezone.utc),
                value=v1,
                frequency="monthly",
                source=f"FIXTURE:{series_id}",
                is_test_fixture=True,
            ),
        ]


def test_create_llm_provider_variants() -> None:
    assert isinstance(
        create_llm_provider(Settings(_env_file=None, LLM_PROVIDER="mock")), UnconfiguredLLMProvider
    )
    assert isinstance(
        create_llm_provider(Settings(_env_file=None, LLM_PROVIDER="unconfigured")),
        UnconfiguredLLMProvider,
    )

    # Cloud provider with missing/placeholder API key falls back safely
    assert isinstance(
        create_llm_provider(
            Settings(
                _env_file=None,
                LLM_PROVIDER="openai",
                OPENAI_API_KEY="your_openai_api_key_here",
            )
        ),
        UnconfiguredLLMProvider,
    )

    # Configured OpenAI-compatible & Groq providers
    openai_llm = create_llm_provider(
        Settings(
            _env_file=None,
            LLM_PROVIDER="openai",
            OPENAI_API_KEY="dummy-test-key",
            OPENAI_MODEL="gpt-4o-mini",
        )
    )
    assert isinstance(openai_llm, OpenAICompatibleLLMProvider)
    assert openai_llm.base_url == "https://api.openai.com/v1"
    assert openai_llm.model == "gpt-4o-mini"

    # Configured Gemini provider with GEMINI_API_KEY
    gemini_llm = create_llm_provider(
        Settings(
            _env_file=None,
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="dummy-gemini-key",
            GEMINI_MODEL="gemini-1.5-flash",
        )
    )
    assert isinstance(gemini_llm, GeminiLLMProvider)
    assert gemini_llm.base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert gemini_llm.model == "gemini-1.5-flash"
    assert gemini_llm.provider_name == "gemini:gemini-1.5-flash"
    assert gemini_llm.api_key == "dummy-gemini-key"

    # Gemini provider fallback with placeholder
    assert isinstance(
        create_llm_provider(
            Settings(
                _env_file=None,
                LLM_PROVIDER="gemini",
                GEMINI_API_KEY="your_gemini_api_key_here",
            )
        ),
        UnconfiguredLLMProvider,
    )

    # Gemini provider via GOOGLE_API_KEY alternate
    gemini_google_key = create_llm_provider(
        Settings(
            _env_file=None,
            LLM_PROVIDER="gemini",
            GOOGLE_API_KEY="dummy-google-key",
            GEMINI_MODEL="gemini-2.0-flash",
        )
    )
    assert isinstance(gemini_google_key, GeminiLLMProvider)
    assert gemini_google_key.api_key == "dummy-google-key"
    assert gemini_google_key.model == "gemini-2.0-flash"

    groq_llm = create_llm_provider(
        Settings(
            _env_file=None,
            LLM_PROVIDER="groq",
            OPENAI_API_KEY="dummy-groq-key",
            OPENAI_MODEL="llama-3.1-70b",
        )
    )
    assert isinstance(groq_llm, OpenAICompatibleLLMProvider)
    assert groq_llm.base_url == "https://api.groq.com/openai/v1"

    # Local Ollama does not require a cloud API key
    ollama_llm = create_llm_provider(
        Settings(_env_file=None, LLM_PROVIDER="ollama", OPENAI_MODEL="llama3.2")
    )
    assert isinstance(ollama_llm, OpenAICompatibleLLMProvider)
    assert ollama_llm.base_url == "http://localhost:11434/v1"
    assert ollama_llm.api_key == "ollama"

    # Explicit custom base URL overrides preset default
    custom_llm = create_llm_provider(
        Settings(
            _env_file=None,
            LLM_PROVIDER="openai_compatible",
            OPENAI_API_KEY="dummy-custom-key",
            LLM_BASE_URL="http://127.0.0.1:8080/v1/",
        )
    )
    assert isinstance(custom_llm, OpenAICompatibleLLMProvider)
    assert custom_llm.base_url == "http://127.0.0.1:8080/v1"

    with pytest.raises(ValueError, match="Unsupported LLM_PROVIDER"):
        create_llm_provider(Settings(_env_file=None, LLM_PROVIDER="unknown_provider"))


def test_create_portfolio_store_memory_and_auto_fallback() -> None:
    mem_store = create_portfolio_store(Settings(PORTFOLIO_STORE_BACKEND="memory"))
    assert isinstance(mem_store, InMemoryPortfolioStore)

    # Pointing 'auto' at an unused local port should fall back cleanly to InMemoryPortfolioStore
    auto_store = create_portfolio_store(
        Settings(
            PORTFOLIO_STORE_BACKEND="auto",
            MONGODB_URI="mongodb://127.0.0.1:59999",
        ),
        ping_timeout_ms=100,
    )
    assert isinstance(auto_store, InMemoryPortfolioStore)

    with pytest.raises((PersistenceUnavailableError, Exception)):
        create_portfolio_store(
            Settings(
                PORTFOLIO_STORE_BACKEND="mongodb",
                MONGODB_URI="mongodb://127.0.0.1:59999",
            ),
            ping_timeout_ms=100,
        )


def test_build_configured_orchestrator_injects_providers() -> None:
    llm = CallableMockLLMProvider(name="test_llm")
    sentiment_model = DeterministicTestFinBERTModel()
    macro_provider = _FixtureMacroProvider()

    orchestrator = build_configured_orchestrator(
        llm_provider=llm,
        sentiment_model=sentiment_model,
        macro_provider=macro_provider,
    )
    assert orchestrator.fundamental_agent.llm_provider is llm
    assert orchestrator.technical_agent.llm_provider is llm
    assert orchestrator.sentiment_agent.llm_provider is llm
    assert orchestrator.macro_agent.llm_provider is llm
    assert orchestrator.portfolio_manager.llm_provider is llm
    assert orchestrator.sentiment_agent.sentiment_model is sentiment_model
    assert orchestrator.macro_agent.data_provider is macro_provider


def test_execute_live_ticker_simulation_with_sentiment_macro_and_persistence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PORTFOLIO_STORE_BACKEND", "memory")
    as_of = datetime(2025, 4, 15, 16, 0, tzinfo=timezone.utc)
    service = MarketDataService(provider=_FixtureMarketProvider(), use_cache=False)
    articles_by_symbol = {
        "AAPL": [
            NewsArticleItem(
                article_id="art-aapl-1",
                symbol="AAPL",
                published_at=datetime(2025, 4, 14, 12, 0, tzinfo=timezone.utc),
                source="FixtureWire",
                headline="Apple posts strong quarterly demand and expanding services revenue",
                article_text="Services and flagship device demand drove strong quarterly beats.",
                is_test_fixture=True,
            ),
            # Future article after as_of must be ignored (zero look-ahead bias)
            NewsArticleItem(
                article_id="art-aapl-future",
                symbol="AAPL",
                published_at=datetime(2025, 4, 20, 12, 0, tzinfo=timezone.utc),
                source="FixtureWire",
                headline="Future leak headline that must be excluded",
                article_text="Future leak text.",
                is_test_fixture=True,
            ),
        ],
        "MSFT": [
            NewsArticleItem(
                article_id="art-msft-1",
                symbol="MSFT",
                published_at=datetime(2025, 4, 14, 15, 0, tzinfo=timezone.utc),
                source="FixtureWire",
                headline="Microsoft Azure cloud growth accelerates",
                article_text="Enterprise AI workloads supported cloud margin expansion.",
                is_test_fixture=True,
            )
        ],
    }

    sim = execute_live_ticker_simulation(
        symbols=["AAPL", "MSFT"],
        market_data_service=service,
        as_of=as_of,
        lookback_days=120,
        llm_provider=CallableMockLLMProvider(name="custom_test_llm"),
        sentiment_model=DeterministicTestFinBERTModel(),
        macro_provider=_FixtureMacroProvider(),
        sentiment_articles_by_symbol=articles_by_symbol,
        include_live_macro=True,
        persist_cycle=True,
    )

    assert sim["llm_provider_name"] == "custom_test_llm"
    assert sim["sentiment_news_count"] == 3
    assert sim["macro_live_used"] is True
    assert sim["persisted_store_backend"] == "memory"

    result = sim["orchestration_result"]
    assert "AAPL" in result.sentiment_reports
    assert "MSFT" in result.sentiment_reports
    # Only the non-future article should be scored for AAPL
    assert result.sentiment_reports["AAPL"].aggregate_sentiment.analyzed_article_count == 1
    assert result.macro_report is not None
    assert len(result.macro_report.series_summaries) == 4


def test_gemini_llm_provider_generate_structured(monkeypatch: pytest.MonkeyPatch) -> None:
    from pydantic import BaseModel

    class DummyAnalysis(BaseModel):
        summary: str
        score: float

    gemini = GeminiLLMProvider(
        api_key="gemini-test-secret-key",
        model="gemini-1.5-flash",
    )
    assert gemini.provider_name == "gemini:gemini-1.5-flash"
    assert gemini.base_url == "https://generativelanguage.googleapis.com/v1beta/openai"

    captured_requests = []

    class MockResponse:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {
                "choices": [
                    {
                        "message": {
                            "content": '{"summary": "Robust earnings beat", "score": 0.85}'
                        }
                    }
                ]
            }

    class MockClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self) -> "MockClient":
            return self

        def __exit__(self, *args) -> None:
            pass

        def post(self, url: str, headers: dict, json: dict) -> MockResponse:
            captured_requests.append({"url": url, "headers": headers, "json": json})
            return MockResponse()

    monkeypatch.setattr("httpx.Client", MockClient)

    result = gemini.generate_structured(
        system_prompt="You are a financial analyst.",
        user_prompt="Analyze Q3 earnings.",
        response_model=DummyAnalysis,
    )

    assert isinstance(result, DummyAnalysis)
    assert result.summary == "Robust earnings beat"
    assert result.score == 0.85
    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert req["url"] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert req["headers"]["Authorization"] == "Bearer gemini-test-secret-key"
    assert req["json"]["model"] == "gemini-1.5-flash"
    assert req["json"]["response_format"] == {"type": "json_object"}

