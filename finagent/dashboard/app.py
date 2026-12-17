"""Interactive Streamlit Dashboard for FinAgent (Step 12).

Provides a multi-tab interactive UI displaying:
1. Portfolio Overview, Target Weights & Independent Risk Gate Metrics
2. Multi-Agent Signal Debate & Disagreement Matrix
3. Specialist Agent Deep-Dive Reports (Fundamental, Technical, Sentiment, Macro)
4. Simulated Paper-Trading Order Blotter & LangGraph Workflow Trace
5. Walk-Forward Backtest, Ablation Study & Parameter Sensitivity Lab

Run with:
    .venv/bin/streamlit run finagent/dashboard/app.py
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

import numpy as np
import pandas as pd

from finagent.agents.fundamental import FundamentalAnalysisInput
from finagent.agents.fundamental_metrics import FinancialStatementPeriod
from finagent.agents.macro import MacroAnalysisInput
from finagent.agents.orchestrator import (
    FinAgentOrchestrator,
    OrchestrationInput,
    OrchestrationResult,
)
from finagent.agents.portfolio_manager import PortfolioConstraints
from finagent.agents.retrieval import FilingSnippet
from finagent.agents.sentiment import SentimentAnalysisInput
from finagent.agents.sentiment_model import (
    DeterministicTestFinBERTModel,
    NewsArticleItem,
)
from concurrent.futures import ThreadPoolExecutor
import importlib
import re
import time

from finagent.agents.technical import TechnicalAnalysisInput
from finagent.core.config import get_settings
import finagent.dashboard.live_feed as _live_feed_mod
import finagent.dashboard.theme as _theme_mod

if not hasattr(_live_feed_mod, "_InRunCachedMacroProvider"):
    _live_feed_mod = importlib.reload(_live_feed_mod)

LiveFXQuote = _live_feed_mod.LiveFXQuote
LiveTickerQuote = _live_feed_mod.LiveTickerQuote
SingleTickerSnapshot = _live_feed_mod.SingleTickerSnapshot
analyze_single_ticker_snapshot = _live_feed_mod.analyze_single_ticker_snapshot
execute_live_ticker_simulation = _live_feed_mod.execute_live_ticker_simulation
fetch_live_fx_rate = _live_feed_mod.fetch_live_fx_rate
fetch_live_ticker_quotes = _live_feed_mod.fetch_live_ticker_quotes
fetch_live_yahoo_news = _live_feed_mod.fetch_live_yahoo_news

if getattr(_theme_mod, "THEME_VERSION", None) != "glass_v2_gui_v5":
    _theme_mod = importlib.reload(_theme_mod)

THEME_CSS = _theme_mod.THEME_CSS
bento_balance_card_html = _theme_mod.bento_balance_card_html
executive_brief_html = _theme_mod.executive_brief_html
hero_html = _theme_mod.hero_html
kpi_card_html = _theme_mod.kpi_card_html
risk_limit_meter_html = _theme_mod.risk_limit_meter_html
style_figure = _theme_mod.style_figure
ticker_tape_html = _theme_mod.ticker_tape_html
tone_for_number = _theme_mod.tone_for_number
tone_for_verdict = _theme_mod.tone_for_verdict
from finagent.dashboard.view_models import (
    DashboardViewModel,
    build_dashboard_view_model,
)
from finagent.data.fred import InMemoryMacroDataProvider, MacroObservation
from finagent.experiments.runner import (
    AblationStudyReport,
    SensitivityAnalysisReport,
    run_ablation_study,
    run_sensitivity_analysis,
)
from finagent.portfolio.backtester import (
    BacktestPerformanceMetrics,
    BacktestStepInput,
    WalkForwardBacktester,
)
from finagent.portfolio.engine import (
    PaperTradingEngine,
    PortfolioSnapshot,
    SimulatedOrder,
)
from finagent.risk.gate import RiskLimits, RiskManagerGate

AgentNodeName = Literal["fundamental", "technical", "sentiment", "macro", "risk_gate"]

DEFAULT_BLOOMBERG_LIVE_URL = "https://www.youtube.com/live/QB5BNdBFujE?si=tjemCkFHFcfACJFz"

_YOUTUBE_ID_PATTERN = re.compile(
    r"(?:youtube\.com/(?:watch\?v=|live/|embed/|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
_BARE_YOUTUBE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")


def normalize_youtube_url(raw_url: str | None) -> str:
    """Normalize any YouTube URL (including /live/<id>, /embed/<id>, youtu.be/<id>) into watch?v=<id>.

    Streamlit's st.video YouTube parser only recognizes standard watch?v= and youtu.be/ URLs.
    Converting /live/<id> to https://www.youtube.com/watch?v=<id> ensures reliable embedding.
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return "https://www.youtube.com/watch?v=QB5BNdBFujE"
    match = _YOUTUBE_ID_PATTERN.search(cleaned)
    if match:
        return f"https://www.youtube.com/watch?v={match.group(1)}"
    if _BARE_YOUTUBE_ID_PATTERN.match(cleaned):
        return f"https://www.youtube.com/watch?v={cleaned}"
    return cleaned


def render_dashboard_markdown(vm: DashboardViewModel) -> str:
    """Render a clean Markdown representation of the DashboardViewModel (used by UI and CLI)."""
    rp = vm.risk_panel
    lines = [
        "# FinAgent Live Research & Paper-Trading Dashboard",
        f"**Decision ID:** `{vm.decision_id}` | **As-Of (UTC):** `{vm.as_of_timestamp.isoformat()}` | "
        f"**Macro Regime:** `{vm.macro_regime}` (`{vm.macro_risk_signal}`)",
        "",
        "## 1. Agent Debate & Constrained Target Allocations",
        "| Symbol | Sector | Fundamental | Technical | Sentiment | Conviction | Disagreement | Target Weight |",
        "| :--- | :--- | :--- | :--- | :--- | ---: | :--- | ---: |",
    ]
    for row in vm.debate_rows:
        lines.append(
            f"| **{row.symbol}** | {row.sector} | `{row.fundamental_signal}` | "
            f"`{row.technical_signal}` | `{row.sentiment_signal}` | "
            f"{row.composite_conviction:+.2f} | {row.disagreement_score:.2f} ({row.disagreement_label}) | "
            f"**{row.target_weight:.2%}** |"
        )

    lines.extend(
        [
            "",
            "## 2. Independent Risk Gate & Virtual Portfolio",
            f"- **Risk Gate Status:** `{rp.risk_gate_status}` (Revisions: `{rp.revision_iterations}`)",
            f"- **Virtual Capital:** `${rp.virtual_initial_capital:,.2f}` | "
            f"**Portfolio Value:** `${rp.portfolio_equity:,.2f}` ({rp.cumulative_return:+.2%})",
            f"- **Cash Balance:** `${rp.cash_balance:,.2f}` (`{rp.cash_weight:.2%}`)",
            f"- **VaR (95%):** `${rp.daily_var_95_dollar:,.2f}` (`{rp.daily_var_95_pct:.2%}`) | "
            f"**CVaR (95%):** `${rp.daily_cvar_95_dollar:,.2f}` (`{rp.daily_cvar_95_pct:.2%}`)",
            f"- **Max Drawdown:** `-{rp.max_drawdown_pct:.2%}` | "
            f"**Annualized Volatility:** `{rp.annualized_volatility_pct:.2%}`",
        ]
    )
    return "\n".join(lines)


def _pct(value: float | None) -> str:
    return f"{value:.2%}" if value is not None else "n/a"


def _num(value: float | None, fmt: str) -> str:
    return format(value, fmt) if value is not None else "n/a"


def fundamental_metric_rows(report: Any) -> list[dict[str, str]]:
    """Rows of verified (deterministic) fundamental metrics; missing values show 'n/a'."""
    m = report.verified_metrics
    return [
        {"Ratio / Metric": "Revenue Growth (YoY)", "Verified Value": _pct(m.revenue_growth_rate)},
        {"Ratio / Metric": "Operating Margin", "Verified Value": _pct(m.operating_margin)},
        {"Ratio / Metric": "Net Profit Margin", "Verified Value": _pct(m.net_profit_margin)},
        {"Ratio / Metric": "Return on Equity", "Verified Value": _pct(m.return_on_equity)},
        {"Ratio / Metric": "Debt-to-Equity", "Verified Value": _num(m.debt_to_equity, ".2f")},
        {"Ratio / Metric": "Current Ratio", "Verified Value": _num(m.current_ratio, ".2f")},
        {"Ratio / Metric": "Free Cash Flow", "Verified Value": _num(m.free_cash_flow, ",.0f")},
    ]


def technical_indicator_rows(report: Any) -> list[dict[str, str]]:
    """Rows of verified (deterministic) technical indicators; missing values show 'n/a'."""
    f = report.verified_features
    return [
        {"Indicator": "Latest Close", "Verified Value": _num(f.latest_close, ",.2f")},
        {"Indicator": "SMA short / long", "Verified Value": f"{_num(f.sma_short, ',.2f')} / {_num(f.sma_long, ',.2f')}"},
        {"Indicator": "EMA", "Verified Value": _num(f.ema, ',.2f')},
        {"Indicator": "RSI", "Verified Value": _num(f.rsi, ".2f")},
        {"Indicator": "MACD line / signal", "Verified Value": f"{_num(f.macd_line, '.4f')} / {_num(f.macd_signal, '.4f')}"},
        {"Indicator": "Momentum (ROC)", "Verified Value": _num(f.momentum_roc, "+.2%")},
        {"Indicator": "Rolling Volatility (ann.)", "Verified Value": _pct(f.rolling_volatility_annualized)},
    ]


def sentiment_article_lines(report: Any) -> list[str]:
    """Markdown bullet per scored article; unscored articles are labelled, never invented."""
    lines = []
    for art in report.scored_articles:
        sc = art.sentiment_scores
        score_txt = (
            f"pos={sc.positive:.2f}, neg={sc.negative:.2f}, neu={sc.neutral:.2f}"
            if sc
            else "unscored"
        )
        tag = " [TEST FIXTURE]" if art.is_test_fixture else ""
        lines.append(f"- **[{art.article_id}]**{tag} *{art.headline}* (`{score_txt}`)")
    return lines


def _generate_synthetic_ohlcv(
    base_price: float,
    daily_drift: float,
    wave_amp: float,
    end_ts: datetime,
    days: int = 45,
) -> pd.DataFrame:
    """Create a deterministic, validated OHLCV DataFrame for offline dashboard demos."""
    rows = []
    for i in range(days):
        ts = end_ts - timedelta(days=days - 1 - i)
        close = round(base_price * (1.0 + daily_drift * i + wave_amp * np.sin(i / 3.0)), 4)
        open_px = round(close * 0.996, 4)
        high_px = round(max(open_px, close) * 1.012, 4)
        low_px = round(min(open_px, close) * 0.988, 4)
        rows.append(
            {
                "timestamp": ts,
                "open": open_px,
                "high": high_px,
                "low": low_px,
                "close": close,
                "volume": float(150_000 + i * 2_500),
            }
        )
    return pd.DataFrame(rows)


def _build_demo_macro_observations() -> dict[str, list[MacroObservation]]:
    """Return synthetic point-in-time FRED macroeconomic observations for offline demo."""
    return {
        "FEDFUNDS": [
            MacroObservation(
                series_id="FEDFUNDS",
                observation_date=date(2024, 10, 1),
                available_at=datetime(2024, 11, 1, tzinfo=timezone.utc),
                value=4.83,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="FEDFUNDS",
                observation_date=date(2024, 11, 1),
                available_at=datetime(2024, 12, 2, tzinfo=timezone.utc),
                value=4.58,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="FEDFUNDS",
                observation_date=date(2024, 12, 1),
                available_at=datetime(2025, 1, 3, tzinfo=timezone.utc),
                value=4.48,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="FEDFUNDS",
                observation_date=date(2025, 1, 1),
                available_at=datetime(2025, 2, 3, tzinfo=timezone.utc),
                value=4.33,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
        ],
        "CPIAUCSL": [
            MacroObservation(
                series_id="CPIAUCSL",
                observation_date=date(2024, 10, 1),
                available_at=datetime(2024, 11, 13, tzinfo=timezone.utc),
                value=315.5,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="CPIAUCSL",
                observation_date=date(2024, 11, 1),
                available_at=datetime(2024, 12, 11, tzinfo=timezone.utc),
                value=315.5,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="CPIAUCSL",
                observation_date=date(2024, 12, 1),
                available_at=datetime(2025, 1, 15, tzinfo=timezone.utc),
                value=315.6,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="CPIAUCSL",
                observation_date=date(2025, 1, 1),
                available_at=datetime(2025, 2, 12, tzinfo=timezone.utc),
                value=315.6,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
        ],
        "GDPC1": [
            MacroObservation(
                series_id="GDPC1",
                observation_date=date(2024, 4, 1),
                available_at=datetime(2024, 7, 25, tzinfo=timezone.utc),
                value=23_200.0,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="GDPC1",
                observation_date=date(2024, 7, 1),
                available_at=datetime(2024, 10, 30, tzinfo=timezone.utc),
                value=23_400.0,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="GDPC1",
                observation_date=date(2024, 10, 1),
                available_at=datetime(2025, 1, 30, tzinfo=timezone.utc),
                value=23_600.0,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
        ],
        "UNRATE": [
            MacroObservation(
                series_id="UNRATE",
                observation_date=date(2024, 10, 1),
                available_at=datetime(2024, 11, 1, tzinfo=timezone.utc),
                value=4.1,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="UNRATE",
                observation_date=date(2024, 11, 1),
                available_at=datetime(2024, 12, 6, tzinfo=timezone.utc),
                value=4.1,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="UNRATE",
                observation_date=date(2024, 12, 1),
                available_at=datetime(2025, 1, 10, tzinfo=timezone.utc),
                value=4.1,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="UNRATE",
                observation_date=date(2025, 1, 1),
                available_at=datetime(2025, 2, 7, tzinfo=timezone.utc),
                value=4.0,
                source="SYNTH_FRED_FIXTURE",
                is_test_fixture=True,
            ),
        ],
    }


def build_demo_orchestration_input(
    as_of: datetime,
    constraints: PortfolioConstraints,
    enabled_agents: set[AgentNodeName],
) -> tuple[OrchestrationInput, dict[str, float]]:
    """Construct a complete 3-asset multi-agent input bundle for interactive exploration."""
    symbols = ["TECH_ALPHA", "FIN_BETA", "HEALTH_GAMMA"]
    sectors = {
        "TECH_ALPHA": "TECHNOLOGY",
        "FIN_BETA": "FINANCIALS",
        "HEALTH_GAMMA": "HEALTHCARE",
    }

    df_tech = _generate_synthetic_ohlcv(140.0, 0.006, 0.015, as_of, days=45)
    df_fin = _generate_synthetic_ohlcv(95.0, 0.002, 0.012, as_of, days=45)
    df_health = _generate_synthetic_ohlcv(110.0, -0.002, 0.010, as_of, days=45)

    prices = {
        "TECH_ALPHA": float(df_tech["close"].iloc[-1]),
        "FIN_BETA": float(df_fin["close"].iloc[-1]),
        "HEALTH_GAMMA": float(df_health["close"].iloc[-1]),
    }

    returns_df = pd.DataFrame(
        {
            "TECH_ALPHA": df_tech["close"].pct_change().dropna().to_numpy(),
            "FIN_BETA": df_fin["close"].pct_change().dropna().to_numpy(),
            "HEALTH_GAMMA": df_health["close"].pct_change().dropna().to_numpy(),
        }
    )

    fundamental_inputs = {
        "TECH_ALPHA": FundamentalAnalysisInput(
            symbol="TECH_ALPHA",
            as_of=as_of,
            current_period=FinancialStatementPeriod(
                fiscal_period="FY2024",
                period_end_date=date(2024, 12, 31),
                filing_date=datetime(2025, 1, 25, tzinfo=timezone.utc),
                source_reference="SEC-10K-TECH-2024",
                revenue=5_400_000_000.0,
                operating_income=1_350_000_000.0,
                net_income=1_080_000_000.0,
                operating_cash_flow=1_500_000_000.0,
                capital_expenditures=220_000_000.0,
                total_assets=6_800_000_000.0,
                total_equity=4_500_000_000.0,
                total_debt=600_000_000.0,
                cash_and_equivalents=1_900_000_000.0,
                current_assets=3_200_000_000.0,
                current_liabilities=1_100_000_000.0,
            ),
            previous_period=FinancialStatementPeriod(
                fiscal_period="FY2023",
                period_end_date=date(2023, 12, 31),
                filing_date=datetime(2024, 1, 28, tzinfo=timezone.utc),
                source_reference="SEC-10K-TECH-2023",
                revenue=4_350_000_000.0,
                operating_income=980_000_000.0,
                net_income=780_000_000.0,
                operating_cash_flow=1_120_000_000.0,
                capital_expenditures=200_000_000.0,
                total_assets=5_900_000_000.0,
                total_equity=3_800_000_000.0,
                total_debt=750_000_000.0,
                cash_and_equivalents=1_400_000_000.0,
                current_assets=2_600_000_000.0,
                current_liabilities=1_050_000_000.0,
            ),
            retrieved_snippets=[
                FilingSnippet(
                    source_id="TECH-10K-MDNA-1",
                    symbol="TECH_ALPHA",
                    filing_type="10-K",
                    fiscal_period="FY2024",
                    filing_date=datetime(2025, 1, 25, tzinfo=timezone.utc),
                    section="Item 7. MD&A",
                    excerpt=(
                        "Enterprise cloud subscriptions grew 24.1% year-over-year, "
                        "driving operating margin expansion to 25.0% while reducing gross debt."
                    ),
                    relevance_score=0.95,
                )
            ],
        ),
        "FIN_BETA": FundamentalAnalysisInput(
            symbol="FIN_BETA",
            as_of=as_of,
            current_period=FinancialStatementPeriod(
                fiscal_period="FY2024",
                period_end_date=date(2024, 12, 31),
                filing_date=datetime(2025, 1, 29, tzinfo=timezone.utc),
                source_reference="SEC-10K-FIN-2024",
                revenue=3_100_000_000.0,
                operating_income=580_000_000.0,
                net_income=430_000_000.0,
                operating_cash_flow=610_000_000.0,
                capital_expenditures=95_000_000.0,
                total_assets=8_200_000_000.0,
                total_equity=3_200_000_000.0,
                total_debt=1_400_000_000.0,
                cash_and_equivalents=950_000_000.0,
                current_assets=2_400_000_000.0,
                current_liabilities=1_500_000_000.0,
            ),
            previous_period=FinancialStatementPeriod(
                fiscal_period="FY2023",
                period_end_date=date(2023, 12, 31),
                filing_date=datetime(2024, 1, 30, tzinfo=timezone.utc),
                source_reference="SEC-10K-FIN-2023",
                revenue=2_900_000_000.0,
                operating_income=520_000_000.0,
                net_income=390_000_000.0,
                operating_cash_flow=550_000_000.0,
                capital_expenditures=90_000_000.0,
                total_assets=7_900_000_000.0,
                total_equity=3_000_000_000.0,
                total_debt=1_450_000_000.0,
                cash_and_equivalents=880_000_000.0,
                current_assets=2_200_000_000.0,
                current_liabilities=1_480_000_000.0,
            ),
        ),
        "HEALTH_GAMMA": FundamentalAnalysisInput(
            symbol="HEALTH_GAMMA",
            as_of=as_of,
            current_period=FinancialStatementPeriod(
                fiscal_period="FY2024",
                period_end_date=date(2024, 12, 31),
                filing_date=datetime(2025, 1, 30, tzinfo=timezone.utc),
                source_reference="SEC-10K-HLTH-2024",
                revenue=2_100_000_000.0,
                operating_income=110_000_000.0,
                net_income=55_000_000.0,
                operating_cash_flow=140_000_000.0,
                capital_expenditures=190_000_000.0,
                total_assets=4_100_000_000.0,
                total_equity=1_200_000_000.0,
                total_debt=2_100_000_000.0,
                cash_and_equivalents=220_000_000.0,
                current_assets=900_000_000.0,
                current_liabilities=1_150_000_000.0,
            ),
            previous_period=FinancialStatementPeriod(
                fiscal_period="FY2023",
                period_end_date=date(2023, 12, 31),
                filing_date=datetime(2024, 1, 31, tzinfo=timezone.utc),
                source_reference="SEC-10K-HLTH-2023",
                revenue=2_350_000_000.0,
                operating_income=260_000_000.0,
                net_income=180_000_000.0,
                operating_cash_flow=290_000_000.0,
                capital_expenditures=160_000_000.0,
                total_assets=4_000_000_000.0,
                total_equity=1_450_000_000.0,
                total_debt=1_600_000_000.0,
                cash_and_equivalents=350_000_000.0,
                current_assets=1_100_000_000.0,
                current_liabilities=950_000_000.0,
            ),
        ),
    }

    technical_inputs = {
        "TECH_ALPHA": TechnicalAnalysisInput(
            symbol="TECH_ALPHA",
            as_of=as_of,
            ohlcv_dataframe=df_tech,
            source_name="offline_synthetic_demo",
        ),
        "FIN_BETA": TechnicalAnalysisInput(
            symbol="FIN_BETA",
            as_of=as_of,
            ohlcv_dataframe=df_fin,
            source_name="offline_synthetic_demo",
        ),
        "HEALTH_GAMMA": TechnicalAnalysisInput(
            symbol="HEALTH_GAMMA",
            as_of=as_of,
            ohlcv_dataframe=df_health,
            source_name="offline_synthetic_demo",
        ),
    }

    sentiment_inputs = {
        "TECH_ALPHA": SentimentAnalysisInput(
            symbol="TECH_ALPHA",
            as_of=as_of,
            articles=[
                NewsArticleItem(
                    article_id="NEWS-TECH-01",
                    symbol="TECH_ALPHA",
                    published_at=as_of - timedelta(hours=14),
                    source="SYNTH_REUTERS_FIXTURE",
                    headline="Tech Alpha reports strong record growth and beats profit guidance",
                    article_text="Strong enterprise cloud adoption boosted quarterly revenue and margins.",
                    is_test_fixture=True,
                ),
                NewsArticleItem(
                    article_id="NEWS-TECH-02",
                    symbol="TECH_ALPHA",
                    published_at=as_of - timedelta(hours=6),
                    source="SYNTH_BLOOMBERG_FIXTURE",
                    headline="Analysts upgrade Tech Alpha on robust free cash flow expansion",
                    article_text="Positive operating leverage continues to support balance sheet strength.",
                    is_test_fixture=True,
                ),
            ],
        ),
        "FIN_BETA": SentimentAnalysisInput(
            symbol="FIN_BETA",
            as_of=as_of,
            articles=[
                NewsArticleItem(
                    article_id="NEWS-FIN-01",
                    symbol="FIN_BETA",
                    published_at=as_of - timedelta(hours=10),
                    source="SYNTH_WSJ_FIXTURE",
                    headline="Fin Beta maintains steady net interest income amid stable loan demand",
                    article_text="Quarterly earnings remained inline with consensus expectations.",
                    is_test_fixture=True,
                )
            ],
        ),
        "HEALTH_GAMMA": SentimentAnalysisInput(
            symbol="HEALTH_GAMMA",
            as_of=as_of,
            articles=[
                NewsArticleItem(
                    article_id="NEWS-HLTH-01",
                    symbol="HEALTH_GAMMA",
                    published_at=as_of - timedelta(hours=8),
                    source="SYNTH_STAT_FIXTURE",
                    headline="Health Gamma faces margin pressure and rising debt refinancing costs",
                    article_text="Operating cash flow declined following patent expiration headwinds.",
                    is_test_fixture=True,
                )
            ],
        ),
    }

    orch_input = OrchestrationInput(
        as_of=as_of,
        symbols=symbols,
        sectors=sectors,
        fundamental_inputs=fundamental_inputs,
        technical_inputs=technical_inputs,
        sentiment_inputs=sentiment_inputs,
        macro_input=MacroAnalysisInput(
            as_of=as_of,
            start_date=date(2024, 1, 1),
            end_date=as_of.date(),
            series_ids=["FEDFUNDS", "CPIAUCSL", "GDPC1", "UNRATE"],
        ),
        asset_returns_df=returns_df,
        constraints=constraints,
        enabled_agents=enabled_agents,
    )
    return orch_input, prices


def execute_dashboard_simulation(
    initial_capital: float = 1_000_000.0,
    max_position_weight: float = 0.35,
    max_sector_weight: float = 0.60,
    min_cash_weight: float = 0.10,
    max_daily_var: float = 0.025,
    max_daily_cvar: float = 0.035,
    max_drawdown_limit: float = 0.15,
    transaction_cost_bps: float = 10.0,
    slippage_bps: float = 5.0,
    enabled_agents: set[AgentNodeName] | None = None,
) -> dict[str, Any]:
    """Run the end-to-end multi-agent simulation, backtest, and ablation for the dashboard."""
    from finagent.agents.macro import MacroAgent
    from finagent.agents.sentiment import SentimentAgent

    active_agents: set[AgentNodeName] = enabled_agents or {
        "fundamental",
        "technical",
        "sentiment",
        "macro",
        "risk_gate",
    }

    constraints = PortfolioConstraints(
        min_cash_weight=min_cash_weight,
        max_position_weight=max_position_weight,
        max_sector_weight=max_sector_weight,
    )
    risk_limits = RiskLimits(
        max_position_weight=max_position_weight,
        max_sector_weight=max_sector_weight,
        min_cash_weight=min_cash_weight,
        max_daily_var=max_daily_var,
        max_daily_cvar=max_daily_cvar,
        max_drawdown_limit=max_drawdown_limit,
    )

    orchestrator = FinAgentOrchestrator(
        sentiment_agent=SentimentAgent(
            sentiment_model=DeterministicTestFinBERTModel()
        ),
        macro_agent=MacroAgent(
            data_provider=InMemoryMacroDataProvider(
                observations_by_series=_build_demo_macro_observations()
            )
        ),
        risk_gate=RiskManagerGate(limits=risk_limits),
    )

    as_of = datetime(2025, 3, 15, 23, 59, tzinfo=timezone.utc)
    orch_input, prices = build_demo_orchestration_input(
        as_of=as_of,
        constraints=constraints,
        enabled_agents=active_agents,
    )

    result: OrchestrationResult = orchestrator.run_cycle(orch_input)
    engine = PaperTradingEngine(
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )
    orders, snapshot = engine.rebalance_to_weights(
        target_weights=result.final_proposal.target_weights,
        prices=prices,
        timestamp=as_of,
        decision_id=result.decision_id,
    )

    view_model = build_dashboard_view_model(
        result=result,
        snapshot=snapshot,
        recent_orders=orders,
        default_capital=initial_capital,
    )

    # Build 4-step walk-forward sequence for the Backtest & Ablation tab
    steps: list[BacktestStepInput] = []
    for step_idx in range(4):
        step_ts = datetime(2025, 2, 15, 23, 59, tzinfo=timezone.utc) + timedelta(
            days=7 * step_idx
        )
        step_in, step_px = build_demo_orchestration_input(
            as_of=step_ts,
            constraints=constraints,
            enabled_agents=active_agents,
        )
        # Apply progressive price trend across steps
        scaled_px = {
            "TECH_ALPHA": round(step_px["TECH_ALPHA"] * (1.0 + 0.025 * step_idx), 4),
            "FIN_BETA": round(step_px["FIN_BETA"] * (1.0 + 0.010 * step_idx), 4),
            "HEALTH_GAMMA": round(step_px["HEALTH_GAMMA"] * (1.0 - 0.008 * step_idx), 4),
        }
        steps.append(
            BacktestStepInput(
                orchestration_input=step_in,
                execution_prices=scaled_px,
            )
        )

    backtester = WalkForwardBacktester(
        orchestrator=orchestrator,
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )
    finagent_bt: BacktestPerformanceMetrics = backtester.run_orchestrated_strategy(
        steps, strategy_name="FinAgent Multi-Agent"
    )
    eqw_bt: BacktestPerformanceMetrics = backtester.run_equal_weight_benchmark(
        steps, min_cash_weight=min_cash_weight
    )
    bnh_bt: BacktestPerformanceMetrics = backtester.run_buy_and_hold_benchmark(
        steps, min_cash_weight=min_cash_weight
    )
    ablation_report: AblationStudyReport = run_ablation_study(
        steps=steps,
        orchestrator=orchestrator,
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )
    sensitivity_report: SensitivityAnalysisReport = run_sensitivity_analysis(
        steps=steps,
        transaction_cost_bps_grid=[0.0, 10.0, 25.0, 50.0],
        max_position_weight_grid=[0.25, 0.35, 0.50],
        orchestrator=orchestrator,
        initial_capital=initial_capital,
        slippage_bps=slippage_bps,
    )

    return {
        "orchestration_result": result,
        "portfolio_snapshot": snapshot,
        "orders": orders,
        "view_model": view_model,
        "finagent_backtest": finagent_bt,
        "equal_weight_backtest": eqw_bt,
        "buy_and_hold_backtest": bnh_bt,
        "ablation_report": ablation_report,
        "sensitivity_report": sensitivity_report,
    }

def build_dashboard_ticker_feed(
    sim: dict[str, Any],
    is_inr: bool = False,
    fx_rate: float = 84.0,
    live_quotes: list[LiveTickerQuote] | None = None,
    live_news: list[dict[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Assemble market ticker quotes and news items for the moving ticker bar.

    Uses `live_quotes` and `live_news` when provided; otherwise displays clearly
    labeled offline demo anchors alongside active portfolio assets.
    """
    orch_res: OrchestrationResult = sim["orchestration_result"]
    snap: PortfolioSnapshot = sim["portfolio_snapshot"]

    curr_sym = "₹" if is_inr else "$"
    market_items: list[dict[str, Any]] = []

    if live_quotes:
        for q in live_quotes:
            if q.native_currency == "USD":
                price_val = q.close_price * fx_rate if is_inr else q.close_price
            else:
                price_val = (
                    q.close_price
                    if is_inr
                    else (q.close_price / fx_rate if fx_rate > 0 else q.close_price)
                )
            market_items.append(
                {
                    "name": q.name,
                    "symbol": q.symbol,
                    "price": f"{curr_sym}{price_val:,.2f}",
                    "change": f"{q.change_pct:+.2%}",
                    "tone": tone_for_number(q.change_pct),
                }
            )
    else:
        # Demo fallback anchors when live market feed is not fetched
        benchmarks = [
            {"name": "S&P 500 [DEMO]", "symbol": "^GSPC", "base_usd": 5815.20, "chg": "+0.62%", "tone": "pos"},
            {"name": "NASDAQ [DEMO]", "symbol": "^IXIC", "base_usd": 18342.90, "chg": "+0.84%", "tone": "pos"},
            {"name": "DOW JONES [DEMO]", "symbol": "^DJI", "base_usd": 42863.80, "chg": "-0.15%", "tone": "neg"},
            {"name": "NIFTY 50 [DEMO]", "symbol": "^NSEI", "base_inr": 24964.25, "chg": "+0.41%", "tone": "pos"},
            {"name": "SENSEX [DEMO]", "symbol": "^BSESN", "base_inr": 81611.40, "chg": "+0.38%", "tone": "pos"},
        ]
        for b in benchmarks:
            if "base_usd" in b:
                price_val = b["base_usd"] * fx_rate if is_inr else b["base_usd"]
            else:
                price_val = b["base_inr"] if is_inr else (b["base_inr"] / fx_rate if fx_rate > 0 else b["base_inr"])
            market_items.append(
                {
                    "name": b["name"],
                    "symbol": b["symbol"],
                    "price": f"{curr_sym}{price_val:,.2f}",
                    "change": b["chg"],
                    "tone": b["tone"],
                }
            )

    # 2. Portfolio Assets
    for sym in orch_res.symbols:
        pos = snap.positions.get(sym)
        if pos:
            price_val = pos.market_price * fx_rate if is_inr else pos.market_price
            ret = (pos.market_price / pos.average_cost - 1.0) if pos.average_cost > 0 else 0.0
            tone = tone_for_number(ret)
            market_items.append(
                {
                    "name": sym,
                    "symbol": sym,
                    "price": f"{curr_sym}{price_val:,.2f}",
                    "change": f"{ret:+.2%}",
                    "tone": tone,
                }
            )

    # 3. News Headlines & Agent Catalysts
    news_items: list[dict[str, str]] = list(live_news or [])
    if orch_res.sentiment_reports:
        for sym, s_rep in orch_res.sentiment_reports.items():
            for art in s_rep.scored_articles[:2]:
                sc = art.sentiment_scores
                sig = (
                    "BULLISH"
                    if sc and sc.positive > 0.5
                    else ("BEARISH" if sc and sc.negative > 0.5 else "SENTIMENT")
                )
                news_items.append(
                    {
                        "tag": f"{sym} {sig}",
                        "headline": art.headline,
                    }
                )
    if orch_res.macro_report:
        m = orch_res.macro_report
        news_items.append(
            {
                "tag": "MACRO REGIME",
                "headline": f"FRED: {m.regime_interpretation.regime_classification.title()} regime — {m.regime_interpretation.risk_context_signal}",
            }
        )
        for s in list(m.series_summaries.values())[:2]:
            news_items.append(
                {
                    "tag": f"FRED {s.series_id}",
                    "headline": f"{s.title}: {s.latest_value} {s.units} ({s.trend_direction} trend)",
                }
            )

    if not news_items:
        news_items.append(
            {
                "tag": "INFO",
                "headline": "Click '🔄 Refresh Live Ticker Bar & FX' in the sidebar to load public Yahoo Finance headlines",
            }
        )

    return market_items, news_items


def render_position_widget(
    st: Any,
    go: Any,
    is_inr_default: bool = False,
    default_fx_rate: float = 84.0,
) -> None:  # pragma: no cover
    """Streamlit widget: compare an existing holding with the latest close.

    Supports both US Dollars ($) and Indian Rupees (₹), includes a 120-day
    price/SMA chart + deterministic Technical Agent verdict, and a What-If
    target price simulator. Educational simulation only, not investment advice.
    """
    import importlib

    import finagent.portfolio.position_compare as _pc_mod
    from finagent.data.providers.base import MarketDataProviderError

    if not hasattr(_pc_mod, "simulate_what_if_exit"):
        _pc_mod = importlib.reload(_pc_mod)

    DEFAULT_USD_INR_RATE = _pc_mod.DEFAULT_USD_INR_RATE
    compare_position = _pc_mod.compare_position
    fetch_latest_price = _pc_mod.fetch_latest_price
    is_indian_ticker = _pc_mod.is_indian_ticker
    normalize_symbol = _pc_mod.normalize_symbol
    simulate_what_if_exit = _pc_mod.simulate_what_if_exit

    st.subheader("My Investment vs Latest Market Price")
    st.caption(
        "Enter what you hold and what you plan to add. Price = latest completed daily "
        "close (Yahoo Finance), not a real-time quote. Educational simulation only, not investment advice."
    )

    # Sync widget currency & FX rate when the sidebar Display Currency / FX changes
    expected_curr_opt = "INR (₹)" if is_inr_default else "USD ($)"
    if st.session_state.get("_pc_synced_sidebar_inr") != is_inr_default:
        st.session_state["pc_currency_mode"] = expected_curr_opt
        st.session_state["_pc_synced_sidebar_inr"] = is_inr_default
    effective_fx_default = default_fx_rate if default_fx_rate > 0 else DEFAULT_USD_INR_RATE
    if st.session_state.get("_pc_synced_sidebar_fx") != effective_fx_default:
        st.session_state["pc_fx_rate"] = float(effective_fx_default)
        st.session_state["_pc_synced_sidebar_fx"] = effective_fx_default

    c_curr1, c_curr2 = st.columns([2, 2])
    with c_curr1:
        selected_curr = st.radio(
            "Widget Currency",
            options=["USD ($)", "INR (₹)"],
            index=1 if is_inr_default else 0,
            horizontal=True,
            key="pc_currency_mode",
            help="Choose whether to view and compare your investment in US Dollars ($) or Indian Rupees (₹).",
        )
    is_inr = selected_curr.startswith("INR")
    curr_sym = "₹" if is_inr else "$"

    with c_curr2:
        if is_inr:
            fx_rate = float(
                st.number_input(
                    "USD to INR Rate (₹ / $)",
                    min_value=1.0,
                    max_value=200.0,
                    value=float(effective_fx_default),
                    step=0.5,
                    key="pc_fx_rate",
                    help="Exchange rate used when converting between USD quotes and INR.",
                )
            )
        else:
            fx_rate = 1.0

    c1, c2, c3, c4 = st.columns(4)
    default_sym = "RELIANCE.NS" if is_inr else "AAPL"
    symbol = normalize_symbol(c1.text_input("Ticker", value=default_sym, key=f"pc_symbol_{selected_curr}"))
    if not symbol:
        st.info("Enter a ticker symbol (e.g. AAPL, MSFT, RELIANCE.NS) to compare.")
        return
    c1.caption(f"Using symbol: `{symbol}` (e.g. AAPL, MSFT, RELIANCE.NS, ^DJI, ^NSEI)")
    shares = c2.number_input(
        "Shares I hold", min_value=0.0, value=10.0, step=1.0, key=f"pc_shares_{selected_curr}"
    )
    default_cost = 2500.0 if is_inr else 150.0
    avg_cost = c3.number_input(
        f"My avg buy price ({curr_sym})",
        min_value=0.0,
        value=default_cost,
        step=1.0 if not is_inr else 10.0,
        key=f"pc_cost_{selected_curr}",
    )
    default_new = 50000.0 if is_inr else 1000.0
    new_inv = c4.number_input(
        f"Amount I plan to invest ({curr_sym})",
        min_value=0.0,
        value=default_new,
        step=100.0 if not is_inr else 1000.0,
        key=f"pc_new_{selected_curr}",
    )

    price_key = f"pc_price_input_{selected_curr}_{symbol}"
    if st.button("Fetch latest price & technical chart", key="pc_fetch"):
        try:
            from finagent.data.providers.yahoo import YahooFinanceProvider

            provider = YahooFinanceProvider()
            fetched_now = fetch_latest_price(provider, symbol)
            st.session_state["pc_price"] = fetched_now
            is_inr_sym = is_indian_ticker(symbol)
            if is_inr and not is_inr_sym:
                st.session_state[price_key] = round(fetched_now.price * fx_rate, 2)
            elif not is_inr and is_inr_sym:
                st.session_state[price_key] = (
                    round(fetched_now.price / fx_rate, 2) if fx_rate > 0 else fetched_now.price
                )
            else:
                st.session_state[price_key] = float(fetched_now.price)
            try:
                st.session_state["pc_snapshot"] = analyze_single_ticker_snapshot(symbol)
            except Exception:
                st.session_state.pop("pc_snapshot", None)
        except MarketDataProviderError as exc:
            st.session_state.pop("pc_price", None)
            st.session_state.pop("pc_snapshot", None)
            st.error(f"Could not fetch a price: {exc}. Using editable price below.")
        except Exception as exc:  # e.g. yfinance not installed
            st.session_state.pop("pc_price", None)
            st.session_state.pop("pc_snapshot", None)
            st.error(f"Price provider unavailable: {exc}. Using editable price below.")

    fetched = st.session_state.get("pc_price")
    fallback_ref_price = round(avg_cost * 1.08, 2) if avg_cost > 0 else (2700.0 if is_inr else 165.0)
    default_price = fallback_ref_price
    if fetched is not None and fetched.symbol == symbol:
        is_inr_asset = is_indian_ticker(symbol)
        if is_inr and not is_inr_asset:
            converted_price = round(fetched.price * fx_rate, 2)
            st.success(
                f"{fetched.symbol}: ${fetched.price:,.2f} USD (close of {fetched.as_of}, {fetched.source}) "
                f"➔ **Converted: ₹{converted_price:,.2f}** at ₹{fx_rate:.2f}/$"
            )
            default_price = converted_price
        elif not is_inr and is_inr_asset:
            converted_price = round(fetched.price / fx_rate, 2) if fx_rate > 0 else fetched.price
            st.success(
                f"{fetched.symbol}: ₹{fetched.price:,.2f} INR (close of {fetched.as_of}, {fetched.source}) "
                f"➔ **Converted: ${converted_price:,.2f}** at ₹{fx_rate:.2f}/$"
            )
            default_price = converted_price
        else:
            unit = "₹" if is_inr_asset else "$"
            st.success(
                f"{fetched.symbol}: {unit}{fetched.price:,.2f} — close of {fetched.as_of} "
                f"(source: {fetched.source})"
            )
            default_price = fetched.price
    else:
        st.caption(
            f"Showing simulated reference price ({curr_sym}{default_price:,.2f}). "
            "Click **Fetch latest price & technical chart** above to load live Yahoo Finance data, or edit below."
        )

    price = st.number_input(
        f"Price used for comparison ({curr_sym}) — editable",
        min_value=0.0,
        value=float(default_price),
        step=0.5 if not is_inr else 5.0,
        key=price_key,
    )

    if price <= 0:
        st.info(f"Fetch the latest price or enter one in {curr_sym} to see the comparison.")
        return
    try:
        r = compare_position(symbol, shares, avg_cost, price, new_inv)
    except ValueError as exc:
        st.warning(str(exc))
        return

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Cost basis", f"{curr_sym}{r.cost_basis:,.2f}")
    k2.metric("Market value", f"{curr_sym}{r.market_value:,.2f}")
    k3.metric("Unrealized P&L", f"{curr_sym}{r.unrealized_pnl:,.2f}", f"{r.unrealized_return:+.2%}")
    k4.metric("Price vs my avg cost", f"{r.price_vs_cost:+.2%}")

    if new_inv > 0:
        st.markdown(f"**If I invest the planned amount ({curr_sym}{new_inv:,.2f}) at this price**")
        n1, n2, n3, n4 = st.columns(4)
        n1.metric("New shares", f"{r.new_shares:,.4f}")
        n2.metric("Blended avg cost", f"{curr_sym}{r.blended_avg_cost:,.2f}")
        n3.metric("Total shares", f"{r.total_shares_after:,.4f}")
        n4.metric("Move needed to break even", f"{r.breakeven_move:+.2%}")
        st.caption("Assumes execution at the price above with no fees or slippage.")

    # Interactive What-If Future Price Simulator
    st.markdown("---")
    st.markdown("**🔮 What-If Future Price Simulator**")
    what_if_pct = st.slider(
        "Simulate hypothetical price change from comparison price (%)",
        min_value=-40,
        max_value=60,
        value=10,
        step=5,
        key="pc_what_if_pct",
    )
    target_px = round(price * (1.0 + what_if_pct / 100.0), 4)
    wif = simulate_what_if_exit(r, target_price=target_px)
    w1, w2, w3, w4 = st.columns(4)
    w1.metric("Simulated Exit Price", f"{curr_sym}{wif.target_price:,.2f}", f"{wif.price_change_from_current_pct:+.1%}")
    w2.metric("Projected Position Value", f"{curr_sym}{wif.projected_value:,.2f}")
    w3.metric("Projected Profit / Loss", f"{curr_sym}{wif.projected_pnl:,.2f}", f"{wif.projected_return_pct:+.2%}")
    w4.metric("Total Invested Capital", f"{curr_sym}{wif.total_invested:,.2f}")

    # Cost vs Market Price Bar Chart
    fig = go.Figure(
        go.Bar(
            x=["My avg cost", "Blended avg cost", "Price used", "What-If Target"],
            y=[r.avg_cost, r.blended_avg_cost, r.current_price, wif.target_price],
            marker_color=["#64748b", "#0d9488", "#18181b", "#059669"],
        )
    )
    fig.update_layout(yaxis_title=f"{curr_sym} per share", showlegend=False)
    style_figure(fig, height=300)
    st.plotly_chart(fig, width="stretch")

    # 120-Day Historical Price + SMA-5/20 + Technical Agent Signal (when live fetch succeeded)
    snap_info: SingleTickerSnapshot | None = st.session_state.get("pc_snapshot")
    if snap_info is not None and snap_info.symbol == symbol and snap_info.chart_records:
        st.markdown("---")
        st.markdown(f"**📈 FinAgent Technical Snapshot — `{snap_info.symbol}`** (`{snap_info.deterministic_signal}`, score `{snap_info.deterministic_score:+.2f}`)")
        st.caption(f"{snap_info.trend_summary} | {snap_info.momentum_summary}")
        is_inr_asset = is_indian_ticker(symbol)
        mult = fx_rate if (is_inr and not is_inr_asset) else ((1.0 / fx_rate) if (not is_inr and is_inr_asset and fx_rate > 0) else 1.0)

        chart_df = pd.DataFrame(snap_info.chart_records)
        hist_fig = go.Figure()
        hist_fig.add_trace(
            go.Scatter(x=chart_df["timestamp"], y=chart_df["close"] * mult, mode="lines", name=f"Close ({curr_sym})")
        )
        if chart_df["sma_5"].notna().any():
            hist_fig.add_trace(
                go.Scatter(x=chart_df["timestamp"], y=chart_df["sma_5"] * mult, mode="lines", name="SMA 5")
            )
        if chart_df["sma_20"].notna().any():
            hist_fig.add_trace(
                go.Scatter(x=chart_df["timestamp"], y=chart_df["sma_20"] * mult, mode="lines", name="SMA 20")
            )
        hist_fig.update_layout(
            title=f"{snap_info.symbol} — 120-Day Historical Close & Moving Averages ({curr_sym})",
            xaxis_title="Session Date (UTC)",
            yaxis_title=f"Price ({curr_sym})",
        )
        style_figure(hist_fig, height=360)
        st.plotly_chart(hist_fig, width="stretch")


def main() -> None:  # pragma: no cover
    """Launch the interactive Streamlit FinAgent Dashboard."""
    import plotly.express as px
    import plotly.graph_objects as go
    import streamlit as st

    st.set_page_config(
        page_title="FinAgent — Multi-Agent AI Investment Research & Paper Trading",
        page_icon="📈",
        layout="wide",
    )
    st.markdown(THEME_CSS, unsafe_allow_html=True)

    # ------------------------------------------------------------------
    # Sidebar Interactive Controls
    # ------------------------------------------------------------------
    cfg = get_settings()

    with st.sidebar:
        st.header("⚙️ Simulation & Risk Controls")

        st.subheader("📡 Market Data Mode")
        data_mode = st.radio(
            "Research Universe",
            options=["Offline Demo (Synthetic)", "Live Market Tickers (Yahoo Finance)"],
            index=0,
            key="fa_data_mode",
            help="Run on deterministic offline fixtures or fetch real Yahoo Finance daily OHLCV bars.",
        )
        is_live_mode = data_mode.startswith("Live")
        live_tickers_raw = ""
        include_live_news = False
        include_live_macro = False
        persist_cycle = False
        if is_live_mode:
            live_tickers_raw = st.text_input(
                "Live Tickers (comma-separated)",
                value="AAPL, MSFT, NVDA",
                key="fa_live_tickers",
                help="Enter US or Indian NSE/BSE tickers (e.g., AAPL, MSFT, RELIANCE.NS, TCS.NS).",
            )
            include_live_news = st.checkbox(
                "Fetch Live Yahoo News (Sentiment Agent)",
                value=True,
                key="fa_live_news_opt",
            )
            include_live_macro = st.checkbox(
                "Fetch Live FRED Macro Data",
                value=bool(cfg.FRED_API_KEY),
                key="fa_live_macro_opt",
                disabled=not bool(cfg.FRED_API_KEY),
                help="Requires FRED_API_KEY in .env to pull FEDFUNDS, CPI, GDP, and UNRATE.",
            )
            persist_cycle = st.checkbox(
                "Persist Cycle to Store",
                value=False,
                key="fa_persist_cycle_opt",
                help="Saves decision, orders, and snapshot to MongoDB (or in-memory fallback).",
            )
            if st.button("⚡ Force Refresh Live Market Data", key="fa_force_live_sim"):
                st.session_state.pop("fa_live_sim_cache", None)
        st.caption(
            f"LLM Provider: `{getattr(cfg, 'LLM_PROVIDER', 'mock')}` · "
            f"Store: `{getattr(cfg, 'PORTFOLIO_STORE_BACKEND', 'auto')}`"
        )

        if st.button("🔄 Refresh Live Ticker Bar & FX", key="fa_refresh_live_bar"):
            try:
                sym_list = (
                    [s.strip().upper() for s in live_tickers_raw.split(",") if s.strip()]
                    if live_tickers_raw
                    else ["AAPL", "MSFT", "NVDA"]
                )
                with ThreadPoolExecutor(max_workers=3) as pool:
                    fut_quotes = pool.submit(fetch_live_ticker_quotes)
                    fut_fx = pool.submit(fetch_live_fx_rate)
                    fut_news = pool.submit(fetch_live_yahoo_news, sym_list, 2)
                    quotes = fut_quotes.result()
                    fx_q = fut_fx.result()
                    news = fut_news.result()
                st.session_state["fa_live_quotes"] = quotes
                st.session_state["fa_live_news"] = news
                if fx_q.is_live:
                    st.session_state["fa_live_fx"] = fx_q.rate
            except Exception as exc:
                st.warning(f"Live quote refresh unavailable: {exc}")

        st.subheader("💵 Currency Display")
        currency_choice = st.radio(
            "Display Currency",
            options=["USD ($)", "INR (₹)"],
            index=0,
            horizontal=True,
            key="fa_display_currency",
            help="Choose whether to view portfolio metrics in US Dollars ($) or Indian Rupees (₹).",
        )
        is_inr = currency_choice.startswith("INR")
        curr_sym = "₹" if is_inr else "$"
        default_fx = float(st.session_state.get("fa_live_fx", 84.0))
        if is_inr:
            fx_rate = float(
                st.number_input(
                    "USD to INR Rate (₹ / $)",
                    min_value=1.0,
                    max_value=200.0,
                    value=default_fx,
                    step=0.5,
                    key="fa_sidebar_fx_rate",
                    help="Exchange rate used to convert simulation baseline values to Indian Rupees.",
                )
            )
        else:
            fx_rate = 1.0

        initial_capital = float(
            st.number_input(
                f"Virtual Initial Capital ({curr_sym})",
                min_value=100_000 if not is_inr else 8_000_000,
                max_value=10_000_000 if not is_inr else 800_000_000,
                value=1_000_000 if not is_inr else 84_000_000,
                step=100_000 if not is_inr else 1_000_000,
                key=f"fa_init_capital_{'inr' if is_inr else 'usd'}",
            )
        )
        sim_capital_usd = initial_capital / fx_rate if is_inr else initial_capital

        st.subheader("Portfolio Constraints")
        max_pos_w = st.slider("Max Position Weight", 0.15, 0.60, 0.35, 0.05, key="fa_max_pos_w")
        max_sec_w = st.slider("Max Sector Weight", 0.25, 0.80, 0.60, 0.05, key="fa_max_sec_w")
        min_cash_w = st.slider("Min Cash Reserve", 0.05, 0.40, 0.10, 0.05, key="fa_min_cash_w")

        st.subheader("Risk Manager Gate Limits")
        max_var = st.slider("Max 1-Day VaR (95%)", 0.005, 0.050, 0.025, 0.002, key="fa_max_var")
        max_cvar = st.slider("Max 1-Day CVaR (95%)", 0.010, 0.070, 0.035, 0.002, key="fa_max_cvar")
        max_dd = st.slider("Max Drawdown Limit", 0.05, 0.30, 0.15, 0.01, key="fa_max_dd")

        st.subheader("Active Agent Nodes (Ablation)")
        use_fund = st.checkbox("Fundamental Agent (SEC 10-K/10-Q)", value=True, key="fa_use_fund")
        use_tech = st.checkbox("Technical Agent (OHLCV Indicators)", value=True, key="fa_use_tech")
        use_sent = st.checkbox("Sentiment Agent (FinBERT News)", value=True, key="fa_use_sent")
        use_macro = st.checkbox("Macro Agent (FRED Series)", value=True, key="fa_use_macro")
        use_risk = st.checkbox("Risk Manager Gate (VaR/CVaR)", value=True, key="fa_use_risk")

        st.subheader("Execution Friction")
        tx_cost_bps = float(st.slider("Transaction Cost (bps)", 0, 50, 10, 5, key="fa_tx_cost_bps"))
        slip_bps = float(st.slider("Slippage (bps)", 0, 25, 5, 1, key="fa_slip_bps"))

        st.subheader("📺 Live Financial TV")
        with st.expander("Bloomberg Live Broadcast", expanded=False):
            live_tv_url_raw = st.text_input(
                "YouTube Live Stream URL",
                value=DEFAULT_BLOOMBERG_LIVE_URL,
                key="fa_live_tv_url",
                help="Paste any Bloomberg or financial news YouTube Live URL (/live/<id> or watch?v=<id>).",
            )
            normalized_tv_url = normalize_youtube_url(live_tv_url_raw)
            dock_tv_main = st.checkbox(
                "📌 Expand on Main Dashboard",
                value=False,
                key="fa_dock_live_tv",
                help="Keep the Bloomberg Live Broadcast panel expanded below the market ticker tape.",
            )
            st.video(normalized_tv_url)
            st.caption(
                f"Live global market coverage · [Open on YouTube ↗]({normalized_tv_url})"
            )

    enabled_set: set[AgentNodeName] = set()
    if use_fund:
        enabled_set.add("fundamental")
    if use_tech:
        enabled_set.add("technical")
    if use_sent:
        enabled_set.add("sentiment")
    if use_macro:
        enabled_set.add("macro")
    if use_risk:
        enabled_set.add("risk_gate")

    live_error_msg: str | None = None
    active_data_badge = "OFFLINE SYNTHETIC DEMO DATA"
    sim: dict[str, Any] | None = None
    if is_live_mode:
        live_syms = [s.strip().upper() for s in live_tickers_raw.split(",") if s.strip()]
        cache_key = (
            tuple(live_syms),
            round(sim_capital_usd, 2),
            max_pos_w,
            max_sec_w,
            min_cash_w,
            max_var,
            max_cvar,
            max_dd,
            tx_cost_bps,
            slip_bps,
            tuple(sorted(enabled_set)),
            include_live_news,
            include_live_macro,
        )
        now_mono = time.monotonic()
        cached_entry = st.session_state.get("fa_live_sim_cache")
        try:
            if (
                cached_entry is not None
                and cached_entry.get("key") == cache_key
                and (now_mono - cached_entry.get("ts", 0.0)) < 300.0
                and not persist_cycle
            ):
                sim = cached_entry["sim"]
            else:
                with st.spinner("Fetching live Yahoo Finance data & running FinAgent..."):
                    sim = execute_live_ticker_simulation(
                        symbols=live_syms,
                        initial_capital=sim_capital_usd,
                        max_position_weight=max_pos_w,
                        max_sector_weight=max_sec_w,
                        min_cash_weight=min_cash_w,
                        max_daily_var=max_var,
                        max_daily_cvar=max_cvar,
                        max_drawdown_limit=max_dd,
                        transaction_cost_bps=tx_cost_bps,
                        slippage_bps=slip_bps,
                        enabled_agents=enabled_set,
                        include_live_news=include_live_news,
                        include_live_macro=include_live_macro,
                        persist_cycle=persist_cycle,
                    )
                st.session_state["fa_live_sim_cache"] = {
                    "key": cache_key,
                    "ts": now_mono,
                    "sim": sim,
                }
            active_data_badge = "LIVE YAHOO MARKET DATA"
            if sim.get("persisted_store_backend"):
                st.sidebar.success(
                    f"Cycle persisted to `{sim['persisted_store_backend']}` store."
                )
        except Exception as exc:
            live_error_msg = str(exc)

    if sim is None:
        offline_key = (
            round(sim_capital_usd, 2),
            max_pos_w,
            max_sec_w,
            min_cash_w,
            max_var,
            max_cvar,
            max_dd,
            tx_cost_bps,
            slip_bps,
            tuple(sorted(enabled_set)),
        )
        offline_cached = st.session_state.get("fa_offline_sim_cache")
        if offline_cached is not None and offline_cached.get("key") == offline_key:
            sim = offline_cached["sim"]
        else:
            sim = execute_dashboard_simulation(
                initial_capital=sim_capital_usd,
                max_position_weight=max_pos_w,
                max_sector_weight=max_sec_w,
                min_cash_weight=min_cash_w,
                max_daily_var=max_var,
                max_daily_cvar=max_cvar,
                max_drawdown_limit=max_dd,
                transaction_cost_bps=tx_cost_bps,
                slippage_bps=slip_bps,
                enabled_agents=enabled_set,
            )
            st.session_state["fa_offline_sim_cache"] = {
                "key": offline_key,
                "sim": sim,
            }

    st.markdown(
        hero_html(
            "📈 FinAgent",
            "Multi-agent AI investment research with an independent deterministic risk gate "
            "and simulated paper trading.",
            [
                "PUBLIC DATA ONLY",
                "VIRTUAL CAPITAL",
                active_data_badge,
                "NO LOOK-AHEAD",
            ],
        ),
        unsafe_allow_html=True,
    )

    if live_error_msg:
        st.warning(
            f"Live market data fetch failed ({live_error_msg}). Showing offline synthetic demo instead."
        )
    elif sim.get("failed_symbols"):
        failed_txt = "; ".join(f"{k}: {v}" for k, v in sim["failed_symbols"].items())
        st.warning(f"Some live tickers could not be loaded: {failed_txt}")

    vm: DashboardViewModel = sim["view_model"]
    orch_res: OrchestrationResult = sim["orchestration_result"]
    snap: PortfolioSnapshot = sim["portfolio_snapshot"]
    orders: list[SimulatedOrder] = sim["orders"]
    rp = vm.risk_panel

    # ------------------------------------------------------------------
    # Moving Live Market & News Ticker Taskbar (Yahoo Finance style)
    # ------------------------------------------------------------------
    cached_quotes = st.session_state.get("fa_live_quotes")
    cached_news = st.session_state.get("fa_live_news")
    mkt_items, nws_items = build_dashboard_ticker_feed(
        sim,
        is_inr=is_inr,
        fx_rate=fx_rate,
        live_quotes=cached_quotes,
        live_news=cached_news,
    )
    tape_badge = "LIVE MARKET" if cached_quotes else "DEMO PULSE"
    st.markdown(
        ticker_tape_html(mkt_items, nws_items, badge_label=tape_badge),
        unsafe_allow_html=True,
    )

    # ------------------------------------------------------------------
    # Collapsible Bloomberg Live Broadcast Desk (Zero Lag When Collapsed)
    # ------------------------------------------------------------------
    with st.expander(
        "📺 Bloomberg Live Broadcast — Global Financial News & Macroeconomic Coverage",
        expanded=bool(dock_tv_main),
    ):
        tv_col_video, tv_col_meta = st.columns([1.85, 1.15])
        with tv_col_video:
            st.video(normalized_tv_url)
        with tv_col_meta:
            st.markdown("#### 📡 Live Broadcast Desk")
            st.caption(
                "Monitor live central bank briefings, earnings calls, and global macroeconomic "
                "catalysts alongside FinAgent's Sentiment and Macro Agent signals."
            )
            st.markdown(
                f"- **Active Macro Regime:** `{vm.macro_regime}` (`{vm.macro_risk_signal}`)\n"
                f"- **Risk Gate Verdict:** `{rp.risk_gate_status}` (1-Day VaR: `{rp.daily_var_95_pct:.2%}`)\n"
                f"- **Tracked Universe:** `{', '.join(orch_res.symbols)}`\n"
                f"- **Stream Source:** [Watch directly on YouTube ↗]({normalized_tv_url})"
            )
            st.info(
                "Tip: You can customize or update the YouTube Live URL anytime in the sidebar "
                "under **📺 Live Financial TV**."
            )

    # ------------------------------------------------------------------
    # Glassy V2 Hero Bento Grid (Balance Card · 2x2 Stats · Allocation Bar)
    # ------------------------------------------------------------------
    invested_usd = max(0.0, rp.portfolio_equity - rp.cash_balance)
    currency_tag = "INR ₹" if is_inr else "USD $"
    bento_left, bento_mid, bento_right = st.columns([1.25, 1.35, 1.25])

    with bento_left:
        st.markdown(
            bento_balance_card_html(
                equity_str=f"{curr_sym}{rp.portfolio_equity * fx_rate:,.2f}",
                currency_label=currency_tag,
                return_delta=f"{rp.cumulative_return:+.2%} since inception",
                return_tone=tone_for_number(rp.cumulative_return),
                cash_str=f"{curr_sym}{rp.cash_balance * fx_rate:,.0f}",
                invested_str=f"{curr_sym}{invested_usd * fx_rate:,.0f}",
                verdict=rp.risk_gate_status,
            ),
            unsafe_allow_html=True,
        )

    with bento_mid:
        m_row1_c1, m_row1_c2 = st.columns(2)
        m_row1_c1.markdown(
            kpi_card_html(
                "Risk Gate Verdict",
                rp.risk_gate_status,
                f"{rp.revision_iterations} review cycle(s)",
                tone=tone_for_verdict(rp.risk_gate_status),
                featured=True,
            ),
            unsafe_allow_html=True,
        )
        m_row1_c2.markdown(
            kpi_card_html(
                "1-Day VaR (95%)",
                f"{curr_sym}{rp.daily_var_95_dollar * fx_rate:,.0f}",
                f"{rp.daily_var_95_pct:.2%} of equity",
                tone="neutral",
            ),
            unsafe_allow_html=True,
        )
        m_row2_c1, m_row2_c2 = st.columns(2)
        m_row2_c1.markdown(
            kpi_card_html(
                "1-Day CVaR (95%)",
                f"{curr_sym}{rp.daily_cvar_95_dollar * fx_rate:,.0f}",
                f"{rp.daily_cvar_95_pct:.2%} tail loss",
                tone="neutral",
            ),
            unsafe_allow_html=True,
        )
        m_row2_c2.markdown(
            kpi_card_html(
                "Macro Regime",
                vm.macro_regime,
                f"Signal: {vm.macro_risk_signal}",
                tone="neutral",
            ),
            unsafe_allow_html=True,
        )

    with bento_right:
        bento_weights = pd.DataFrame(
            [
                {
                    "Bucket": r.symbol,
                    "Invested (%)": round(r.target_weight * 100, 1),
                    "Conviction (%)": round(r.composite_conviction * 100, 1),
                }
                for r in vm.debate_rows
            ]
        )
        if bento_weights.empty:
            st.info("No asset allocation weights generated in this cycle.")
        else:
            fig_bento = go.Figure()
            fig_bento.add_trace(
                go.Bar(
                    x=bento_weights["Bucket"],
                    y=bento_weights["Invested (%)"],
                    name="Target Weight %",
                    marker_color="#18181b",
                )
            )
            fig_bento.add_trace(
                go.Bar(
                    x=bento_weights["Bucket"],
                    y=bento_weights["Conviction (%)"],
                    name="AI Conviction %",
                    marker_color="#059669",
                )
            )
            fig_bento.update_layout(
                barmode="group",
                title="Target Weight vs. AI Conviction (%)",
                yaxis_title="%",
            )
            style_figure(fig_bento, height=252)
            st.plotly_chart(fig_bento, width="stretch")

    st.write("")
    st.markdown(
        risk_limit_meter_html(
            var_pct=rp.daily_var_95_pct,
            max_var_limit=max_var,
            var_dollar_str=f"{curr_sym}{rp.daily_var_95_dollar * fx_rate:,.0f}",
            cash_weight=rp.cash_weight,
            min_cash_weight=min_cash_w,
        ),
        unsafe_allow_html=True,
    )

    # ------------------------------------------------------------------
    # Plain-English Executive Brief (Frosted Glass V2)
    # ------------------------------------------------------------------
    alloc_summary_str = ", ".join(f"{r.symbol} ({r.target_weight:.0%})" for r in vm.debate_rows)
    st.markdown(
        executive_brief_html(
            risk_status=rp.risk_gate_status,
            revision_iterations=rp.revision_iterations,
            alloc_summary_str=alloc_summary_str,
            cash_balance_str=f"{curr_sym}{rp.cash_balance * fx_rate:,.2f}",
            cash_weight=rp.cash_weight,
            rationale_summary=orch_res.final_proposal.rationale.allocation_summary,
            var_dollar_str=f"{curr_sym}{rp.daily_var_95_dollar * fx_rate:,.0f}",
            var_pct=rp.daily_var_95_pct,
        ),
        unsafe_allow_html=True,
    )

    with st.expander("💡 Beginner Jargon Buster — What do these terms mean in simple words?"):
        jb1, jb2 = st.columns(2)
        with jb1:
            st.markdown(
                """
                - **Value at Risk (1-Day 95% VaR)**: In 95 out of 100 days, the portfolio is not expected to lose more than this amount. It measures your typical bad-day market risk.
                - **Expected Shortfall / CVaR**: If a severe crash worse than the 95% VaR happens, CVaR estimates the average loss in that worst 5% tail.
                - **Cash Reserve**: Virtual money kept uninvested to protect against unexpected volatility and liquidity shocks.
                """
            )
        with jb2:
            st.markdown(
                """
                - **Composite Conviction**: A 0-to-1 consensus score combining Fundamental, Technical, Sentiment, and Macro analyst agents.
                - **Disagreement Score**: Measures how much the AI agents argued with each other. High disagreement triggers safety caps.
                - **Independent Risk Gate**: A deterministic Python gate (zero LLM hallucinations) with veto power to reject unsafe trades.
                """
            )

    if rp.violations:
        st.warning("**Risk Gate Violations Detected:** " + " | ".join(rp.violations))

    # ------------------------------------------------------------------
    # 5 Interactive Tabs
    # ------------------------------------------------------------------
    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
        [
            "📊 Portfolio & Risk Gate",
            "⚖️ Agent Debate & Disagreements",
            "🔍 Specialist Agent Reports",
            "🧾 Order Blotter & Graph Trace",
            "🧪 Walk-Forward & Ablation Lab",
            "💼 My Investment vs Live Price",
        ]
    )

    # TAB 6: Position vs latest price comparison widget
    with tab6:
        render_position_widget(st, go, is_inr_default=is_inr, default_fx_rate=fx_rate)

    # TAB 1: Portfolio Overview & Risk Gate
    with tab1:
        col_left, col_right = st.columns([1, 1])
        with col_left:
            st.subheader("Constrained Target Portfolio Weights")
            alloc_rows = [
                {"Asset": r.symbol, "Sector": r.sector, "Weight": r.target_weight}
                for r in vm.debate_rows
            ] + [{"Asset": "CASH_RESERVE", "Sector": "CASH", "Weight": rp.cash_weight}]
            alloc_df = pd.DataFrame(alloc_rows)
            fig_pie = px.pie(
                alloc_df,
                names="Asset",
                values="Weight",
                hole=0.62,
                title="Target Portfolio Allocation (Including Cash Reserve)",
            )
            fig_pie.update_traces(
                textinfo="label+percent",
                marker=dict(line=dict(color="rgba(255,255,255,0.85)", width=2)),
            )
            style_figure(fig_pie, height=420)
            st.plotly_chart(fig_pie, width="stretch")

        with col_right:
            st.subheader("Simulated Paper Holdings")
            if snap.positions:
                pos_df = pd.DataFrame(
                    [
                        {
                            "Symbol": p.symbol,
                            "Quantity": round(p.quantity, 2),
                            f"Avg Cost ({curr_sym})": round(p.average_cost * fx_rate, 2),
                            f"Market Price ({curr_sym})": round(p.market_price * fx_rate, 2),
                            f"Market Value ({curr_sym})": round(p.market_value * fx_rate, 2),
                            f"Unrealized P&L ({curr_sym})": round(p.unrealized_pnl * fx_rate, 2),
                            "Weight (%)": round(snap.weights.get(p.symbol, 0.0) * 100, 2),
                        }
                        for p in snap.positions.values()
                    ]
                )
                st.dataframe(pos_df, width="stretch", hide_index=True)
            else:
                st.info("Portfolio is currently holding 100% Cash.")

            st.subheader("Deterministic Risk Metrics")
            risk_df = pd.DataFrame(
                [
                    {"Metric": "1-Day Historical VaR (95%)", "Value": f"{rp.daily_var_95_pct:.2%} ({curr_sym}{rp.daily_var_95_dollar * fx_rate:,.2f})"},
                    {"Metric": "1-Day Expected Shortfall / CVaR (95%)", "Value": f"{rp.daily_cvar_95_pct:.2%} ({curr_sym}{rp.daily_cvar_95_dollar * fx_rate:,.2f})"},
                    {"Metric": "Historical Max Drawdown", "Value": f"-{rp.max_drawdown_pct:.2%}"},
                    {"Metric": "Annualized Realized Volatility", "Value": f"{rp.annualized_volatility_pct:.2%}"},
                    {"Metric": "Herfindahl-Hirschman Concentration (HHI)", "Value": f"{rp.hhi_concentration:.4f}"},
                ]
            )
            st.dataframe(risk_df, width="stretch", hide_index=True)

    # TAB 2: Multi-Agent Debate & Disagreement Matrix
    with tab2:
        st.subheader("Multi-Agent Signal Synthesis & Disagreement Matrix")
        debate_df = pd.DataFrame(
            [
                {
                    "Symbol": r.symbol,
                    "Sector": r.sector,
                    "Target Weight (%)": round(r.target_weight * 100, 2),
                    "Plain-English Takeaway": getattr(r, "plain_english_takeaway", "") or f"{r.disagreement_label} ({r.target_weight:.0%})",
                    "Fundamental": r.fundamental_signal,
                    "Technical": r.technical_signal,
                    "Sentiment": r.sentiment_signal,
                    "Composite Conviction": round(r.composite_conviction, 3),
                    "Disagreement Score": round(r.disagreement_score, 3),
                    "Consensus Status": r.disagreement_label,
                    "Verified Sources": ", ".join(r.supporting_sources),
                }
                for r in vm.debate_rows
            ]
        )
        if debate_df.empty:
            st.info("No asset debate signals produced in this cycle.")
        else:
            st.dataframe(debate_df, width="stretch", hide_index=True)

            fig_bar = px.bar(
                debate_df,
                x="Symbol",
                y=["Composite Conviction", "Disagreement Score"],
                barmode="group",
                title="Composite Agent Conviction vs. Inter-Agent Disagreement Score",
            )
            style_figure(fig_bar)
            st.plotly_chart(fig_bar, width="stretch")

        st.subheader("Portfolio Manager Synthesis Rationale")
        rationale = orch_res.final_proposal.rationale
        st.info(rationale.allocation_summary)
        st.markdown(f"**Debate & Disagreement:** {rationale.debate_and_disagreement_summary}")
        st.markdown(f"**Macro & Constraint Notes:** {rationale.macro_and_constraint_notes}")

    # TAB 3: Specialist Agent Deep-Dive Reports
    with tab3:
        if not orch_res.symbols:
            st.info("No asset symbols available in this orchestration run.")
        else:
            selected_sym = st.selectbox("Select Asset to Inspect Specialist Reports", orch_res.symbols)
            c1, c2 = st.columns(2)

            with c1:
                st.markdown(f"### 🏛️ Fundamental Agent — `{selected_sym}`")
                f_rep = orch_res.fundamental_reports.get(selected_sym)
                if f_rep:
                    qi = f_rep.qualitative_interpretation
                    st.write(f"**Signal:** `{qi.signal}` | **Uncertainty:** `{qi.uncertainty_level}`")
                    st.dataframe(
                        pd.DataFrame(fundamental_metric_rows(f_rep)),
                        width="stretch",
                        hide_index=True,
                    )
                    st.caption(qi.revenue_and_growth_view)
                    st.caption(qi.profitability_and_cash_flow_view)
                    st.caption(qi.leverage_and_balance_sheet_view)
                else:
                    st.warning("Fundamental Agent disabled or no filing data provided.")

                st.markdown(f"### 📰 Sentiment Agent (FinBERT) — `{selected_sym}`")
                s_rep = orch_res.sentiment_reports.get(selected_sym)
                if s_rep:
                    agg = s_rep.aggregate_sentiment
                    net_txt = (
                        f"{agg.mean_net_score:+.3f}" if agg.mean_net_score is not None else "n/a"
                    )
                    st.write(
                        f"**FinBERT Signal:** `{agg.deterministic_sentiment_signal}` | "
                        f"**Mean Net Sentiment:** `{net_txt}` | "
                        f"**Articles Analyzed:** `{agg.analyzed_article_count}`"
                    )
                    st.caption(s_rep.event_interpretation.event_and_catalyst_summary)
                    for line in sentiment_article_lines(s_rep):
                        st.markdown(line)
                else:
                    st.warning("Sentiment Agent disabled.")

            with c2:
                st.markdown(f"### 📉 Technical Agent — `{selected_sym}`")
                t_rep = orch_res.technical_reports.get(selected_sym)
                if t_rep:
                    vf = t_rep.verified_features
                    st.write(
                        f"**Signal:** `{vf.deterministic_signal}` | "
                        f"**Score:** `{vf.deterministic_score:+.2f}` | "
                        f"**Observations:** `{vf.observation_count}`"
                    )
                    st.dataframe(
                        pd.DataFrame(technical_indicator_rows(t_rep)),
                        width="stretch",
                        hide_index=True,
                    )
                    st.caption(t_rep.explanation.trend_summary)
                    st.caption(t_rep.explanation.momentum_and_oscillator_summary)
                else:
                    st.warning("Technical Agent disabled.")

                st.markdown("### 🌐 Macroeconomic Agent (FRED)")
                m_rep = orch_res.macro_report
                if m_rep:
                    st.write(
                        f"**Regime:** `{m_rep.regime_interpretation.regime_classification}` | "
                        f"**Risk Context:** `{m_rep.regime_interpretation.risk_context_signal}`"
                    )
                    macro_rows = [
                        {
                            "Series": s.series_id,
                            "Title": s.title,
                            "Latest Value": f"{s.latest_value} {s.units}",
                            "PoP Change": f"{(s.period_over_period_change or 0.0):+.2f}",
                            "Trend": s.trend_direction,
                        }
                        for s in m_rep.series_summaries.values()
                    ]
                    st.dataframe(pd.DataFrame(macro_rows), width="stretch", hide_index=True)
                else:
                    st.warning("Macro Agent disabled.")

    # TAB 4: Order Blotter & Workflow Trace
    with tab4:
        st.subheader("Simulated Paper-Trading Order Blotter")
        if orders:
            ord_df = pd.DataFrame(
                [
                    {
                        "Order ID": o.order_id,
                        "Side": o.side,
                        "Symbol": o.symbol,
                        "Quantity": round(o.quantity, 4),
                        f"Ref Price ({curr_sym})": round(o.reference_price * fx_rate, 2),
                        f"Exec Price ({curr_sym})": round(o.execution_price * fx_rate, 4),
                        f"Gross Notional ({curr_sym})": round(o.gross_notional * fx_rate, 2),
                        f"Slippage ({curr_sym})": round(o.slippage_cost * fx_rate, 2),
                        f"Tx Cost ({curr_sym})": round(o.transaction_cost * fx_rate, 2),
                        f"Resulting Cash ({curr_sym})": round(o.resulting_cash * fx_rate, 2),
                    }
                    for o in orders
                ]
            )
            st.dataframe(ord_df, width="stretch", hide_index=True)
        else:
            st.info("No simulated orders executed in this cycle.")

        st.subheader("LangGraph Stateful Execution Trace")
        for step_str in vm.workflow_trace_steps:
            st.code(step_str, language="text")

    # TAB 5: Walk-Forward Backtest, Ablation & Sensitivity Lab
    with tab5:
        fa_bt: BacktestPerformanceMetrics = sim["finagent_backtest"]
        eq_bt: BacktestPerformanceMetrics = sim["equal_weight_backtest"]
        bh_bt: BacktestPerformanceMetrics = sim["buy_and_hold_backtest"]
        abl: AblationStudyReport = sim["ablation_report"]
        sens: SensitivityAnalysisReport = sim["sensitivity_report"]

        st.subheader("Walk-Forward Equity Curve vs. Benchmarks")
        eq_fig = go.Figure()
        for label, bt in [
            ("FinAgent Multi-Agent", fa_bt),
            ("Equal-Weight Benchmark", eq_bt),
            ("Buy-and-Hold Benchmark", bh_bt),
        ]:
            ts_list = [s.timestamp.strftime("%Y-%m-%d") for s in bt.snapshots]
            val_list = [s.total_equity * fx_rate for s in bt.snapshots]
            eq_fig.add_trace(
                go.Scatter(x=ts_list, y=val_list, mode="lines+markers", name=label)
            )
        eq_fig.update_layout(
            xaxis_title="Rebalance Date (UTC)",
            yaxis_title=f"Simulated Portfolio Equity ({curr_sym})",
            legend_title="Strategy",
        )
        style_figure(eq_fig, height=420)
        st.plotly_chart(eq_fig, width="stretch")

        st.subheader("Multi-Agent Ablation Study (Removing Individual Modules)")
        abl_rows = [
            {
                "Variant": v.variant_name,
                "Enabled Nodes": ", ".join(v.enabled_agents) if v.enabled_agents else "Non-AI Baseline",
                f"Final Equity ({curr_sym})": round(v.metrics.final_equity * fx_rate, 2),
                "Cumulative Return (%)": round(v.metrics.cumulative_return * 100, 3),
                "Return Delta vs Full (%)": round(v.return_delta_vs_full * 100, 3),
                "Sharpe Ratio": round(v.metrics.sharpe_ratio, 3),
                "Max Drawdown (%)": round(v.metrics.max_drawdown * 100, 3),
                f"Tx Costs ({curr_sym})": round(v.metrics.total_transaction_costs * fx_rate, 2),
            }
            for v in abl.variants.values()
        ]
        st.dataframe(pd.DataFrame(abl_rows), width="stretch", hide_index=True)

        st.subheader("Transaction Cost & Position Cap Sensitivity Grid")
        sens_df = pd.DataFrame(
            [
                {
                    "Tx Cost (bps)": p.transaction_cost_bps,
                    "Max Position Cap (%)": round(p.max_position_weight * 100, 1),
                    "Cumulative Return (%)": round(p.cumulative_return * 100, 3),
                    "Sharpe Ratio": round(p.sharpe_ratio, 3),
                    "Max Drawdown (%)": round(p.max_drawdown * 100, 3),
                    "Total Turnover": round(p.total_turnover, 3),
                    f"Total Tx Costs ({curr_sym})": round(p.total_transaction_costs * fx_rate, 2),
                }
                for p in sens.points
            ]
        )
        st.dataframe(sens_df, width="stretch", hide_index=True)


if __name__ == "__main__":  # pragma: no cover
    main()
