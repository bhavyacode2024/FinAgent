"""Walk-Forward, Ablation, and Parameter Sensitivity Experiment Runner (Step 15).

Provides reproducible research evaluation protocols for the B.Tech FinAgent study:
1. Rolling / expanding walk-forward out-of-sample evaluation.
2. Multi-agent ablation studies (removing Fundamental, Technical, Sentiment,
   Macro, or the Risk Manager Gate).
3. Sensitivity analysis across transaction cost (bps) and position concentration caps.
"""

from datetime import datetime
from typing import Literal, Optional

import numpy as np
from pydantic import BaseModel, Field

from finagent.agents.orchestrator import FinAgentOrchestrator, OrchestrationInput
from finagent.portfolio.backtester import (
    BacktestPerformanceMetrics,
    BacktestStepInput,
    WalkForwardBacktester,
)

AgentNodeName = Literal["fundamental", "technical", "sentiment", "macro", "risk_gate"]
ALL_AGENT_NODES: set[AgentNodeName] = {
    "fundamental",
    "technical",
    "sentiment",
    "macro",
    "risk_gate",
}


class WalkForwardWindow(BaseModel):
    """Defines a single out-of-sample test fold in a walk-forward experiment."""

    fold_index: int
    start_index: int
    end_index: int
    start_timestamp: datetime
    end_timestamp: datetime
    step_count: int


class WalkForwardFoldResult(BaseModel):
    """Performance comparison on a single walk-forward fold."""

    window: WalkForwardWindow
    finagent_metrics: BacktestPerformanceMetrics
    equal_weight_metrics: BacktestPerformanceMetrics
    buy_and_hold_metrics: BacktestPerformanceMetrics


class WalkForwardExperimentReport(BaseModel):
    """Aggregate report across all out-of-sample walk-forward folds."""

    total_folds: int
    folds: list[WalkForwardFoldResult]
    mean_finagent_return: float
    mean_equal_weight_return: float
    mean_finagent_sharpe: float
    mean_finagent_max_drawdown: float


class AblationVariantResult(BaseModel):
    """Performance of a single ablated or baseline configuration."""

    variant_name: str
    enabled_agents: list[str]
    metrics: BacktestPerformanceMetrics
    return_delta_vs_full: float
    sharpe_delta_vs_full: float
    drawdown_delta_vs_full: float


class AblationStudyReport(BaseModel):
    """Complete ablation study comparing Full FinAgent against ablated variants and baselines."""

    baseline_full_metrics: BacktestPerformanceMetrics
    variants: dict[str, AblationVariantResult]


class SensitivityPoint(BaseModel):
    """Single evaluated point in a transaction-cost / position-limit sensitivity grid."""

    transaction_cost_bps: float
    max_position_weight: float
    cumulative_return: float
    sharpe_ratio: float
    max_drawdown: float
    total_turnover: float
    total_transaction_costs: float


class SensitivityAnalysisReport(BaseModel):
    """Grid evaluation of strategy robustness across cost and constraint parameters."""

    points: list[SensitivityPoint]


def generate_walk_forward_splits(
    steps: list[BacktestStepInput],
    window_size: int,
    step_stride: int = 1,
) -> list[tuple[WalkForwardWindow, list[BacktestStepInput]]]:
    """Partition chronological `BacktestStepInput`s into rolling out-of-sample windows."""
    if not steps:
        raise ValueError("Cannot generate walk-forward splits from empty steps.")
    if window_size < 1 or window_size > len(steps):
        raise ValueError(
            f"window_size ({window_size}) must be between 1 and len(steps) ({len(steps)})."
        )
    if step_stride < 1:
        raise ValueError("step_stride must be >= 1.")

    splits: list[tuple[WalkForwardWindow, list[BacktestStepInput]]] = []
    fold_idx = 0
    for start in range(0, len(steps) - window_size + 1, step_stride):
        end = start + window_size
        chunk = steps[start:end]
        window = WalkForwardWindow(
            fold_index=fold_idx,
            start_index=start,
            end_index=end - 1,
            start_timestamp=chunk[0].orchestration_input.as_of,
            end_timestamp=chunk[-1].orchestration_input.as_of,
            step_count=len(chunk),
        )
        splits.append((window, chunk))
        fold_idx += 1
    return splits


def run_walk_forward_experiment(
    steps: list[BacktestStepInput],
    window_size: int,
    step_stride: int = 1,
    orchestrator: Optional[FinAgentOrchestrator] = None,
    initial_capital: float = 1_000_000.0,
    transaction_cost_bps: float = 10.0,
    slippage_bps: float = 5.0,
) -> WalkForwardExperimentReport:
    """Execute rolling out-of-sample walk-forward evaluation across folds."""
    splits = generate_walk_forward_splits(
        steps=steps, window_size=window_size, step_stride=step_stride
    )
    backtester = WalkForwardBacktester(
        orchestrator=orchestrator,
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )

    fold_results: list[WalkForwardFoldResult] = []
    for window, chunk in splits:
        fa_m = backtester.run_orchestrated_strategy(
            chunk, strategy_name=f"finagent_fold_{window.fold_index}"
        )
        eq_m = backtester.run_equal_weight_benchmark(chunk)
        bh_m = backtester.run_buy_and_hold_benchmark(chunk)
        fold_results.append(
            WalkForwardFoldResult(
                window=window,
                finagent_metrics=fa_m,
                equal_weight_metrics=eq_m,
                buy_and_hold_metrics=bh_m,
            )
        )

    mean_fa_ret = float(np.mean([f.finagent_metrics.cumulative_return for f in fold_results]))
    mean_eq_ret = float(
        np.mean([f.equal_weight_metrics.cumulative_return for f in fold_results])
    )
    mean_fa_sr = float(np.mean([f.finagent_metrics.sharpe_ratio for f in fold_results]))
    mean_fa_dd = float(np.mean([f.finagent_metrics.max_drawdown for f in fold_results]))

    return WalkForwardExperimentReport(
        total_folds=len(fold_results),
        folds=fold_results,
        mean_finagent_return=mean_fa_ret,
        mean_equal_weight_return=mean_eq_ret,
        mean_finagent_sharpe=mean_fa_sr,
        mean_finagent_max_drawdown=mean_fa_dd,
    )


def run_ablation_study(
    steps: list[BacktestStepInput],
    orchestrator: Optional[FinAgentOrchestrator] = None,
    initial_capital: float = 1_000_000.0,
    transaction_cost_bps: float = 10.0,
    slippage_bps: float = 5.0,
) -> AblationStudyReport:
    """Compare Full FinAgent against single-module ablations and non-AI benchmarks."""
    backtester = WalkForwardBacktester(
        orchestrator=orchestrator,
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )

    full_metrics = backtester.run_orchestrated_strategy(
        steps, strategy_name="full_finagent"
    )

    ablation_configs: dict[str, set[AgentNodeName]] = {
        "full_finagent": set(ALL_AGENT_NODES),
        "no_fundamental": ALL_AGENT_NODES - {"fundamental"},
        "no_technical": ALL_AGENT_NODES - {"technical"},
        "no_sentiment": ALL_AGENT_NODES - {"sentiment"},
        "no_macro": ALL_AGENT_NODES - {"macro"},
        "no_risk_gate": ALL_AGENT_NODES - {"risk_gate"},
    }

    variants: dict[str, AblationVariantResult] = {}
    for name, enabled in ablation_configs.items():
        if name == "full_finagent":
            m = full_metrics
        else:
            enabled_copy = set(enabled)
            m = backtester.run_orchestrated_strategy(
                steps,
                strategy_name=name,
                input_modifier=lambda inp, en=enabled_copy: inp.model_copy(
                    update={"enabled_agents": en}
                ),
            )
        variants[name] = AblationVariantResult(
            variant_name=name,
            enabled_agents=sorted(enabled),
            metrics=m,
            return_delta_vs_full=round(
                m.cumulative_return - full_metrics.cumulative_return, 8
            ),
            sharpe_delta_vs_full=round(
                m.sharpe_ratio - full_metrics.sharpe_ratio, 8
            ),
            drawdown_delta_vs_full=round(
                m.max_drawdown - full_metrics.max_drawdown, 8
            ),
        )

    eq_m = backtester.run_equal_weight_benchmark(steps)
    variants["equal_weight_benchmark"] = AblationVariantResult(
        variant_name="equal_weight_benchmark",
        enabled_agents=[],
        metrics=eq_m,
        return_delta_vs_full=round(
            eq_m.cumulative_return - full_metrics.cumulative_return, 8
        ),
        sharpe_delta_vs_full=round(
            eq_m.sharpe_ratio - full_metrics.sharpe_ratio, 8
        ),
        drawdown_delta_vs_full=round(
            eq_m.max_drawdown - full_metrics.max_drawdown, 8
        ),
    )

    return AblationStudyReport(
        baseline_full_metrics=full_metrics,
        variants=variants,
    )


def run_sensitivity_analysis(
    steps: list[BacktestStepInput],
    transaction_cost_bps_grid: Optional[list[float]] = None,
    max_position_weight_grid: Optional[list[float]] = None,
    orchestrator: Optional[FinAgentOrchestrator] = None,
    initial_capital: float = 1_000_000.0,
    slippage_bps: float = 5.0,
) -> SensitivityAnalysisReport:
    """Evaluate FinAgent sensitivity to transaction costs (bps) and position weight caps."""
    cost_grid = (
        transaction_cost_bps_grid
        if transaction_cost_bps_grid is not None
        else [0.0, 10.0, 25.0, 50.0]
    )
    weight_grid = (
        max_position_weight_grid
        if max_position_weight_grid is not None
        else [0.25, 0.40, 0.60]
    )

    points: list[SensitivityPoint] = []
    for cost_bps in cost_grid:
        backtester = WalkForwardBacktester(
            orchestrator=orchestrator,
            initial_capital=initial_capital,
            transaction_cost_bps=cost_bps,
            slippage_bps=slippage_bps,
        )
        for max_w in weight_grid:
            def _modify_constraints(
                inp: OrchestrationInput, cap: float = max_w
            ) -> OrchestrationInput:
                new_c = inp.constraints.model_copy(
                    update={"max_position_weight": cap}
                )
                return inp.model_copy(update={"constraints": new_c})

            metrics = backtester.run_orchestrated_strategy(
                steps,
                strategy_name=f"sens_cost_{cost_bps}_cap_{max_w}",
                input_modifier=_modify_constraints,
            )
            points.append(
                SensitivityPoint(
                    transaction_cost_bps=float(cost_bps),
                    max_position_weight=float(max_w),
                    cumulative_return=metrics.cumulative_return,
                    sharpe_ratio=metrics.sharpe_ratio,
                    max_drawdown=metrics.max_drawdown,
                    total_turnover=metrics.total_turnover,
                    total_transaction_costs=metrics.total_transaction_costs,
                )
            )

    return SensitivityAnalysisReport(points=points)
