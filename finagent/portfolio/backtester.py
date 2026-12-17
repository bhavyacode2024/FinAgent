"""Walk-Forward Backtesting and Benchmark Evaluation Engine (Step 13).

Compares the Multi-Agent FinAgent workflow against non-LLM and ablated baselines
(Equal-Weight, Buy-and-Hold, Technical-Only, Multi-Agent without Risk Gate)
with transaction costs, slippage, and zero look-ahead bias.
"""

from datetime import datetime
from typing import Callable, Optional

import numpy as np
from pydantic import BaseModel, Field

from finagent.agents.orchestrator import (
    FinAgentOrchestrator,
    OrchestrationInput,
    OrchestrationResult,
)
from finagent.portfolio.engine import PaperTradingEngine, PortfolioSnapshot
from finagent.risk.gate import (
    calculate_historical_cvar,
    calculate_historical_var,
    calculate_max_drawdown,
)


class BacktestStepInput(BaseModel):
    """Point-in-time decision context and execution prices at rebalance timestamp $t$."""

    orchestration_input: OrchestrationInput
    execution_prices: dict[str, float]


class BacktestPerformanceMetrics(BaseModel):
    """Risk-adjusted performance and decision-quality metrics for a backtest run."""

    strategy_name: str
    steps_evaluated: int
    initial_capital: float
    final_equity: float
    cumulative_return: float
    annualized_return: float
    annualized_volatility: float
    sharpe_ratio: float
    max_drawdown: float
    daily_var_95: float
    daily_cvar_95: float
    total_turnover: float
    total_transaction_costs: float
    risk_gate_revision_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    mean_agent_disagreement: float = Field(default=0.0, ge=0.0, le=1.0)
    snapshots: list[PortfolioSnapshot] = Field(default_factory=list)


def compute_backtest_metrics(
    strategy_name: str,
    snapshots: list[PortfolioSnapshot],
    total_turnover: float,
    orchestration_results: Optional[list[OrchestrationResult]] = None,
    trading_periods_per_year: int = 252,
) -> BacktestPerformanceMetrics:
    """Compute return, volatility, Sharpe, drawdown, VaR, CVaR, and decision quality."""
    if not snapshots:
        raise ValueError("Cannot compute backtest metrics on empty snapshot list.")

    init_cap = snapshots[0].initial_capital
    final_eq = snapshots[-1].total_equity
    cum_ret = (final_eq / init_cap) - 1.0
    n_steps = len(snapshots)

    # Periodic returns between consecutive snapshots (including initial capital -> snapshot[0])
    equities = np.array([init_cap] + [s.total_equity for s in snapshots], dtype=np.float64)
    period_returns = (equities[1:] / equities[:-1]) - 1.0

    if n_steps >= 2:
        ann_ret = float(((1.0 + cum_ret) ** (trading_periods_per_year / n_steps)) - 1.0)
        std_ret = float(np.std(period_returns, ddof=1))
        ann_vol = float(std_ret * np.sqrt(trading_periods_per_year))
        mean_ret = float(np.mean(period_returns))
        sharpe = (
            float((mean_ret / std_ret) * np.sqrt(trading_periods_per_year))
            if std_ret > 1e-12
            else 0.0
        )
    else:
        ann_ret = cum_ret
        ann_vol = 0.0
        sharpe = 0.0

    max_dd = calculate_max_drawdown(period_returns)
    var_95 = calculate_historical_var(period_returns, confidence_level=0.95)
    cvar_95 = calculate_historical_cvar(period_returns, confidence_level=0.95)
    tx_costs = snapshots[-1].total_transaction_costs

    rev_rate = 0.0
    mean_disagreement = 0.0
    if orchestration_results:
        revisions = sum(
            1
            for r in orchestration_results
            if r.revision_iterations > 0 or not r.approved_for_execution
        )
        rev_rate = float(revisions / len(orchestration_results))
        all_dis = [
            syn.disagreement_score
            for r in orchestration_results
            for syn in r.final_proposal.asset_syntheses.values()
        ]
        if all_dis:
            mean_disagreement = float(np.mean(all_dis))

    return BacktestPerformanceMetrics(
        strategy_name=strategy_name,
        steps_evaluated=n_steps,
        initial_capital=init_cap,
        final_equity=final_eq,
        cumulative_return=float(cum_ret),
        annualized_return=ann_ret,
        annualized_volatility=ann_vol,
        sharpe_ratio=sharpe,
        max_drawdown=max_dd,
        daily_var_95=var_95,
        daily_cvar_95=cvar_95,
        total_turnover=float(total_turnover),
        total_transaction_costs=tx_costs,
        risk_gate_revision_rate=rev_rate,
        mean_agent_disagreement=mean_disagreement,
        snapshots=snapshots,
    )


class WalkForwardBacktester:
    """Executes walk-forward evaluation across multi-agent and benchmark strategies."""

    def __init__(
        self,
        orchestrator: Optional[FinAgentOrchestrator] = None,
        initial_capital: float = 1_000_000.0,
        transaction_cost_bps: float = 10.0,
        slippage_bps: float = 5.0,
    ) -> None:
        self.orchestrator = orchestrator or FinAgentOrchestrator()
        self.initial_capital = initial_capital
        self.transaction_cost_bps = transaction_cost_bps
        self.slippage_bps = slippage_bps

    def run_orchestrated_strategy(
        self,
        steps: list[BacktestStepInput],
        strategy_name: str = "full_finagent",
        input_modifier: Optional[Callable[[OrchestrationInput], OrchestrationInput]] = None,
    ) -> BacktestPerformanceMetrics:
        """Run a multi-agent strategy through time, enforcing chronological order."""
        self._verify_chronological_steps(steps)
        engine = PaperTradingEngine(
            initial_capital=self.initial_capital,
            transaction_cost_bps=self.transaction_cost_bps,
            slippage_bps=self.slippage_bps,
        )

        current_weights: dict[str, float] = {}
        total_turnover = 0.0
        orch_results: list[OrchestrationResult] = []

        for step in steps:
            orch_in = step.orchestration_input.model_copy(
                update={"current_weights": dict(current_weights)}
            )
            if input_modifier is not None:
                orch_in = input_modifier(orch_in)

            res = self.orchestrator.run_cycle(orch_in)
            orch_results.append(res)

            target_w = res.final_proposal.target_weights
            total_turnover += res.final_proposal.estimated_turnover
            _, snap = engine.rebalance_to_weights(
                target_weights=target_w,
                prices=step.execution_prices,
                timestamp=orch_in.as_of,
                decision_id=res.decision_id,
            )
            current_weights = snap.weights

        return compute_backtest_metrics(
            strategy_name=strategy_name,
            snapshots=engine.snapshot_history,
            total_turnover=total_turnover,
            orchestration_results=orch_results,
        )

    def run_equal_weight_benchmark(
        self,
        steps: list[BacktestStepInput],
        min_cash_weight: float = 0.05,
    ) -> BacktestPerformanceMetrics:
        """Run non-AI Equal-Weight rebalanced benchmark."""
        self._verify_chronological_steps(steps)
        engine = PaperTradingEngine(
            initial_capital=self.initial_capital,
            transaction_cost_bps=self.transaction_cost_bps,
            slippage_bps=self.slippage_bps,
        )
        current_weights: dict[str, float] = {}
        total_turnover = 0.0

        for idx, step in enumerate(steps):
            syms = step.orchestration_input.symbols
            w_each = round((1.0 - min_cash_weight) / len(syms), 6)
            target_w = {s: w_each for s in syms}
            total_turnover += sum(
                abs(target_w.get(s, 0.0) - current_weights.get(s, 0.0))
                for s in set(target_w) | set(current_weights)
            )
            _, snap = engine.rebalance_to_weights(
                target_weights=target_w,
                prices=step.execution_prices,
                timestamp=step.orchestration_input.as_of,
                decision_id=f"eqw-{idx}",
            )
            current_weights = snap.weights

        return compute_backtest_metrics(
            strategy_name="equal_weight_benchmark",
            snapshots=engine.snapshot_history,
            total_turnover=total_turnover,
        )

    def run_buy_and_hold_benchmark(
        self,
        steps: list[BacktestStepInput],
        min_cash_weight: float = 0.05,
    ) -> BacktestPerformanceMetrics:
        """Run non-AI Buy-and-Hold benchmark (buys at step 0 and marks to market thereafter)."""
        self._verify_chronological_steps(steps)
        engine = PaperTradingEngine(
            initial_capital=self.initial_capital,
            transaction_cost_bps=self.transaction_cost_bps,
            slippage_bps=self.slippage_bps,
        )
        total_turnover = 0.0

        for idx, step in enumerate(steps):
            if idx == 0:
                syms = step.orchestration_input.symbols
                w_each = round((1.0 - min_cash_weight) / len(syms), 6)
                target_w = {s: w_each for s in syms}
                total_turnover = sum(target_w.values())
                engine.rebalance_to_weights(
                    target_weights=target_w,
                    prices=step.execution_prices,
                    timestamp=step.orchestration_input.as_of,
                    decision_id="bnh-0",
                )
            else:
                engine.mark_to_market(
                    prices=step.execution_prices,
                    timestamp=step.orchestration_input.as_of,
                )

        return compute_backtest_metrics(
            strategy_name="buy_and_hold_benchmark",
            snapshots=engine.snapshot_history,
            total_turnover=total_turnover,
        )

    @staticmethod
    def _verify_chronological_steps(steps: list[BacktestStepInput]) -> None:
        if not steps:
            raise ValueError("Backtest steps list cannot be empty.")
        prev_ts: Optional[datetime] = None
        for step in steps:
            ts = step.orchestration_input.as_of
            if prev_ts is not None and ts <= prev_ts:
                raise ValueError(
                    f"Backtest steps must be strictly chronological ({ts} <= {prev_ts})."
                )
            prev_ts = ts
