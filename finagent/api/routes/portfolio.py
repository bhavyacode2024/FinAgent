"""FastAPI routes for inspecting paper portfolio state and triggering data refresh cycles."""

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from finagent.agents.orchestrator import build_configured_orchestrator
from finagent.data.providers.csv_provider import CSVMarketDataProvider
from finagent.data.service import MarketDataService
from finagent.portfolio.engine import PaperTradingEngine
from finagent.portfolio.live_runner import LivePaperTradingRunner
from finagent.portfolio.persistence import create_portfolio_store

router = APIRouter(prefix="/portfolio", tags=["portfolio"])

# Default singleton runner using configured LLM/store with clean offline fallback
_DEFAULT_FIXTURE = (
    Path(__file__).resolve().parents[3]
    / "tests"
    / "fixtures"
    / "synthetic_offline_ohlcv.csv"
)
_default_provider = (
    CSVMarketDataProvider(_DEFAULT_FIXTURE) if _DEFAULT_FIXTURE.exists() else None
)
_default_runner = LivePaperTradingRunner(
    market_data_service=MarketDataService(
        provider=_default_provider,
        use_cache=False,
    ),
    orchestrator=build_configured_orchestrator(),
    engine=PaperTradingEngine(),
    store=create_portfolio_store(ping_timeout_ms=300),
)


class PortfolioRefreshRequest(BaseModel):
    """Request body for triggering a paper-trading refresh cycle."""

    symbols: list[str] = Field(default_factory=lambda: ["SYNTH_TEST"])
    start_date: date = Field(default=date(2025, 1, 1))
    end_date: date = Field(default=date(2025, 1, 16))
    as_of: Optional[datetime] = None


@router.get("/state")
def get_portfolio_state() -> dict[str, Any]:
    """Return latest portfolio snapshot, recent orders, and decision count."""
    latest = _default_runner.store.get_latest_snapshot()
    orders = _default_runner.store.list_orders(limit=25)
    decisions = _default_runner.store.list_decisions(limit=10)
    return {
        "latest_snapshot": latest.model_dump(mode="json") if latest else None,
        "recent_orders": [o.model_dump(mode="json") for o in orders],
        "decision_count": len(decisions),
    }


@router.post("/refresh")
def trigger_portfolio_refresh(payload: PortfolioRefreshRequest) -> dict[str, Any]:
    """Refresh market data, run the multi-agent workflow, and update paper holdings."""
    cutoff = payload.as_of or datetime(2025, 1, 16, 23, 59, tzinfo=timezone.utc)
    report = _default_runner.refresh_and_rebalance(
        symbols=payload.symbols,
        start_date=payload.start_date,
        end_date=payload.end_date,
        as_of=cutoff,
    )
    return {
        "decision_id": report.decision_id,
        "as_of_timestamp": report.as_of_timestamp.isoformat(),
        "refreshed_symbols": report.refreshed_symbols,
        "latest_prices": report.latest_prices,
        "approved_for_execution": report.orchestration_result.approved_for_execution,
        "target_weights": report.orchestration_result.final_proposal.target_weights,
        "orders_executed": len(report.orders_executed),
        "total_equity": report.portfolio_snapshot.total_equity,
        "cash": report.portfolio_snapshot.cash,
        "cycle_latency_ms": report.cycle_latency_ms,
        "monitoring_alerts": report.monitoring_alerts,
    }
