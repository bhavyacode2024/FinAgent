"""Live public market-data adapters for the FinAgent Dashboard.

Provides clean, offline-testable helpers built on `MarketDataProvider` and
`MarketDataService` for:
1. Fetching latest benchmark closes and session changes for the moving ticker bar.
2. Fetching live USD/INR FX quotes (`INR=X`).
3. Fetching best-effort public news headlines via `yfinance` when available.
4. Running single-ticker historical chart + deterministic Technical Agent analysis.
5. Executing a full multi-agent + Risk Gate + walk-forward backtest on live tickers.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import hashlib
import logging
from typing import Any, Literal, Optional, Sequence

import pandas as pd
from pydantic import BaseModel, Field

from finagent.agents.llm import (
    LLMProvider,
    OpenAICompatibleLLMProvider,
    UnconfiguredLLMProvider,
    create_llm_provider,
)
from finagent.agents.macro import MacroAnalysisInput
from finagent.agents.orchestrator import (
    FinAgentOrchestrator,
    OrchestrationInput,
    OrchestrationResult,
    build_configured_orchestrator,
)
from finagent.agents.portfolio_manager import PortfolioConstraints
from finagent.agents.sentiment import SentimentAnalysisInput
from finagent.agents.sentiment_model import (
    FinBERTSentimentModel,
    FinancialSentimentModel,
    NewsArticleItem,
    SentimentScoreDistribution,
)
from finagent.agents.technical import TechnicalAnalysisInput, TechnicalAnalysisReport, TechnicalAgent
from finagent.core.config import get_settings
from finagent.dashboard.view_models import build_dashboard_view_model
from finagent.data.fred import (
    FREDHttpDataProvider,
    MacroDataError,
    MacroDataProvider,
    MacroObservation,
)
from finagent.data.providers.base import MarketDataProvider, MarketDataProviderError
from finagent.data.providers.yahoo import YahooFinanceProvider
from finagent.data.service import MarketDataService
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
from finagent.portfolio.engine import PaperTradingEngine
from finagent.portfolio.persistence import create_portfolio_store
from finagent.portfolio.position_compare import DEFAULT_USD_INR_RATE, is_indian_ticker
from finagent.risk.gate import RiskLimits, RiskManagerGate

logger = logging.getLogger(__name__)

AgentNodeName = Literal["fundamental", "technical", "sentiment", "macro", "risk_gate"]

DEFAULT_BENCHMARKS: tuple[tuple[str, str], ...] = (
    ("S&P 500", "^GSPC"),
    ("NASDAQ", "^IXIC"),
    ("DOW JONES", "^DJI"),
    ("NIFTY 50", "^NSEI"),
    ("SENSEX", "^BSESN"),
)


class LiveTickerQuote(BaseModel):
    """Latest completed daily close and 1-session return for a market symbol."""

    name: str
    symbol: str
    close_price: float = Field(gt=0)
    prev_close: Optional[float] = None
    change_pct: float = 0.0
    as_of: date
    native_currency: Literal["USD", "INR"]
    source: str


class LiveFXQuote(BaseModel):
    """USD/INR exchange rate quote with provenance."""

    rate: float = Field(gt=0)
    as_of: Optional[date] = None
    source: str
    is_live: bool = False


class SingleTickerSnapshot(BaseModel):
    """Historical price dataframe summary + Technical Agent verdict for Tab 6."""

    symbol: str
    as_of_date: date
    source: str
    from_cache: bool
    observation_count: int
    latest_close: float
    sma_5: Optional[float] = None
    sma_20: Optional[float] = None
    rsi_14: Optional[float] = None
    macd_line: Optional[float] = None
    annualized_volatility: Optional[float] = None
    deterministic_signal: str
    deterministic_score: float
    trend_summary: str
    momentum_summary: str
    chart_records: list[dict[str, Any]] = Field(default_factory=list)


def fetch_live_ticker_quotes(
    provider: Optional[MarketDataProvider] = None,
    benchmarks: Sequence[tuple[str, str]] = DEFAULT_BENCHMARKS,
    as_of_date: Optional[date] = None,
    lookback_days: int = 10,
) -> list[LiveTickerQuote]:
    """Fetch recent daily closes and 1-day percentage changes concurrently."""
    prov = provider or YahooFinanceProvider()
    end = as_of_date or date.today()
    start = end - timedelta(days=lookback_days)
    items = list(benchmarks)
    if not items:
        return []

    def _fetch_one(item: tuple[str, str]) -> Optional[LiveTickerQuote]:
        name, sym = item
        try:
            df = prov.fetch_ohlcv(sym, start, end)
            clean = df.dropna(subset=["close"]).sort_values("timestamp")
            if clean.empty:
                return None
            last_close = float(clean["close"].iloc[-1])
            prev_close = float(clean["close"].iloc[-2]) if len(clean) >= 2 else None
            chg = (
                (last_close / prev_close - 1.0)
                if prev_close is not None and prev_close > 0
                else 0.0
            )
            return LiveTickerQuote(
                name=name,
                symbol=sym,
                close_price=last_close,
                prev_close=prev_close,
                change_pct=chg,
                as_of=pd.Timestamp(clean["timestamp"].iloc[-1]).date(),
                native_currency="INR" if is_indian_ticker(sym) else "USD",
                source=prov.provider_name,
            )
        except MarketDataProviderError as exc:
            logger.info("Skipping benchmark '%s' (%s): %s", name, sym, exc)
        except Exception as exc:
            logger.warning("Unexpected error fetching benchmark '%s': %s", sym, exc)
        return None

    workers = min(len(items), 6)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_fetch_one, items))
    return [q for q in results if q is not None]


def fetch_live_fx_rate(
    provider: Optional[MarketDataProvider] = None,
    as_of_date: Optional[date] = None,
    lookback_days: int = 10,
) -> LiveFXQuote:
    """Fetch latest completed USD/INR close via Yahoo symbol `INR=X`, with safe fallback."""
    prov = provider or YahooFinanceProvider()
    end = as_of_date or date.today()
    start = end - timedelta(days=lookback_days)
    try:
        df = prov.fetch_ohlcv("INR=X", start, end)
        clean = df.dropna(subset=["close"]).sort_values("timestamp")
        if not clean.empty:
            rate = float(clean["close"].iloc[-1])
            if rate > 0:
                return LiveFXQuote(
                    rate=round(rate, 4),
                    as_of=pd.Timestamp(clean["timestamp"].iloc[-1]).date(),
                    source=prov.provider_name,
                    is_live=True,
                )
    except Exception as exc:
        logger.info("Live USD/INR FX fetch unavailable (%s); using fallback rate.", exc)

    return LiveFXQuote(
        rate=DEFAULT_USD_INR_RATE,
        as_of=None,
        source="fallback_default",
        is_live=False,
    )


def _parse_yahoo_news_timestamp(
    item: dict[str, Any],
    content: dict[str, Any],
    fallback: datetime,
) -> datetime:
    """Parse Yahoo Finance news publication timestamp into UTC `datetime`."""
    raw_unix = item.get("providerPublishTime") or content.get("providerPublishTime")
    if isinstance(raw_unix, (int, float)) and raw_unix > 0:
        return datetime.fromtimestamp(float(raw_unix), tz=timezone.utc)

    for key in ("pubDate", "displayTime", "publishedAt"):
        raw_iso = content.get(key) or item.get(key)
        if isinstance(raw_iso, str) and raw_iso.strip():
            try:
                parsed = datetime.fromisoformat(raw_iso.strip().replace("Z", "+00:00"))
                return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return fallback


def _extract_yahoo_news_entries(
    symbols: Sequence[str],
    max_per_symbol: int = 2,
    as_of: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    """Shared best-effort Yahoo Finance news parser for ticker bar and SentimentAgent."""
    try:
        import yfinance as yf
    except Exception:
        return []

    cutoff = as_of or datetime.now(timezone.utc)
    if cutoff.tzinfo is None:
        cutoff = cutoff.replace(tzinfo=timezone.utc)

    clean_syms = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
    if not clean_syms:
        return []

    def _fetch_sym_news(sym: str) -> list[dict[str, Any]]:
        sym_entries: list[dict[str, Any]] = []
        try:
            items = yf.Ticker(sym).news or []
            for item in items:
                if len(sym_entries) >= max_per_symbol:
                    break
                content = item.get("content") if isinstance(item.get("content"), dict) else item
                title = str(content.get("title") or item.get("title") or "").strip()
                if not title:
                    continue
                pub_dt = _parse_yahoo_news_timestamp(item, content, fallback=cutoff)
                if pub_dt > cutoff:
                    continue

                provider_info = content.get("provider")
                source = (
                    str(provider_info.get("displayName"))
                    if isinstance(provider_info, dict) and provider_info.get("displayName")
                    else str(item.get("publisher") or "Yahoo Finance")
                )
                canonical = content.get("canonicalUrl")
                url = (
                    str(canonical.get("url"))
                    if isinstance(canonical, dict) and canonical.get("url")
                    else (str(item.get("link")) if item.get("link") else None)
                )
                summary = str(content.get("summary") or content.get("description") or title).strip()
                sym_entries.append(
                    {
                        "symbol": sym,
                        "title": title,
                        "summary": summary,
                        "source": source,
                        "url": url,
                        "published_at": pub_dt,
                    }
                )
        except Exception as exc:
            logger.debug("Unable to fetch Yahoo news for %s: %s", sym, exc)
        return sym_entries

    workers = min(len(clean_syms), 6)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        per_symbol_lists = list(pool.map(_fetch_sym_news, clean_syms))

    entries: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    for sym_list in per_symbol_lists:
        for entry in sym_list:
            if entry["title"] not in seen_titles:
                seen_titles.add(entry["title"])
                entries.append(entry)
    return entries


def fetch_live_yahoo_news(
    symbols: Sequence[str],
    max_per_symbol: int = 2,
) -> list[dict[str, str]]:
    """Best-effort fetch of public headlines via `yfinance.Ticker.news`."""
    entries = _extract_yahoo_news_entries(symbols, max_per_symbol=max_per_symbol)
    return [{"tag": f"{e['symbol']} NEWS", "headline": e["title"]} for e in entries]


def fetch_live_yahoo_news_articles(
    symbols: Sequence[str],
    as_of: datetime,
    max_per_symbol: int = 3,
) -> dict[str, list[NewsArticleItem]]:
    """Fetch Yahoo headlines normalized as timestamp-verified `NewsArticleItem` lists."""
    cutoff = as_of if as_of.tzinfo is not None else as_of.replace(tzinfo=timezone.utc)
    entries = _extract_yahoo_news_entries(symbols, max_per_symbol=max_per_symbol, as_of=cutoff)
    by_symbol: dict[str, list[NewsArticleItem]] = {}
    for entry in entries:
        sym = entry["symbol"]
        digest = hashlib.sha1(
            f"{sym}|{entry['title']}|{entry['published_at'].isoformat()}".encode("utf-8")
        ).hexdigest()[:16]
        by_symbol.setdefault(sym, []).append(
            NewsArticleItem(
                article_id=f"yf-{digest}",
                symbol=sym,
                published_at=entry["published_at"],
                source=entry["source"],
                headline=entry["title"],
                article_text=entry["summary"],
                url=entry["url"],
                is_test_fixture=False,
            )
        )
    return by_symbol


def analyze_single_ticker_snapshot(
    symbol: str,
    market_data_service: Optional[MarketDataService] = None,
    as_of: Optional[datetime] = None,
    lookback_days: int = 120,
) -> SingleTickerSnapshot:
    """Load validated OHLCV + SMAs and compute deterministic Technical Agent verdict."""
    service = market_data_service or MarketDataService()
    cutoff = as_of or datetime.now(timezone.utc)
    if cutoff.tzinfo is None:
        cutoff = cutoff.replace(tzinfo=timezone.utc)
    end_dt = cutoff.date()
    start_dt = end_dt - timedelta(days=lookback_days)

    hist = service.get_historical_data(
        symbol=symbol,
        start_date=start_dt,
        end_date=end_dt,
        as_of=cutoff,
    )
    tech_report: TechnicalAnalysisReport = TechnicalAgent().analyze(
        TechnicalAnalysisInput(
            symbol=hist.summary.symbol,
            ohlcv_dataframe=hist.dataframe,
            source_name=hist.provenance.source,
            as_of=cutoff,
        )
    )
    vf = tech_report.verified_features
    df = hist.dataframe.copy()

    records: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        records.append(
            {
                "timestamp": pd.Timestamp(row["timestamp"]).strftime("%Y-%m-%d"),
                "close": float(row["close"]),
                "sma_5": None if pd.isna(row.get("sma_5")) else float(row["sma_5"]),
                "sma_20": None if pd.isna(row.get("sma_20")) else float(row["sma_20"]),
                "volume": float(row["volume"]),
            }
        )

    return SingleTickerSnapshot(
        symbol=hist.summary.symbol,
        as_of_date=pd.Timestamp(vf.last_bar_timestamp).date(),
        source=hist.provenance.source,
        from_cache=hist.provenance.from_cache,
        observation_count=vf.observation_count,
        latest_close=vf.latest_close,
        sma_5=None if pd.isna(df["sma_5"].iloc[-1]) else float(df["sma_5"].iloc[-1]),
        sma_20=None if pd.isna(df["sma_20"].iloc[-1]) else float(df["sma_20"].iloc[-1]),
        rsi_14=vf.rsi,
        macd_line=vf.macd_line,
        annualized_volatility=vf.rolling_volatility_annualized,
        deterministic_signal=vf.deterministic_signal,
        deterministic_score=vf.deterministic_score,
        trend_summary=tech_report.explanation.trend_summary,
        momentum_summary=tech_report.explanation.momentum_and_oscillator_summary,
        chart_records=records,
    )


class _InRunCachedMacroProvider(MacroDataProvider):
    """Deduplicates repeated FRED observations calls across multi-step backtest sweeps."""

    def __init__(self, inner: MacroDataProvider) -> None:
        self._inner = inner
        self._cache: dict[tuple[str, date, date], list[MacroObservation]] = {}

    @property
    def provider_name(self) -> str:
        return self._inner.provider_name

    def fetch_series_observations(
        self,
        series_id: str,
        start_date: date,
        end_date: date,
        as_of: datetime,
    ) -> list[MacroObservation]:
        key = (series_id.strip().upper(), start_date, end_date)
        if key not in self._cache:
            self._cache[key] = self._inner.fetch_series_observations(
                series_id=series_id,
                start_date=start_date,
                end_date=end_date,
                as_of=as_of,
            )
        cutoff = as_of if as_of.tzinfo is not None else as_of.replace(tzinfo=timezone.utc)
        return [obs for obs in self._cache[key] if obs.available_at <= cutoff]


class _InRunCachedSentimentModel(FinancialSentimentModel):
    """Caches FinBERT scores across identical headlines within a single simulation run."""

    def __init__(self, inner: FinancialSentimentModel) -> None:
        self._inner = inner
        self._cache: dict[tuple[str, ...], list[SentimentScoreDistribution]] = {}

    @property
    def model_name(self) -> str:
        return self._inner.model_name

    def score_texts(self, texts: list[str]) -> list[SentimentScoreDistribution]:
        key = tuple(texts)
        if key not in self._cache:
            self._cache[key] = self._inner.score_texts(texts)
        return list(self._cache[key])


def execute_live_ticker_simulation(
    symbols: Sequence[str],
    market_data_service: Optional[MarketDataService] = None,
    as_of: Optional[datetime] = None,
    lookback_days: int = 120,
    initial_capital: float = 1_000_000.0,
    max_position_weight: float = 0.35,
    max_sector_weight: float = 0.60,
    min_cash_weight: float = 0.10,
    max_daily_var: float = 0.025,
    max_daily_cvar: float = 0.035,
    max_drawdown_limit: float = 0.15,
    transaction_cost_bps: float = 10.0,
    slippage_bps: float = 5.0,
    enabled_agents: Optional[set[AgentNodeName]] = None,
    llm_provider: Optional[LLMProvider] = None,
    sentiment_model: Optional[FinancialSentimentModel] = None,
    macro_provider: Optional[MacroDataProvider] = None,
    sentiment_articles_by_symbol: Optional[dict[str, list[NewsArticleItem]]] = None,
    include_live_news: bool = False,
    include_live_macro: bool = False,
    persist_cycle: bool = False,
) -> dict[str, Any]:
    """Run the multi-agent workflow, Risk Gate, and backtest on live market tickers."""
    clean_symbols = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
    if not clean_symbols:
        raise ValueError("Provide at least one ticker symbol for live simulation.")

    service = market_data_service or MarketDataService()
    cutoff = as_of or datetime.now(timezone.utc)
    if cutoff.tzinfo is None:
        cutoff = cutoff.replace(tzinfo=timezone.utc)

    end_dt = cutoff.date()
    start_dt = end_dt - timedelta(days=lookback_days)

    loaded_dfs: dict[str, pd.DataFrame] = {}
    sources_map: dict[str, str] = {}
    failed_symbols: dict[str, str] = {}

    def _fetch_hist(sym: str) -> tuple[str, Any, Optional[Exception]]:
        try:
            hist = service.get_historical_data(
                symbol=sym,
                start_date=start_dt,
                end_date=end_dt,
                as_of=cutoff,
            )
            return sym, hist, None
        except Exception as exc:
            return sym, None, exc

    fetch_workers = min(len(clean_symbols), 6)
    with ThreadPoolExecutor(max_workers=fetch_workers + (1 if include_live_news else 0)) as pool:
        hist_futures = [pool.submit(_fetch_hist, sym) for sym in clean_symbols]
        news_future = (
            pool.submit(
                fetch_live_yahoo_news_articles,
                clean_symbols,
                cutoff,
                3,
            )
            if (include_live_news and sentiment_articles_by_symbol is None)
            else None
        )
        for sym, hist, exc in (f.result() for f in hist_futures):
            if exc is not None or hist is None:
                failed_symbols[sym] = str(exc)
            else:
                loaded_dfs[sym] = hist.dataframe
                sources_map[sym] = hist.provenance.source
        prefetched_news = news_future.result() if news_future is not None else {}

    if not loaded_dfs:
        reasons = "; ".join(f"{k}: {v}" for k, v in failed_symbols.items())
        raise ValueError(f"No live market data could be loaded ({reasons}).")

    valid_symbols = list(loaded_dfs.keys())
    active_agents: set[AgentNodeName] = enabled_agents or {
        "technical",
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
    cfg = get_settings()
    resolved_llm = llm_provider or create_llm_provider(cfg)
    raw_sentiment_model = sentiment_model or FinBERTSentimentModel(
        local_files_only=bool(getattr(cfg, "FINBERT_LOCAL_ONLY", True))
    )
    resolved_sentiment_model = _InRunCachedSentimentModel(raw_sentiment_model)

    raw_macro_provider: Optional[MacroDataProvider] = macro_provider
    if raw_macro_provider is None and include_live_macro and cfg.FRED_API_KEY:
        try:
            raw_macro_provider = FREDHttpDataProvider(api_key=cfg.FRED_API_KEY)
        except MacroDataError as exc:
            logger.warning("Unable to initialize FRED provider: %s", exc)
            raw_macro_provider = None
    resolved_macro_provider: Optional[MacroDataProvider] = (
        _InRunCachedMacroProvider(raw_macro_provider)
        if raw_macro_provider is not None
        else None
    )

    orchestrator = build_configured_orchestrator(
        llm_provider=resolved_llm,
        sentiment_model=resolved_sentiment_model,
        macro_provider=resolved_macro_provider,
        risk_limits=risk_limits,
    )
    # Keep 76 interactive backtest/ablation/sensitivity sweep iterations snappy by
    # avoiding redundant cloud LLM HTTP calls across historical grid cells.
    backtest_orchestrator = (
        build_configured_orchestrator(
            llm_provider=UnconfiguredLLMProvider(),
            sentiment_model=resolved_sentiment_model,
            macro_provider=resolved_macro_provider,
            risk_limits=risk_limits,
        )
        if isinstance(resolved_llm, OpenAICompatibleLLMProvider)
        else orchestrator
    )

    if sentiment_articles_by_symbol is not None:
        news_articles_map = sentiment_articles_by_symbol
    elif include_live_news:
        news_articles_map = {s: prefetched_news[s] for s in valid_symbols if s in prefetched_news}
    else:
        news_articles_map = {}

    def _build_step_input(step_as_of: datetime) -> tuple[OrchestrationInput, dict[str, float]]:
        tech_inputs: dict[str, TechnicalAnalysisInput] = {}
        sent_inputs: dict[str, SentimentAnalysisInput] = {}
        step_prices: dict[str, float] = {}
        ret_series: dict[str, pd.Series] = {}
        sectors: dict[str, str] = {}
        step_cutoff = (
            step_as_of if step_as_of.tzinfo is not None else step_as_of.replace(tzinfo=timezone.utc)
        )

        for sym in valid_symbols:
            df_full = loaded_dfs[sym]
            df_slice = df_full[df_full["timestamp"] <= step_as_of].copy()
            if df_slice.empty:
                df_slice = df_full.iloc[:1].copy()
            tech_inputs[sym] = TechnicalAnalysisInput(
                symbol=sym,
                ohlcv_dataframe=df_slice,
                source_name=sources_map[sym],
                as_of=step_as_of,
            )
            step_prices[sym] = float(df_slice["close"].iloc[-1])
            s_ret = df_slice.set_index("timestamp")["daily_return"].dropna()
            ret_series[sym] = s_ret
            sectors[sym] = f"ASSET_{sym}"

            sym_articles = [
                art for art in news_articles_map.get(sym, []) if art.published_at <= step_cutoff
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
        if resolved_macro_provider is not None and (
            include_live_macro or macro_provider is not None
        ):
            macro_in = MacroAnalysisInput(
                as_of=step_cutoff,
                start_date=(step_cutoff - timedelta(days=365)).date(),
                end_date=step_cutoff.date(),
                series_ids=["FEDFUNDS", "CPIAUCSL", "GDPC1", "UNRATE"],
            )

        step_agents: set[AgentNodeName] = set(active_agents)
        if sent_inputs and (enabled_agents is None or "sentiment" in enabled_agents):
            step_agents.add("sentiment")
        if macro_in is not None and (enabled_agents is None or "macro" in enabled_agents):
            step_agents.add("macro")

        orch_in = OrchestrationInput(
            as_of=step_as_of,
            symbols=valid_symbols,
            sectors=sectors,
            technical_inputs=tech_inputs,
            sentiment_inputs=sent_inputs,
            macro_input=macro_in,
            asset_returns_df=returns_df,
            constraints=constraints,
            enabled_agents=step_agents,
        )
        return orch_in, step_prices

    orch_input, latest_prices = _build_step_input(cutoff)
    result: OrchestrationResult = orchestrator.run_cycle(orch_input)
    engine = PaperTradingEngine(
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )
    orders, snapshot = engine.rebalance_to_weights(
        target_weights=result.final_proposal.target_weights,
        prices=latest_prices,
        timestamp=cutoff,
        decision_id=result.decision_id,
    )
    view_model = build_dashboard_view_model(
        result=result,
        snapshot=snapshot,
        recent_orders=orders,
        default_capital=initial_capital,
    )

    # Build 4 historical walk-forward rebalance steps over the fetched window
    steps: list[BacktestStepInput] = []
    for step_idx in range(4):
        offset_days = 7 * (3 - step_idx)
        step_ts = cutoff - timedelta(days=offset_days)
        step_in, step_px = _build_step_input(step_ts)
        steps.append(
            BacktestStepInput(
                orchestration_input=step_in,
                execution_prices=step_px,
            )
        )

    backtester = WalkForwardBacktester(
        orchestrator=backtest_orchestrator,
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )
    finagent_bt: BacktestPerformanceMetrics = backtester.run_orchestrated_strategy(
        steps, strategy_name="FinAgent Live Technical + Risk"
    )
    eqw_bt: BacktestPerformanceMetrics = backtester.run_equal_weight_benchmark(
        steps, min_cash_weight=min_cash_weight
    )
    bnh_bt: BacktestPerformanceMetrics = backtester.run_buy_and_hold_benchmark(
        steps, min_cash_weight=min_cash_weight
    )
    ablation_report: AblationStudyReport = run_ablation_study(
        steps=steps,
        orchestrator=backtest_orchestrator,
        initial_capital=initial_capital,
        transaction_cost_bps=transaction_cost_bps,
        slippage_bps=slippage_bps,
    )
    sensitivity_report: SensitivityAnalysisReport = run_sensitivity_analysis(
        steps=steps,
        transaction_cost_bps_grid=[0.0, 10.0, 25.0, 50.0],
        max_position_weight_grid=[0.25, 0.35, 0.50],
        orchestrator=backtest_orchestrator,
        initial_capital=initial_capital,
        slippage_bps=slippage_bps,
    )

    persisted_store_backend: Optional[str] = None
    if persist_cycle:
        try:
            store = create_portfolio_store(settings=cfg, ping_timeout_ms=300)
            store.save_decision(result)
            store.save_orders(orders)
            store.save_snapshot(snapshot)
            persisted_store_backend = (
                "mongodb" if "Mongo" in store.__class__.__name__ else "memory"
            )
        except Exception as exc:
            logger.warning("Failed to persist live simulation cycle: %s", exc)

    sentiment_news_count = sum(len(items) for items in news_articles_map.values())
    macro_live_used = bool(
        resolved_macro_provider is not None
        and (include_live_macro or macro_provider is not None)
        and (enabled_agents is None or "macro" in enabled_agents)
    )

    return {
        "data_mode": "live",
        "loaded_symbols": valid_symbols,
        "failed_symbols": failed_symbols,
        "sources_map": sources_map,
        "orchestration_result": result,
        "portfolio_snapshot": snapshot,
        "orders": orders,
        "view_model": view_model,
        "finagent_backtest": finagent_bt,
        "equal_weight_backtest": eqw_bt,
        "buy_and_hold_backtest": bnh_bt,
        "ablation_report": ablation_report,
        "sensitivity_report": sensitivity_report,
        "llm_provider_name": resolved_llm.provider_name,
        "sentiment_news_count": sentiment_news_count,
        "macro_live_used": macro_live_used,
        "persisted_store_backend": persisted_store_backend,
    }
