"""Unit tests for Walk-Forward, Ablation, and Sensitivity Research Experiments (Step 15)."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from finagent.agents.fundamental import FundamentalAnalysisInput
from finagent.agents.fundamental_metrics import FinancialStatementPeriod
from finagent.agents.orchestrator import OrchestrationInput
from finagent.agents.sentiment import NewsArticleItem, SentimentAnalysisInput
from finagent.agents.technical import TechnicalAnalysisInput
from finagent.experiments.runner import (
    generate_walk_forward_splits,
    run_ablation_study,
    run_sensitivity_analysis,
    run_walk_forward_experiment,
)
from finagent.portfolio.backtester import BacktestStepInput


def _make_ohlcv_df(closes: list[float], end_ts: datetime) -> pd.DataFrame:
    n = len(closes)
    dates = [end_ts - timedelta(days=n - 1 - i) for i in range(n)]
    arr = np.array(closes, dtype=float)
    return pd.DataFrame(
        {
            "timestamp": dates,
            "open": arr - 0.5,
            "high": arr + 1.5,
            "low": arr - 1.5,
            "close": arr,
            "volume": np.full(n, 150_000.0),
        }
    )


def _build_experiment_steps(num_steps: int = 4) -> list[BacktestStepInput]:
    base_ts = datetime(2025, 4, 1, tzinfo=timezone.utc)
    steps: list[BacktestStepInput] = []

    for i in range(num_steps):
        ts = base_ts + timedelta(days=7 * i)
        px_a = 100.0 + 4.0 * i
        px_b = 80.0 + 1.5 * i

        df_a = _make_ohlcv_df([90.0 + 0.5 * k + i for k in range(35)], ts)
        df_b = _make_ohlcv_df([75.0 + 0.2 * k + i for k in range(35)], ts)

        f_in_a = FundamentalAnalysisInput(
            symbol="SYNTH_A",
            as_of=ts,
            current_period=FinancialStatementPeriod(
                fiscal_period="FY2024",
                period_end_date=datetime(2024, 12, 31).date(),
                filing_date=datetime(2025, 2, 1, tzinfo=timezone.utc),
                source_reference="SYNTH-10K-2024",
                revenue=1_200_000.0,
                operating_income=260_000.0,
                net_income=200_000.0,
                operating_cash_flow=240_000.0,
                capital_expenditures=40_000.0,
                total_assets=1_500_000.0,
                total_equity=900_000.0,
                total_debt=200_000.0,
                cash_and_equivalents=300_000.0,
                current_assets=600_000.0,
                current_liabilities=250_000.0,
            ),
            previous_period=FinancialStatementPeriod(
                fiscal_period="FY2023",
                period_end_date=datetime(2023, 12, 31).date(),
                filing_date=datetime(2024, 2, 1, tzinfo=timezone.utc),
                source_reference="SYNTH-10K-2023",
                revenue=1_000_000.0,
                operating_income=200_000.0,
                net_income=150_000.0,
                operating_cash_flow=180_000.0,
                capital_expenditures=35_000.0,
                total_assets=1_300_000.0,
                total_equity=800_000.0,
                total_debt=220_000.0,
                cash_and_equivalents=250_000.0,
                current_assets=500_000.0,
                current_liabilities=240_000.0,
            ),
        )

        s_in_a = SentimentAnalysisInput(
            symbol="SYNTH_A",
            as_of=ts,
            articles=[
                NewsArticleItem(
                    article_id=f"n-{i}",
                    symbol="SYNTH_A",
                    headline="Synthetic Alpha expands operating margins and recurring revenue",
                    article_text="Strong demand continues to drive earnings growth.",
                    source="synthetic_news_fixture",
                    published_at=ts - timedelta(hours=6),
                    is_test_fixture=True,
                )
            ],
        )

        orch_in = OrchestrationInput(
            as_of=ts,
            symbols=["SYNTH_A", "SYNTH_B"],
            sectors={"SYNTH_A": "TECH", "SYNTH_B": "INDUSTRIAL"},
            fundamental_inputs={"SYNTH_A": f_in_a},
            technical_inputs={
                "SYNTH_A": TechnicalAnalysisInput(
                    symbol="SYNTH_A", ohlcv_dataframe=df_a, as_of=ts
                ),
                "SYNTH_B": TechnicalAnalysisInput(
                    symbol="SYNTH_B", ohlcv_dataframe=df_b, as_of=ts
                ),
            },
            sentiment_inputs={"SYNTH_A": s_in_a},
        )
        steps.append(
            BacktestStepInput(
                orchestration_input=orch_in,
                execution_prices={"SYNTH_A": px_a, "SYNTH_B": px_b},
            )
        )
    return steps


def test_walk_forward_splits_and_experiment_runner() -> None:
    """Verify rolling walk-forward splits and out-of-sample fold execution."""
    steps = _build_experiment_steps(num_steps=4)
    splits = generate_walk_forward_splits(steps, window_size=2, step_stride=1)
    assert len(splits) == 3
    assert splits[0][0].step_count == 2
    assert splits[0][0].start_timestamp < splits[0][0].end_timestamp

    wf_report = run_walk_forward_experiment(steps, window_size=2, step_stride=2)
    assert wf_report.total_folds == 2
    assert len(wf_report.folds) == 2
    assert wf_report.folds[0].finagent_metrics.steps_evaluated == 2


def test_ablation_study_compares_all_agent_removals() -> None:
    """Verify ablation study evaluates full_finagent, all 5 single-module ablations, and benchmark."""
    steps = _build_experiment_steps(num_steps=3)
    report = run_ablation_study(steps)

    expected_keys = {
        "full_finagent",
        "no_fundamental",
        "no_technical",
        "no_sentiment",
        "no_macro",
        "no_risk_gate",
        "equal_weight_benchmark",
    }
    assert set(report.variants.keys()) == expected_keys
    assert report.variants["full_finagent"].return_delta_vs_full == 0.0
    assert "fundamental" not in report.variants["no_fundamental"].enabled_agents
    assert "risk_gate" not in report.variants["no_risk_gate"].enabled_agents


def test_sensitivity_analysis_evaluates_cost_and_cap_grid() -> None:
    """Verify sensitivity analysis runs across transaction cost bps and max position weight caps."""
    steps = _build_experiment_steps(num_steps=3)
    sens = run_sensitivity_analysis(
        steps,
        transaction_cost_bps_grid=[0.0, 25.0],
        max_position_weight_grid=[0.25, 0.50],
    )

    assert len(sens.points) == 4
    zero_cost_pts = [p for p in sens.points if p.transaction_cost_bps == 0.0]
    high_cost_pts = [p for p in sens.points if p.transaction_cost_bps == 25.0]
    assert all(p.total_transaction_costs == 0.0 for p in zero_cost_pts)
    assert all(p.total_transaction_costs > 0.0 for p in high_cost_pts)
    # Higher transaction costs on identical trades must reduce cumulative return
    assert high_cost_pts[0].cumulative_return < zero_cost_pts[0].cumulative_return
