"""Unit tests for Live Paper-Trading Data Refresh & FastAPI Integration (Step 14)."""

from datetime import date, datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from finagent.api.main import create_app
from finagent.data.providers.csv_provider import CSVMarketDataProvider
from finagent.data.service import MarketDataService
from finagent.portfolio.engine import PaperTradingEngine
from finagent.portfolio.live_runner import LivePaperTradingRunner
from finagent.portfolio.persistence import InMemoryPortfolioStore

FIXTURE_CSV = (
    Path(__file__).resolve().parent / "fixtures" / "synthetic_offline_ohlcv.csv"
)


def test_live_paper_trading_runner_refreshes_and_persists() -> None:
    """Verify live runner refreshes market data up to `as_of`, rebalances, and persists."""
    service = MarketDataService(
        provider=CSVMarketDataProvider(FIXTURE_CSV),
        use_cache=False,
    )
    store = InMemoryPortfolioStore()
    engine = PaperTradingEngine(initial_capital=1_000_000.0)
    runner = LivePaperTradingRunner(
        market_data_service=service,
        engine=engine,
        store=store,
    )

    report = runner.refresh_and_rebalance(
        symbols=["SYNTH_TEST"],
        start_date=date(2025, 1, 1),
        end_date=date(2025, 1, 16),
        as_of=datetime(2025, 1, 16, 23, 59, tzinfo=timezone.utc),
    )

    assert report.persisted_to_store is True
    assert report.refreshed_symbols == ["SYNTH_TEST"]
    assert report.latest_prices["SYNTH_TEST"] == 120.0
    assert store.get_decision(report.decision_id) is not None
    assert store.get_latest_snapshot() is not None


def test_portfolio_fastapi_refresh_and_state_endpoints() -> None:
    """Verify POST /portfolio/refresh and GET /portfolio/state endpoints."""
    client = TestClient(create_app())

    refresh_resp = client.post(
        "/portfolio/refresh",
        json={
            "symbols": ["SYNTH_TEST"],
            "start_date": "2025-01-01",
            "end_date": "2025-01-16",
        },
    )
    assert refresh_resp.status_code == 200
    body = refresh_resp.json()
    assert body["refreshed_symbols"] == ["SYNTH_TEST"]
    assert body["total_equity"] > 0

    state_resp = client.get("/portfolio/state")
    assert state_resp.status_code == 200
    state_body = state_resp.json()
    assert state_body["latest_snapshot"] is not None
    assert state_body["decision_count"] >= 1
