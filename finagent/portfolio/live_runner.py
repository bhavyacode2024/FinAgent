"""Live / Scheduled Paper-Trading Data Refresh and Execution Runner (Step 14).

Connects MarketDataService, FinAgentOrchestrator, PaperTradingEngine, and
PortfolioStateStore so new market/macro/news/fundamental data can refresh the
multi-agent workflow and update the simulated paper portfolio.
"""

from datetime import date, datetime, timezone
import time
from typing import Optional

import pandas as pd
from pydantic import BaseModel, Field

from finagent.agents.fundamental import FundamentalAnalysisInput
from finagent.agents.macro import MacroAnalysisInput
from finagent.agents.orchestrator import (
    FinAgentOrchestrator,
    OrchestrationInput,
    OrchestrationResult,
)
from finagent.agents.portfolio_manager import PortfolioConstraints
from finagent.agents.sentiment import SentimentAnalysisInput
from finagent.agents.technical import TechnicalAnalysisInput
from finagent.data.service import MarketDataService
from finagent.portfolio.engine import (
    PaperTradingEngine,
    PortfolioSnapshot,
    SimulatedOrder,
)
from finagent.portfolio.persistence import InMemoryPortfolioStore, PortfolioStateStore
from finagent.risk.gate import calculate_max_drawdown


class LiveCycleReport(BaseModel):
    """Structured monitoring and execution report for a live paper-trading refresh cycle."""

    decision_id: str
    as_of_timestamp: datetime
    refreshed_symbols: list[str]
    latest_prices: dict[str, float]
    orchestration_result: OrchestrationResult
    orders_executed: list[SimulatedOrder]
    portfolio_snapshot: PortfolioSnapshot
    persisted_to_store: bool
    cycle_latency_ms: float = Field(..., ge=0.0)
    monitoring_alerts: list[str] = Field(default_factory=list)


class LivePaperTradingRunner:
    """Refreshes market data, runs the multi-agent graph, updates paper holdings, and persists state."""

    def __init__(
        self,
        market_data_service: Optional[MarketDataService] = None,
        orchestrator: Optional[FinAgentOrchestrator] = None,
        engine: Optional[PaperTradingEngine] = None,
        store: Optional[PortfolioStateStore] = None,
        constraints: Optional[PortfolioConstraints] = None,
    ) -> None:
        self.market_data_service = market_data_service or MarketDataService()
        self.orchestrator = orchestrator or FinAgentOrchestrator()
        self.engine = engine or PaperTradingEngine()
        self.store = store or InMemoryPortfolioStore()
        self.constraints = constraints or PortfolioConstraints()

    def refresh_and_rebalance(
        self,
        symbols: list[str],
        start_date: date,
        end_date: date,
        as_of: Optional[datetime] = None,
        sectors: Optional[dict[str, str]] = None,
        fundamental_inputs: Optional[dict[str, FundamentalAnalysisInput]] = None,
        sentiment_inputs: Optional[dict[str, SentimentAnalysisInput]] = None,
        macro_input: Optional[MacroAnalysisInput] = None,
    ) -> LiveCycleReport:
        """Fetch latest data up to `as_of`, run agent workflow, rebalance paper fund, and persist."""
        t0 = time.perf_counter()
        cutoff = as_of or datetime.now(timezone.utc)
        clean_symbols = [s.strip().upper() for s in symbols if s.strip()]
        if not clean_symbols:
            raise ValueError("At least one ticker symbol must be provided for live refresh.")

        technical_inputs: dict[str, TechnicalAnalysisInput] = {}
        latest_prices: dict[str, float] = {}
        returns_series_map: dict[str, pd.Series] = {}
        alerts: list[str] = []

        # 1. Refresh market OHLCV data for each symbol with strict `as_of` cutoff
        for sym in clean_symbols:
            hist = self.market_data_service.get_historical_data(
                symbol=sym,
                start_date=start_date,
                end_date=end_date,
                as_of=cutoff,
            )
            technical_inputs[sym] = TechnicalAnalysisInput(
                symbol=sym,
                ohlcv_dataframe=hist.dataframe,
                source_name=hist.provenance.source,
                as_of=cutoff,
            )
            latest_prices[sym] = float(hist.dataframe["close"].iloc[-1])
            s_ret = hist.dataframe.set_index("timestamp")["daily_return"].dropna()
            returns_series_map[sym] = s_ret

        asset_returns_df = (
            pd.DataFrame(returns_series_map).dropna(how="any")
            if returns_series_map
            else None
        )

        # 2. Compute current weights and current portfolio drawdown from engine history
        current_weights: dict[str, float] = {}
        current_dd = 0.0
        if self.engine.snapshot_history:
            latest_snap = self.engine.snapshot_history[-1]
            current_weights = dict(latest_snap.weights)
            if len(self.engine.snapshot_history) >= 2:
                equities = [self.engine.initial_capital] + [
                    s.total_equity for s in self.engine.snapshot_history
                ]
                eq_arr = pd.Series(equities).pct_change().dropna().to_numpy()
                current_dd = calculate_max_drawdown(eq_arr)

        # 3. Run multi-agent orchestrator cycle
        orch_input = OrchestrationInput(
            as_of=cutoff,
            symbols=clean_symbols,
            sectors=sectors or {},
            fundamental_inputs=fundamental_inputs or {},
            technical_inputs=technical_inputs,
            sentiment_inputs=sentiment_inputs or {},
            macro_input=macro_input,
            asset_returns_df=asset_returns_df,
            current_weights=current_weights,
            current_drawdown=current_dd,
            constraints=self.constraints,
        )
        orch_result = self.orchestrator.run_cycle(orch_input)

        if orch_result.revision_iterations > 0:
            alerts.append(
                f"Risk Manager required {orch_result.revision_iterations} revision(s) before execution."
            )
        if not orch_result.approved_for_execution:
            alerts.append(
                "Risk Gate rejected allocation after max revisions; defensive 100% cash applied."
            )

        # 4. Execute rebalance in PaperTradingEngine
        orders, snapshot = self.engine.rebalance_to_weights(
            target_weights=orch_result.final_proposal.target_weights,
            prices=latest_prices,
            timestamp=cutoff,
            decision_id=orch_result.decision_id,
        )

        # 5. Persist decision, orders, and snapshot
        self.store.save_decision(orch_result)
        self.store.save_orders(orders)
        self.store.save_snapshot(snapshot)

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return LiveCycleReport(
            decision_id=orch_result.decision_id,
            as_of_timestamp=cutoff,
            refreshed_symbols=clean_symbols,
            latest_prices=latest_prices,
            orchestration_result=orch_result,
            orders_executed=orders,
            portfolio_snapshot=snapshot,
            persisted_to_store=True,
            cycle_latency_ms=latency_ms,
            monitoring_alerts=alerts,
        )
