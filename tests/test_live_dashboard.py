"""Offline unit tests for Milestone 1 live dashboard adapters and simulations.

Uses clearly labelled synthetic test-fixture providers with zero network calls.
"""

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from finagent.dashboard.app import build_dashboard_ticker_feed, execute_dashboard_simulation
from finagent.dashboard.live_feed import (
    analyze_single_ticker_snapshot,
    execute_live_ticker_simulation,
    fetch_live_fx_rate,
    fetch_live_ticker_quotes,
)
from finagent.data.providers.base import EmptyMarketDataError, MarketDataProvider
from finagent.data.service import MarketDataService
from finagent.portfolio.position_compare import DEFAULT_USD_INR_RATE


class _FixtureLiveMarketProvider(MarketDataProvider):
    """TEST FIXTURE market provider returning deterministic multi-bar OHLCV data."""

    def __init__(self, fail_symbols: set[str] | None = None) -> None:
        self._fail_symbols = {s.upper() for s in (fail_symbols or set())}

    @property
    def provider_name(self) -> str:
        return "test_fixture_live_provider"

    def fetch_ohlcv(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:
        sym = symbol.strip().upper()
        if sym in self._fail_symbols:
            raise EmptyMarketDataError(f"Test fixture failure for {sym}")

        if sym == "INR=X":
            dates = pd.date_range(start=start_date, end=end_date, freq="B", tz="UTC")
            if dates.empty:
                dates = pd.DatetimeIndex([pd.Timestamp(end_date, tz="UTC")])
            return pd.DataFrame(
                {
                    "timestamp": dates,
                    "symbol": sym,
                    "open": 85.25,
                    "high": 85.40,
                    "low": 85.10,
                    "close": 85.50,
                    "volume": 0.0,
                }
            )

        dates = pd.date_range(start=start_date, end=end_date, freq="B", tz="UTC")
        n = len(dates)
        idx = np.arange(n, dtype=float)

        base = 24000.0 if sym in {"^NSEI", "^BSESN"} or sym.endswith(".NS") else 100.0
        drift = 0.8 if "BEAR" not in sym else -0.4
        close = base + drift * idx + 1.5 * np.sin(idx * 0.4)
        open_px = close * 0.997
        high = np.maximum(open_px, close) * 1.006
        low = np.minimum(open_px, close) * 0.994

        return pd.DataFrame(
            {
                "timestamp": dates,
                "symbol": sym,
                "open": np.round(open_px, 4),
                "high": np.round(high, 4),
                "low": np.round(low, 4),
                "close": np.round(close, 4),
                "volume": 1_000_000.0 + 10_000.0 * idx,
            }
        )


def test_fetch_live_ticker_quotes_handles_partial_failure() -> None:
    provider = _FixtureLiveMarketProvider(fail_symbols={"^DJI"})
    quotes = fetch_live_ticker_quotes(
        provider=provider,
        benchmarks=[("S&P 500", "^GSPC"), ("DOW JONES", "^DJI"), ("NIFTY 50", "^NSEI")],
        as_of_date=date(2025, 3, 14),
        lookback_days=14,
    )
    syms = [q.symbol for q in quotes]
    assert syms == ["^GSPC", "^NSEI"]
    assert quotes[0].native_currency == "USD"
    assert quotes[1].native_currency == "INR"
    assert quotes[0].prev_close is not None
    expected_chg = quotes[0].close_price / quotes[0].prev_close - 1.0
    assert quotes[0].change_pct == pytest.approx(expected_chg)


def test_fetch_live_fx_rate_and_fallback() -> None:
    fx_live = fetch_live_fx_rate(
        provider=_FixtureLiveMarketProvider(),
        as_of_date=date(2025, 3, 14),
    )
    assert fx_live.is_live is True
    assert fx_live.rate == pytest.approx(85.50)

    fx_fallback = fetch_live_fx_rate(
        provider=_FixtureLiveMarketProvider(fail_symbols={"INR=X"}),
        as_of_date=date(2025, 3, 14),
    )
    assert fx_fallback.is_live is False
    assert fx_fallback.rate == pytest.approx(DEFAULT_USD_INR_RATE)


def test_analyze_single_ticker_snapshot_returns_chart_and_signal() -> None:
    service = MarketDataService(provider=_FixtureLiveMarketProvider(), use_cache=False)
    as_of = datetime(2025, 3, 14, 23, 59, tzinfo=timezone.utc)
    snap = analyze_single_ticker_snapshot(
        symbol="SYNTH_AAPL",
        market_data_service=service,
        as_of=as_of,
        lookback_days=120,
    )
    assert snap.symbol == "SYNTH_AAPL"
    assert snap.observation_count >= 60
    assert snap.sma_5 is not None and snap.sma_20 is not None
    assert snap.deterministic_signal in {"BULLISH", "BEARISH", "NEUTRAL"}
    assert len(snap.chart_records) == snap.observation_count
    assert snap.as_of_date <= as_of.date()


def test_execute_live_ticker_simulation_end_to_end() -> None:
    service = MarketDataService(
        provider=_FixtureLiveMarketProvider(fail_symbols={"BAD_TICKER"}),
        use_cache=False,
    )
    as_of = datetime(2025, 3, 14, 23, 59, tzinfo=timezone.utc)
    sim = execute_live_ticker_simulation(
        symbols=["SYNTH_AAPL", "BAD_TICKER", "SYNTH_MSFT"],
        market_data_service=service,
        as_of=as_of,
        lookback_days=120,
        initial_capital=500_000.0,
    )
    assert sim["data_mode"] == "live"
    assert sim["loaded_symbols"] == ["SYNTH_AAPL", "SYNTH_MSFT"]
    assert "BAD_TICKER" in sim["failed_symbols"]
    assert sim["finagent_backtest"].steps_evaluated == 4
    assert "full_finagent" in sim["ablation_report"].variants
    assert len(sim["sensitivity_report"].points) == 12
    vm = sim["view_model"]
    assert [r.symbol for r in vm.debate_rows] == ["SYNTH_AAPL", "SYNTH_MSFT"]


def test_build_dashboard_ticker_feed_uses_live_quotes_and_news() -> None:
    sim = execute_dashboard_simulation()
    quotes = fetch_live_ticker_quotes(
        provider=_FixtureLiveMarketProvider(),
        benchmarks=[("S&P 500", "^GSPC"), ("NIFTY 50", "^NSEI")],
        as_of_date=date(2025, 3, 14),
    )
    live_news = [{"tag": "AAPL NEWS", "headline": "Test fixture live headline"}]

    mkt_usd, news_usd = build_dashboard_ticker_feed(
        sim, is_inr=False, fx_rate=85.0, live_quotes=quotes, live_news=live_news
    )
    assert any(m["symbol"] == "^GSPC" and "[DEMO]" not in m["name"] for m in mkt_usd)
    assert news_usd[0]["headline"] == "Test fixture live headline"

    mkt_inr, _ = build_dashboard_ticker_feed(
        sim, is_inr=True, fx_rate=85.0, live_quotes=quotes, live_news=live_news
    )
    assert all(m["price"].startswith("₹") for m in mkt_inr)


def test_in_run_macro_and_sentiment_caches_preserve_as_of_and_deduplicate() -> None:
    from finagent.agents.sentiment_model import DeterministicTestFinBERTModel
    from finagent.dashboard.live_feed import (
        _InRunCachedMacroProvider,
        _InRunCachedSentimentModel,
    )
    from finagent.data.fred import MacroDataProvider, MacroObservation

    class _CountingMacro(MacroDataProvider):
        def __init__(self) -> None:
            self.calls = 0

        @property
        def provider_name(self) -> str:
            return "counting_macro"

        def fetch_series_observations(
            self,
            series_id: str,
            start_date: date,
            end_date: date,
            as_of: datetime,
        ) -> list[MacroObservation]:
            self.calls += 1
            return [
                MacroObservation(
                    series_id=series_id,
                    observation_date=date(2025, 2, 1),
                    available_at=datetime(2025, 2, 5, tzinfo=timezone.utc),
                    value=5.0,
                    frequency="monthly",
                    source="FIXTURE",
                    is_test_fixture=True,
                ),
                MacroObservation(
                    series_id=series_id,
                    observation_date=date(2025, 3, 1),
                    available_at=datetime(2025, 3, 10, tzinfo=timezone.utc),
                    value=4.75,
                    frequency="monthly",
                    source="FIXTURE",
                    is_test_fixture=True,
                ),
            ]

    inner_macro = _CountingMacro()
    cached_macro = _InRunCachedMacroProvider(inner_macro)
    res_feb = cached_macro.fetch_series_observations(
        "FEDFUNDS", date(2024, 3, 1), date(2025, 3, 15), datetime(2025, 2, 20, tzinfo=timezone.utc)
    )
    res_mar = cached_macro.fetch_series_observations(
        "FEDFUNDS", date(2024, 3, 1), date(2025, 3, 15), datetime(2025, 3, 15, tzinfo=timezone.utc)
    )
    assert inner_macro.calls == 1
    assert len(res_feb) == 1
    assert len(res_mar) == 2

    base_model = DeterministicTestFinBERTModel()
    score_calls = 0
    orig_score = base_model.score_texts

    def _counting_score(texts: list[str]):
        nonlocal score_calls
        score_calls += 1
        return orig_score(texts)

    base_model.score_texts = _counting_score  # type: ignore[method-assign]
    cached_sent = _InRunCachedSentimentModel(base_model)
    first = cached_sent.score_texts(["Strong quarterly earnings growth"])
    second = cached_sent.score_texts(["Strong quarterly earnings growth"])
    assert score_calls == 1
    assert first == second
