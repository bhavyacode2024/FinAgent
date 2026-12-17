"""Historical Backtest Builder and Thesis Experiment Exporter (Step 16).

Constructs chronological, point-in-time `BacktestStepInput` sequences from historical
market data (and optional news / FRED macro series), runs walk-forward, ablation,
and parameter sensitivity studies, and exports CSV/Markdown/JSON artifacts ready
for academic thesis reporting.
"""

from datetime import date, datetime, time, timedelta, timezone
import json
import logging
from pathlib import Path
from typing import Any, Optional, Sequence

import pandas as pd
from pydantic import BaseModel, Field

from finagent.agents.llm import LLMProvider, create_llm_provider
from finagent.agents.macro import MacroAnalysisInput
from finagent.agents.orchestrator import OrchestrationInput, build_configured_orchestrator
from finagent.agents.portfolio_manager import PortfolioConstraints
from finagent.agents.sentiment import SentimentAnalysisInput
from finagent.agents.sentiment_model import (
    FinBERTSentimentModel,
    FinancialSentimentModel,
    NewsArticleItem,
)
from finagent.agents.technical import TechnicalAnalysisInput
from finagent.core.config import get_settings
from finagent.data.fred import FREDHttpDataProvider, MacroDataError, MacroDataProvider
from finagent.data.service import MarketDataService
from finagent.experiments.runner import (
    AblationStudyReport,
    AgentNodeName,
    SensitivityAnalysisReport,
    WalkForwardExperimentReport,
    run_ablation_study,
    run_sensitivity_analysis,
    run_walk_forward_experiment,
)
from finagent.portfolio.backtester import (
    BacktestPerformanceMetrics,
    BacktestStepInput,
    WalkForwardBacktester,
)
from finagent.portfolio.position_compare import is_indian_ticker
from finagent.risk.gate import RiskLimits

logger = logging.getLogger(__name__)


class ThesisExperimentBundle(BaseModel):
    """Complete bundle of historical strategy, walk-forward, ablation, and sensitivity results."""

    generated_at: datetime
    symbols: list[str]
    start_date: date
    end_date: date
    step_count: int
    window_size: int
    rebalance_every_n_days: int
    initial_capital: float
    llm_provider_used: str
    finagent_metrics: BacktestPerformanceMetrics
    equal_weight_metrics: BacktestPerformanceMetrics
    buy_and_hold_metrics: BacktestPerformanceMetrics
    walk_forward_report: WalkForwardExperimentReport
    ablation_report: AblationStudyReport
    sensitivity_report: SensitivityAnalysisReport


def build_historical_backtest_steps(
    symbols: Sequence[str],
    start_date: date,
    end_date: date,
    rebalance_every_n_days: int = 5,
    warmup_calendar_days: int = 90,
    market_data_service: Optional[MarketDataService] = None,
    constraints: Optional[PortfolioConstraints] = None,
    enabled_agents: Optional[set[AgentNodeName]] = None,
    sentiment_articles_by_symbol: Optional[dict[str, list[NewsArticleItem]]] = None,
    macro_provider: Optional[MacroDataProvider] = None,
) -> list[BacktestStepInput]:
    """Build point-in-time `BacktestStepInput` objects across `[start_date, end_date]`."""
    clean_symbols = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
    if not clean_symbols:
        raise ValueError("Provide at least one ticker symbol.")
    if end_date <= start_date:
        raise ValueError("end_date must be strictly after start_date.")
    if rebalance_every_n_days < 1:
        raise ValueError("rebalance_every_n_days must be >= 1.")

    service = market_data_service or MarketDataService()
    fetch_start = start_date - timedelta(days=warmup_calendar_days)
    cutoff_end = datetime.combine(end_date, time(23, 59), tzinfo=timezone.utc)
    start_ts_bound = datetime.combine(start_date, time(0, 0), tzinfo=timezone.utc)

    loaded_dfs: dict[str, pd.DataFrame] = {}
    sources_map: dict[str, str] = {}
    failed: dict[str, str] = {}

    for sym in clean_symbols:
        try:
            hist = service.get_historical_data(
                symbol=sym,
                start_date=fetch_start,
                end_date=end_date,
                as_of=cutoff_end,
            )
            loaded_dfs[sym] = hist.dataframe
            sources_map[sym] = hist.provenance.source
        except Exception as exc:
            failed[sym] = str(exc)

    if not loaded_dfs:
        reasons = "; ".join(f"{k}: {v}" for k, v in failed.items())
        raise ValueError(f"Unable to fetch historical data for any symbol ({reasons}).")

    valid_symbols = list(loaded_dfs.keys())
    ref_df = loaded_dfs[valid_symbols[0]]
    eval_timestamps = [
        ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts
        for ts in ref_df["timestamp"]
        if ts >= start_ts_bound
    ]
    if len(eval_timestamps) < 2:
        raise ValueError(
            f"Not enough historical trading bars between {start_date} and {end_date} "
            f"(found {len(eval_timestamps)})."
        )

    sampled_indices = list(range(0, len(eval_timestamps), rebalance_every_n_days))
    if sampled_indices[-1] != len(eval_timestamps) - 1:
        sampled_indices.append(len(eval_timestamps) - 1)
    rebalance_times = [eval_timestamps[i] for i in sampled_indices]

    active_constraints = constraints or PortfolioConstraints()
    base_agents: set[AgentNodeName] = enabled_agents or {"technical", "risk_gate"}
    articles_map = sentiment_articles_by_symbol or {}

    steps: list[BacktestStepInput] = []
    for step_ts in rebalance_times:
        step_cutoff = (
            step_ts if step_ts.tzinfo is not None else step_ts.replace(tzinfo=timezone.utc)
        )
        tech_inputs: dict[str, TechnicalAnalysisInput] = {}
        sent_inputs: dict[str, SentimentAnalysisInput] = {}
        exec_prices: dict[str, float] = {}
        ret_series: dict[str, pd.Series] = {}
        sectors: dict[str, str] = {}

        for sym in valid_symbols:
            df_full = loaded_dfs[sym]
            df_slice = df_full[df_full["timestamp"] <= step_cutoff].copy()
            if df_slice.empty:
                df_slice = df_full.iloc[:1].copy()

            tech_inputs[sym] = TechnicalAnalysisInput(
                symbol=sym,
                ohlcv_dataframe=df_slice,
                source_name=sources_map[sym],
                as_of=step_cutoff,
            )
            exec_prices[sym] = float(df_slice["close"].iloc[-1])
            ret_series[sym] = df_slice.set_index("timestamp")["daily_return"].dropna()
            sectors[sym] = "India Equity" if is_indian_ticker(sym) else f"ASSET_{sym}"

            sym_articles = [
                art for art in articles_map.get(sym, []) if art.published_at <= step_cutoff
            ]
            if sym_articles:
                sent_inputs[sym] = SentimentAnalysisInput(
                    symbol=sym,
                    as_of=step_cutoff,
                    articles=sym_articles,
                )

        returns_df = pd.DataFrame(ret_series).dropna(how="any")
        if len(returns_df) < 2:
            returns_df = pd.DataFrame(ret_series).dropna(how="all").fillna(0.0)
        if returns_df.empty:
            returns_df = pd.DataFrame({s: [0.0, 0.0] for s in valid_symbols})

        macro_in: Optional[MacroAnalysisInput] = None
        if macro_provider is not None:
            macro_in = MacroAnalysisInput(
                as_of=step_cutoff,
                start_date=(step_cutoff - timedelta(days=365)).date(),
                end_date=step_cutoff.date(),
                series_ids=["FEDFUNDS", "CPIAUCSL", "GDPC1", "UNRATE"],
            )

        step_agents: set[AgentNodeName] = set(base_agents)
        if sent_inputs and (enabled_agents is None or "sentiment" in enabled_agents):
            step_agents.add("sentiment")
        if macro_in is not None and (enabled_agents is None or "macro" in enabled_agents):
            step_agents.add("macro")

        orch_in = OrchestrationInput(
            as_of=step_cutoff,
            symbols=valid_symbols,
            sectors=sectors,
            technical_inputs=tech_inputs,
            sentiment_inputs=sent_inputs,
            macro_input=macro_in,
            asset_returns_df=returns_df,
            constraints=active_constraints,
            enabled_agents=step_agents,
        )
        steps.append(
            BacktestStepInput(
                orchestration_input=orch_in,
                execution_prices=exec_prices,
            )
        )

    return steps


def run_thesis_experiments(
    symbols: Sequence[str],
    start_date: date,
    end_date: date,
    rebalance_every_n_days: int = 5,
    window_size: int = 6,
    step_stride: int = 2,
    initial_capital: float = 1_000_000.0,
    transaction_cost_bps: float = 10.0,
    slippage_bps: float = 5.0,
    max_position_weight: float = 0.35,
    max_sector_weight: float = 0.60,
    min_cash_weight: float = 0.10,
    market_data_service: Optional[MarketDataService] = None,
    llm_provider: Optional[LLMProvider] = None,
    sentiment_model: Optional[FinancialSentimentModel] = None,
    macro_provider: Optional[MacroDataProvider] = None,
    sentiment_articles_by_symbol: Optional[dict[str, list[NewsArticleItem]]] = None,
    include_live_macro: bool = False,
) -> ThesisExperimentBundle:
    """Execute full historical benchmark, walk-forward, ablation, and sensitivity experiments."""
    cfg = get_settings()
    resolved_llm = llm_provider or create_llm_provider(cfg)
    resolved_sentiment = sentiment_model or FinBERTSentimentModel(
        local_files_only=bool(getattr(cfg, "FINBERT_LOCAL_ONLY", True))
    )

    resolved_macro = macro_provider
    if resolved_macro is None and include_live_macro and cfg.FRED_API_KEY:
        try:
            resolved_macro = FREDHttpDataProvider(api_key=cfg.FRED_API_KEY)
        except MacroDataError as exc:
            logger.warning("FRED provider unavailable during experiment run: %s", exc)
            resolved_macro = None

    constraints = PortfolioConstraints(
        min_cash_weight=min_cash_weight,
        max_position_weight=max_position_weight,
        max_sector_weight=max_sector_weight,
    )
    risk_limits = RiskLimits(
        max_position_weight=max_position_weight,
        max_sector_weight=max_sector_weight,
        min_cash_weight=min_cash_weight,
    )
    orchestrator = build_configured_orchestrator(
        llm_provider=resolved_llm,
        sentiment_model=resolved_sentiment,
        macro_provider=resolved_macro,
        risk_limits=risk_limits,
    )

    steps = build_historical_backtest_steps(
        symbols=symbols,
        start_date=start_date,
        end_date=end_date,
        rebalance_every_n_days=rebalance_every_n_days,
        market_data_service=market_data_service,
        constraints=constraints,
        sentiment_articles_by_symbol=sentiment_articles_by_symbol,
        macro_provider=resolved_macro,
    )

    effective_window = max(2, min(window_size, len(steps)))
    backtester = WalkForwardBacktester(
        orchestrator=orchestrator,
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )
    finagent_m = backtester.run_orchestrated_strategy(
        steps, strategy_name="FinAgent Multi-Agent"
    )
    eqw_m = backtester.run_equal_weight_benchmark(
        steps, min_cash_weight=min_cash_weight
    )
    bnh_m = backtester.run_buy_and_hold_benchmark(
        steps, min_cash_weight=min_cash_weight
    )

    wf_report = run_walk_forward_experiment(
        steps=steps,
        window_size=effective_window,
        step_stride=max(1, step_stride),
        orchestrator=orchestrator,
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )
    ablation_report = run_ablation_study(
        steps=steps,
        orchestrator=orchestrator,
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )
    sensitivity_report = run_sensitivity_analysis(
        steps=steps,
        transaction_cost_bps_grid=[0.0, 10.0, 25.0, 50.0],
        max_position_weight_grid=[0.25, 0.35, 0.50],
        orchestrator=orchestrator,
        initial_capital=initial_capital,
        slippage_bps=slippage_bps,
    )

    return ThesisExperimentBundle(
        generated_at=datetime.now(timezone.utc),
        symbols=list(steps[0].orchestration_input.symbols),
        start_date=start_date,
        end_date=end_date,
        step_count=len(steps),
        window_size=effective_window,
        rebalance_every_n_days=rebalance_every_n_days,
        initial_capital=initial_capital,
        llm_provider_used=resolved_llm.provider_name,
        finagent_metrics=finagent_m,
        equal_weight_metrics=eqw_m,
        buy_and_hold_metrics=bnh_m,
        walk_forward_report=wf_report,
        ablation_report=ablation_report,
        sensitivity_report=sensitivity_report,
    )


def _metrics_row(label: str, m: BacktestPerformanceMetrics) -> dict[str, Any]:
    return {
        "strategy": label,
        "steps_evaluated": m.steps_evaluated,
        "initial_capital": round(m.initial_capital, 2),
        "final_equity": round(m.final_equity, 2),
        "cumulative_return_pct": round(m.cumulative_return * 100.0, 4),
        "annualized_return_pct": round(m.annualized_return * 100.0, 4),
        "annualized_volatility_pct": round(m.annualized_volatility * 100.0, 4),
        "sharpe_ratio": round(m.sharpe_ratio, 4),
        "max_drawdown_pct": round(m.max_drawdown * 100.0, 4),
        "daily_var_95_pct": round(m.daily_var_95 * 100.0, 4),
        "daily_cvar_95_pct": round(m.daily_cvar_95 * 100.0, 4),
        "total_turnover": round(m.total_turnover, 4),
        "total_transaction_costs": round(m.total_transaction_costs, 2),
        "risk_gate_revision_rate_pct": round(m.risk_gate_revision_rate * 100.0, 2),
    }


def export_thesis_experiment_bundle(
    bundle: ThesisExperimentBundle,
    output_dir: Path | str,
) -> dict[str, Path]:
    """Write CSV tables, Markdown thesis summary, and full JSON archive to `output_dir`."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    # 1. Strategy comparison CSV
    strategy_df = pd.DataFrame(
        [
            _metrics_row("FinAgent", bundle.finagent_metrics),
            _metrics_row("Equal-Weight", bundle.equal_weight_metrics),
            _metrics_row("Buy-and-Hold", bundle.buy_and_hold_metrics),
        ]
    )
    strategy_csv = out_path / "strategy_comparison.csv"
    strategy_df.to_csv(strategy_csv, index=False)

    # 2. Walk-forward folds CSV
    fold_rows = []
    for f in bundle.walk_forward_report.folds:
        fold_rows.append(
            {
                "fold_index": f.window.fold_index,
                "start_timestamp": f.window.start_timestamp.isoformat(),
                "end_timestamp": f.window.end_timestamp.isoformat(),
                "step_count": f.window.step_count,
                "finagent_return_pct": round(f.finagent_metrics.cumulative_return * 100.0, 4),
                "finagent_sharpe": round(f.finagent_metrics.sharpe_ratio, 4),
                "finagent_max_drawdown_pct": round(f.finagent_metrics.max_drawdown * 100.0, 4),
                "equal_weight_return_pct": round(
                    f.equal_weight_metrics.cumulative_return * 100.0, 4
                ),
                "buy_and_hold_return_pct": round(
                    f.buy_and_hold_metrics.cumulative_return * 100.0, 4
                ),
            }
        )
    wf_csv = out_path / "walk_forward_folds.csv"
    pd.DataFrame(fold_rows).to_csv(wf_csv, index=False)

    # 3. Ablation study CSV
    abl_rows = []
    for name, var in bundle.ablation_report.variants.items():
        abl_rows.append(
            {
                "variant_name": name,
                "enabled_agents": ",".join(var.enabled_agents),
                "cumulative_return_pct": round(var.metrics.cumulative_return * 100.0, 4),
                "sharpe_ratio": round(var.metrics.sharpe_ratio, 4),
                "max_drawdown_pct": round(var.metrics.max_drawdown * 100.0, 4),
                "return_delta_vs_full_pct": round(var.return_delta_vs_full * 100.0, 4),
                "sharpe_delta_vs_full": round(var.sharpe_delta_vs_full, 4),
                "drawdown_delta_vs_full_pct": round(var.drawdown_delta_vs_full * 100.0, 4),
            }
        )
    ablation_csv = out_path / "ablation_study.csv"
    pd.DataFrame(abl_rows).to_csv(ablation_csv, index=False)

    # 4. Sensitivity grid CSV
    sens_rows = [
        {
            "transaction_cost_bps": pt.transaction_cost_bps,
            "max_position_weight": pt.max_position_weight,
            "cumulative_return_pct": round(pt.cumulative_return * 100.0, 4),
            "sharpe_ratio": round(pt.sharpe_ratio, 4),
            "max_drawdown_pct": round(pt.max_drawdown * 100.0, 4),
            "total_turnover": round(pt.total_turnover, 4),
            "total_transaction_costs": round(pt.total_transaction_costs, 2),
        }
        for pt in bundle.sensitivity_report.points
    ]
    sensitivity_csv = out_path / "sensitivity_grid.csv"
    pd.DataFrame(sens_rows).to_csv(sensitivity_csv, index=False)

    # 5. Publication-ready Markdown report
    fa = bundle.finagent_metrics
    eq = bundle.equal_weight_metrics
    bh = bundle.buy_and_hold_metrics
    wf = bundle.walk_forward_report
    md_lines = [
        "# FinAgent Historical Backtest & Thesis Experiment Summary",
        "",
        f"- **Generated (UTC):** {bundle.generated_at.isoformat()}",
        f"- **Symbols:** {', '.join(bundle.symbols)}",
        f"- **Evaluation Window:** {bundle.start_date.isoformat()} to {bundle.end_date.isoformat()}",
        f"- **Rebalance Steps:** {bundle.step_count} (every {bundle.rebalance_every_n_days} trading bars)",
        f"- **Walk-Forward Window Size:** {bundle.window_size} steps across {wf.total_folds} fold(s)",
        f"- **Initial Virtual Capital:** ${bundle.initial_capital:,.2f}",
        f"- **LLM Provider Used:** `{bundle.llm_provider_used}`",
        "",
        "## 1. Full-Window Strategy Comparison",
        "",
        "| Strategy | Final Equity | Cum. Return | Sharpe Ratio | Max Drawdown | Daily 95% VaR | Total Costs |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| **FinAgent** | ${fa.final_equity:,.2f} | {fa.cumulative_return * 100:.2f}% | {fa.sharpe_ratio:.2f} | {fa.max_drawdown * 100:.2f}% | {fa.daily_var_95 * 100:.2f}% | ${fa.total_transaction_costs:,.2f} |",
        f"| **Equal-Weight** | ${eq.final_equity:,.2f} | {eq.cumulative_return * 100:.2f}% | {eq.sharpe_ratio:.2f} | {eq.max_drawdown * 100:.2f}% | {eq.daily_var_95 * 100:.2f}% | ${eq.total_transaction_costs:,.2f} |",
        f"| **Buy-and-Hold** | ${bh.final_equity:,.2f} | {bh.cumulative_return * 100:.2f}% | {bh.sharpe_ratio:.2f} | {bh.max_drawdown * 100:.2f}% | {bh.daily_var_95 * 100:.2f}% | ${bh.total_transaction_costs:,.2f} |",
        "",
        "## 2. Walk-Forward Cross-Fold Averages",
        "",
        f"- **Mean FinAgent Fold Return:** {wf.mean_finagent_return * 100:.2f}%",
        f"- **Mean Equal-Weight Fold Return:** {wf.mean_equal_weight_return * 100:.2f}%",
        f"- **Mean FinAgent Fold Sharpe:** {wf.mean_finagent_sharpe:.2f}",
        f"- **Mean FinAgent Fold Max Drawdown:** {wf.mean_finagent_max_drawdown * 100:.2f}%",
        "",
        "## 3. Agent Ablation Study Summary",
        "",
        "| Variant | Cum. Return | Sharpe Ratio | Max Drawdown | Return Delta vs Full |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for name, var in bundle.ablation_report.variants.items():
        md_lines.append(
            f"| `{name}` | {var.metrics.cumulative_return * 100:.2f}% | "
            f"{var.metrics.sharpe_ratio:.2f} | {var.metrics.max_drawdown * 100:.2f}% | "
            f"{var.return_delta_vs_full * 100:+.2f}% |"
        )
    md_lines.append("")
    summary_md = out_path / "summary_report.md"
    summary_md.write_text("\n".join(md_lines), encoding="utf-8")

    # 6. Full JSON archive
    results_json = out_path / "experiment_results.json"
    results_json.write_text(
        json.dumps(bundle.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )

    return {
        "strategy_comparison_csv": strategy_csv,
        "walk_forward_folds_csv": wf_csv,
        "ablation_study_csv": ablation_csv,
        "sensitivity_grid_csv": sensitivity_csv,
        "summary_report_md": summary_md,
        "experiment_results_json": results_json,
    }
