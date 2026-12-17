"""Unit tests for the historical OHLCV market-data module."""

from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from finagent.data import (
    CSVMarketDataProvider,
    EmptyMarketDataError,
    LocalMarketDataCache,
    MarketDataProvider,
    MarketDataProviderError,
    MarketDataRateLimitError,
    MarketDataService,
    MarketDataValidationError,
    YahooFinanceProvider,
    calculate_daily_returns,
    calculate_log_returns,
    calculate_period_volatility,
    calculate_rolling_volatility,
    calculate_simple_moving_average,
    validate_ohlcv_dataframe,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "synthetic_offline_ohlcv.csv"


def _make_valid_df() -> pd.DataFrame:
    """Create a small valid synthetic OHLCV DataFrame for unit tests."""
    return pd.DataFrame(
        {
            "timestamp": [
                "2025-01-02T00:00:00Z",
                "2025-01-03T00:00:00Z",
                "2025-01-06T00:00:00Z",
                "2025-01-07T00:00:00Z",
            ],
            "open": [100.0, 102.0, 101.0, 105.0],
            "high": [103.0, 104.0, 103.0, 108.0],
            "low": [99.0, 101.0, 100.0, 104.0],
            "close": [100.0, 102.0, 101.0, 105.0],
            "volume": [1000, 1200, 950, 1500],
        }
    )


# ---------------------------------------------------------------------------
# 1. Data Validation Tests (Timestamps, Missing Values, Duplicates, Numerics)
# ---------------------------------------------------------------------------


def test_validate_ohlcv_valid_dataframe() -> None:
    """Verify valid OHLCV DataFrame passes validation and normalizes UTC timestamps."""
    df = _make_valid_df()
    report = validate_ohlcv_dataframe(df)

    assert len(report.dataframe) == 4
    assert report.duplicates_removed == 0
    assert report.rows_filtered_by_as_of == 0
    assert str(report.dataframe["timestamp"].dtype) == "datetime64[us, UTC]" or str(
        report.dataframe["timestamp"].dtype
    ).endswith("UTC]")


def test_validate_ohlcv_deduplicates_and_sorts_timestamps() -> None:
    """Verify duplicate timestamps are removed and unsorted rows are ordered chronologically."""
    df = pd.DataFrame(
        {
            "timestamp": [
                "2025-01-06T00:00:00Z",
                "2025-01-02T00:00:00Z",
                "2025-01-02T00:00:00Z",  # duplicate timestamp
                "2025-01-03T00:00:00Z",
            ],
            "open": [101.0, 100.0, 999.0, 102.0],
            "high": [103.0, 103.0, 999.0, 104.0],
            "low": [100.0, 99.0, 999.0, 101.0],
            "close": [101.0, 100.0, 999.0, 102.0],
            "volume": [950, 1000, 999, 1200],
        }
    )
    report = validate_ohlcv_dataframe(df)

    assert report.duplicates_removed == 1
    assert len(report.dataframe) == 3
    assert list(report.dataframe["close"]) == [100.0, 102.0, 101.0]


def test_validate_ohlcv_rejects_missing_values() -> None:
    """Verify missing (NaN) values in numeric or timestamp columns raise an error."""
    df = _make_valid_df()
    df.loc[1, "close"] = np.nan

    with pytest.raises(MarketDataValidationError, match="missing"):
        validate_ohlcv_dataframe(df)


def test_validate_ohlcv_rejects_non_numeric_values() -> None:
    """Verify non-numeric strings in price/volume columns raise MarketDataValidationError."""
    df = _make_valid_df()
    df["close"] = ["100.0", "invalid_price", "101.0", "105.0"]

    with pytest.raises(MarketDataValidationError, match="non-numeric"):
        validate_ohlcv_dataframe(df)


def test_validate_ohlcv_rejects_non_positive_prices_and_invalid_bounds() -> None:
    """Verify negative/zero prices and high < low violations are rejected."""
    df_neg = _make_valid_df()
    df_neg.loc[0, "low"] = -5.0
    with pytest.raises(MarketDataValidationError, match="strictly positive"):
        validate_ohlcv_dataframe(df_neg)

    df_bounds = _make_valid_df()
    df_bounds.loc[0, "high"] = 95.0  # less than low (99.0) and open/close (100.0)
    with pytest.raises(MarketDataValidationError, match="Invalid OHLC bar"):
        validate_ohlcv_dataframe(df_bounds)


# ---------------------------------------------------------------------------
# 2. Temporal Integrity / Zero Look-Ahead Bias Tests
# ---------------------------------------------------------------------------


def test_point_in_time_cutoff_prevents_lookahead_bias() -> None:
    """Verify bars after simulated decision time `as_of` are strictly excluded."""
    df = _make_valid_df()
    # Simulated decision time: 2025-01-03 UTC -> 2025-01-06 and 2025-01-07 must not leak
    report = validate_ohlcv_dataframe(df, as_of=date(2025, 1, 3))

    assert len(report.dataframe) == 2
    assert report.rows_filtered_by_as_of == 2
    max_ts = report.dataframe["timestamp"].max()
    assert max_ts <= pd.Timestamp("2025-01-03T23:59:59.999999Z")


def test_point_in_time_raises_when_all_data_is_in_future() -> None:
    """Verify an error is raised if `as_of` precedes all available bars."""
    df = _make_valid_df()
    with pytest.raises(MarketDataValidationError, match="No market data observations"):
        validate_ohlcv_dataframe(df, as_of="2024-12-31T23:59:59Z")


# ---------------------------------------------------------------------------
# 3. Deterministic Return, Volatility & Moving Average Calculation Tests
# ---------------------------------------------------------------------------


def test_daily_and_log_returns_exact_values() -> None:
    """Verify daily simple and log returns match exact arithmetic values."""
    prices = pd.Series([100.0, 102.0, 102.0, 112.2])
    daily_ret = calculate_daily_returns(prices)
    log_ret = calculate_log_returns(prices)

    assert np.isnan(daily_ret.iloc[0])
    np.testing.assert_allclose(
        daily_ret.iloc[1:].to_numpy(),
        np.array([0.02, 0.0, 0.10]),
        rtol=1e-12,
    )

    assert np.isnan(log_ret.iloc[0])
    np.testing.assert_allclose(
        log_ret.iloc[1:].to_numpy(),
        np.log(np.array([1.02, 1.0, 1.10])),
        rtol=1e-12,
    )


def test_volatility_calculations_exact_values() -> None:
    """Verify sample daily, annualized, and rolling volatility against NumPy reference."""
    returns = pd.Series([np.nan, 0.01, -0.01, 0.02, -0.02, 0.00])
    clean = np.array([0.01, -0.01, 0.02, -0.02, 0.00])
    expected_daily_vol = float(np.std(clean, ddof=1))
    expected_ann_vol = expected_daily_vol * float(np.sqrt(252))

    daily_vol = calculate_period_volatility(returns, annualize=False)
    ann_vol = calculate_period_volatility(returns, annualize=True, trading_days=252)

    assert daily_vol is not None
    assert ann_vol is not None
    assert np.isclose(daily_vol, expected_daily_vol, rtol=1e-12)
    assert np.isclose(ann_vol, expected_ann_vol, rtol=1e-12)

    rolling = calculate_rolling_volatility(returns, window=3, annualize=False)
    expected_first_window = float(np.std([0.01, -0.01, 0.02], ddof=1))
    assert np.isnan(rolling.iloc[0])
    assert np.isnan(rolling.iloc[1])
    assert np.isnan(rolling.iloc[2])
    assert np.isclose(rolling.iloc[3], expected_first_window, rtol=1e-12)


def test_simple_moving_average_exact_values() -> None:
    """Verify Simple Moving Average (SMA) exact arithmetic and window validation."""
    prices = pd.Series([100.0, 102.0, 104.0, 106.0, 108.0])
    sma_3 = calculate_simple_moving_average(prices, window=3)

    assert np.isnan(sma_3.iloc[0])
    assert np.isnan(sma_3.iloc[1])
    np.testing.assert_allclose(
        sma_3.iloc[2:].to_numpy(),
        np.array([102.0, 104.0, 106.0]),
        rtol=1e-12,
    )

    with pytest.raises(ValueError, match="window must be >= 1"):
        calculate_simple_moving_average(prices, window=0)


# ---------------------------------------------------------------------------
# 4. Empty Provider Responses & Provider Failures (Offline Mocked Tests)
# ---------------------------------------------------------------------------


def test_provider_empty_response_raises_empty_market_data_error() -> None:
    """Verify empty provider responses raise EmptyMarketDataError."""
    provider = YahooFinanceProvider()
    with patch("finagent.data.providers.yahoo.yf.Ticker") as mock_ticker_cls:
        mock_instance = MagicMock()
        mock_instance.history.return_value = pd.DataFrame()
        mock_ticker_cls.return_value = mock_instance

        with pytest.raises(EmptyMarketDataError, match="No OHLCV data returned"):
            provider.fetch_ohlcv("AAPL", date(2025, 1, 2), date(2025, 1, 10))


def test_provider_network_and_rate_limit_failures() -> None:
    """Verify network errors and HTTP 429 rate-limit failures raise typed provider errors."""
    provider = YahooFinanceProvider()

    with patch("finagent.data.providers.yahoo.yf.Ticker") as mock_ticker_cls:
        mock_instance = MagicMock()
        mock_instance.history.side_effect = RuntimeError("HTTP 429 Too Many Requests: rate limit")
        mock_ticker_cls.return_value = mock_instance

        with pytest.raises(MarketDataRateLimitError, match="Rate limit exceeded"):
            provider.fetch_ohlcv("AAPL", date(2025, 1, 2), date(2025, 1, 10))

    with patch("finagent.data.providers.yahoo.yf.Ticker") as mock_ticker_cls:
        mock_instance = MagicMock()
        mock_instance.history.side_effect = ConnectionError("DNS lookup failed")
        mock_ticker_cls.return_value = mock_instance

        with pytest.raises(MarketDataProviderError, match="Network or provider error"):
            provider.fetch_ohlcv("AAPL", date(2025, 1, 2), date(2025, 1, 10))


# ---------------------------------------------------------------------------
# 5. Offline Fixture, Caching, and Provenance Integration Tests
# ---------------------------------------------------------------------------


def test_service_loads_offline_fixture_and_enforces_as_of(tmp_path: Path) -> None:
    """Verify MarketDataService loads synthetic offline CSV, caches it, and enforces as_of."""
    provider = CSVMarketDataProvider(
        csv_path=FIXTURE_PATH,
        source_label="offline_synthetic_csv_fixture",
    )
    cache = LocalMarketDataCache(cache_dir=tmp_path / "cache")
    service = MarketDataService(
        provider=provider,
        cache=cache,
        use_cache=True,
        volatility_window=3,
        sma_windows=(3, 5),
    )

    # First load with decision time cutoff on 2025-01-09 (should include 6 of the 10 rows)
    result_1 = service.get_historical_data(
        symbol="SYNTH_TEST",
        start_date=date(2025, 1, 2),
        end_date=date(2025, 1, 15),
        as_of=datetime(2025, 1, 9, 23, 59, 59, tzinfo=timezone.utc),
    )

    assert result_1.provenance.source == "offline_synthetic_csv_fixture"
    assert result_1.provenance.from_cache is False
    assert result_1.provenance.row_count == 6
    assert result_1.provenance.rows_filtered_by_as_of == 4
    assert result_1.dataframe["timestamp"].max() == pd.Timestamp("2025-01-09T00:00:00Z")
    assert list(result_1.dataframe["symbol"].unique()) == ["SYNTH_TEST"]
    assert "daily_return" in result_1.dataframe.columns
    assert "rolling_volatility" in result_1.dataframe.columns
    assert "sma_3" in result_1.dataframe.columns
    assert "sma_5" in result_1.dataframe.columns
    assert np.isclose(result_1.summary.cumulative_return or 0.0, 0.1025, rtol=1e-9)

    # Second load for full range should be served from local cache
    result_2 = service.get_historical_data(
        symbol="SYNTH_TEST",
        start_date=date(2025, 1, 2),
        end_date=date(2025, 1, 15),
    )
    assert result_2.provenance.from_cache is True
    assert result_2.provenance.row_count == 10
    assert result_2.provenance.rows_filtered_by_as_of == 0
    assert np.isclose(result_2.summary.cumulative_return or 0.0, 0.20, rtol=1e-9)


def test_cache_prevents_duplicate_provider_requests(tmp_path: Path) -> None:
    """Verify that a cached query does not call provider.fetch_ohlcv a second time."""
    mock_provider = MagicMock(spec=MarketDataProvider)
    mock_provider.provider_name = "mock_provider"
    mock_provider.fetch_ohlcv.return_value = _make_valid_df()

    cache = LocalMarketDataCache(cache_dir=tmp_path / "cache")
    service = MarketDataService(provider=mock_provider, cache=cache, use_cache=True)

    first = service.get_historical_data("TEST", date(2025, 1, 2), date(2025, 1, 7))
    second = service.get_historical_data("TEST", date(2025, 1, 2), date(2025, 1, 7))

    assert mock_provider.fetch_ohlcv.call_count == 1
    assert first.provenance.from_cache is False
    assert second.provenance.from_cache is True
