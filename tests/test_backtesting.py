"""Unit tests for Step 13: Walk-Forward Backtesting and Benchmark Comparison."""

from datetime import datetime, timedelta, timezone
import pandas as pd
import pytest

from finagent.agents.orchestrator import OrchestrationInput
from finagent.agents.technical import TechnicalAnalysisInput
from finagent.portfolio.backtester import (
    BacktestStepInput,
    WalkForwardBacktester,
)


def _build_synthetic_backtest_steps() -> list[BacktestStepInput]:
    base = datetime(2025, 1, 1, tzinfo=timezone.utc)
    full_df = pd.DataFrame(
        [
            {
                "timestamp": (base + timedelta(days=i)).isoformat(),
                "open": 100.0 + i * 1.5 - 0.5,
                "high": 100.0 + i * 1.5 + 1.0,
                "low": 100.0 + i * 1.5 - 1.0,
                "close": 100.0 + i * 1.5,
                "volume": 100_000,
            }
            for i in range(45)
        ]
    )

    steps: list[BacktestStepInput] = []
    for day_idx in (35, 38, 41, 44):
        as_of = base + timedelta(days=day_idx)
        px_a = float(full_df.loc[day_idx, "close"])
        steps.append(
            BacktestStepInput(
                orchestration_input=OrchestrationInput(
                    as_of=as_of,
                    symbols=["SYNTH_A", "SYNTH_B"],
                    sectors={"SYNTH_A": "Tech", "SYNTH_B": "Healthcare"},
                    technical_inputs={
                        "SYNTH_A": TechnicalAnalysisInput(
                            symbol="SYNTH_A", as_of=as_of, ohlcv_dataframe=full_df
                        ),
                        "SYNTH_B": TechnicalAnalysisInput(
                            symbol="SYNTH_B", as_of=as_of, ohlcv_dataframe=full_df
                        ),
                    },
                ),
                execution_prices={"SYNTH_A": px_a, "SYNTH_B": px_a * 0.5},
            )
        )
    return steps


def test_backtester_compares_finagent_against_equal_weight_and_buy_and_hold() -> None:
    """Verify WalkForwardBacktester evaluates FinAgent, Equal-Weight, and Buy-and-Hold."""
    steps = _build_synthetic_backtest_steps()
    backtester = WalkForwardBacktester(initial_capital=1_000_000.0)

    finagent_metrics = backtester.run_orchestrated_strategy(steps, "full_finagent")
    eqw_metrics = backtester.run_equal_weight_benchmark(steps)
    bnh_metrics = backtester.run_buy_and_hold_benchmark(steps)

    assert finagent_metrics.steps_evaluated == 4
    assert finagent_metrics.final_equity > 1_000_000.0
    assert finagent_metrics.cumulative_return > 0.0
    assert finagent_metrics.total_transaction_costs > 0.0

    assert eqw_metrics.steps_evaluated == 4
    assert bnh_metrics.steps_evaluated == 4
    # Buy and hold only trades on step 0, so its transaction costs are strictly lower than rebalanced eqw
    assert bnh_metrics.total_transaction_costs < eqw_metrics.total_transaction_costs


def test_backtester_rejects_out_of_order_timestamps() -> None:
    """Verify backtester enforces strict chronological step ordering."""
    steps = _build_synthetic_backtest_steps()
    reversed_steps = list(reversed(steps))
    backtester = WalkForwardBacktester()

    with pytest.raises(ValueError, match="strictly chronological"):
        backtester.run_orchestrated_strategy(reversed_steps)
