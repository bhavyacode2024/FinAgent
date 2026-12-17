"""Unit tests for the FinAgent Technical Agent and deterministic technical indicators."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import ValidationError
import pytest

from finagent.agents import (
    CallableMockLLMProvider,
    TechnicalAgent,
    TechnicalAnalysisInput,
    TechnicalIndicatorParams,
    calculate_ema,
    calculate_macd,
    calculate_momentum,
    calculate_rsi,
    calculate_sma,
    compute_technical_features,
)
from finagent.data import (
    CSVMarketDataProvider,
    LocalMarketDataCache,
    MarketDataService,
    MarketDataValidationError,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "synthetic_offline_ohlcv.csv"


def _make_synthetic_ohlcv_series(num_days: int = 40, trend: str = "up") -> pd.DataFrame:
    """Create a deterministic synthetic OHLCV series for indicator testing."""
    base_date = datetime(2025, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    rows = []
    price = 100.0
    for i in range(num_days):
        ts = base_date + timedelta(days=i)
        if trend == "up":
            # Alternating +2.0 and +0.5 steps so both gains and variance exist
            step = 2.0 if i % 2 == 0 else 0.5
        elif trend == "down":
            step = -1.5 if i % 2 == 0 else -0.5
        else:
            step = 1.0 if i % 2 == 0 else -1.0

        price = max(10.0, price + step)
        rows.append(
            {
                "timestamp": ts.isoformat(),
                "open": price - 0.5,
                "high": price + 1.0,
                "low": price - 1.0,
                "close": price,
                "volume": 100_000 + (i * 1_000),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 1. Exact Mathematical Verification of Individual Indicators
# ---------------------------------------------------------------------------


def test_sma_and_ema_exact_values() -> None:
    """Verify SMA and EMA against hand-calculated values."""
    prices = pd.Series([10.0, 20.0, 30.0, 40.0, 50.0])

    sma_3 = calculate_sma(prices, window=3)
    assert np.isnan(sma_3.iloc[0])
    assert np.isnan(sma_3.iloc[1])
    np.testing.assert_allclose(
        sma_3.iloc[2:].to_numpy(),
        np.array([20.0, 30.0, 40.0]),
        rtol=1e-12,
    )

    # EMA with span=3 -> alpha = 2 / (3 + 1) = 0.5
    # ewm(adjust=False, min_periods=3):
    # t=0: 10.0 (NaN due to min_periods=3)
    # t=1: 0.5*20 + 0.5*10 = 15.0 (NaN due to min_periods=3)
    # t=2: 0.5*30 + 0.5*15 = 22.5
    # t=3: 0.5*40 + 0.5*22.5 = 31.25
    # t=4: 0.5*50 + 0.5*31.25 = 40.625
    ema_3 = calculate_ema(prices, span=3)
    assert np.isnan(ema_3.iloc[0])
    assert np.isnan(ema_3.iloc[1])
    np.testing.assert_allclose(
        ema_3.iloc[2:].to_numpy(),
        np.array([22.5, 31.25, 40.625]),
        rtol=1e-12,
    )


def test_rsi_exact_values_and_boundaries() -> None:
    """Verify RSI calculation on known gains/losses as well as pure-gain and flat series."""
    # Purely rising series over period=3 -> AvgLoss=0, AvgGain>0 -> RSI = 100.0
    rising = pd.Series([100.0, 102.0, 104.0, 106.0])
    rsi_up = calculate_rsi(rising, period=3)
    assert np.isnan(rsi_up.iloc[2])
    assert np.isclose(rsi_up.iloc[3], 100.0, rtol=1e-12)

    # Purely falling series over period=3 -> AvgGain=0, AvgLoss>0 -> RSI = 0.0
    falling = pd.Series([106.0, 104.0, 102.0, 100.0])
    rsi_down = calculate_rsi(falling, period=3)
    assert np.isclose(rsi_down.iloc[3], 0.0, rtol=1e-12)

    # Known mixed changes over period=4:
    # Prices: 100 -> 104 (+4) -> 102 (-2) -> 106 (+4) -> 104 (-2)
    # Gains:  [4, 0, 4, 0] -> AvgGain = 2.0
    # Losses: [0, 2, 0, 2] -> AvgLoss = 1.0
    # RS = 2.0 / 1.0 = 2.0 -> RSI = 100 - (100 / 3) = 66.66666666666667
    mixed = pd.Series([100.0, 104.0, 102.0, 106.0, 104.0])
    rsi_mixed = calculate_rsi(mixed, period=4)
    assert np.isclose(rsi_mixed.iloc[4], 100.0 - (100.0 / 3.0), rtol=1e-12)


def test_macd_and_momentum_exact_values() -> None:
    """Verify MACD line/signal/histogram and ROC momentum calculations."""
    prices = pd.Series([100.0, 105.0, 110.0, 115.0, 120.0, 125.0])
    mom_2 = calculate_momentum(prices, period=2)
    assert np.isnan(mom_2.iloc[0])
    assert np.isnan(mom_2.iloc[1])
    # At index 2: (110 / 100) - 1 = 0.10
    assert np.isclose(mom_2.iloc[2], 0.10, rtol=1e-12)

    macd_df = calculate_macd(prices, fast_span=2, slow_span=4, signal_span=2)
    ema_fast = calculate_ema(prices, span=2)
    ema_slow = calculate_ema(prices, span=4)
    expected_macd_line = ema_fast.iloc[-1] - ema_slow.iloc[-1]
    assert np.isclose(macd_df["macd_line"].iloc[-1], expected_macd_line, rtol=1e-12)
    assert np.isclose(
        macd_df["macd_histogram"].iloc[-1],
        macd_df["macd_line"].iloc[-1] - macd_df["macd_signal"].iloc[-1],
        rtol=1e-12,
    )


# ---------------------------------------------------------------------------
# 2. Insufficient Observations & Missing Values Tests
# ---------------------------------------------------------------------------


def test_insufficient_observations_handled_gracefully() -> None:
    """Verify short price series sets uncomputable indicators to None and records reasons."""
    short_df = _make_synthetic_ohlcv_series(num_days=3, trend="up")
    params = TechnicalIndicatorParams(
        sma_short_window=10,
        sma_long_window=30,
        ema_span=12,
        rsi_period=14,
        macd_fast_span=12,
        macd_slow_span=26,
        macd_signal_span=9,
        momentum_period=10,
        volatility_window=10,
    )

    features = compute_technical_features(
        symbol="SHORT_TEST",
        ohlcv_df=short_df,
        as_of=datetime(2025, 1, 10, tzinfo=timezone.utc),
        params=params,
    )

    assert features.observation_count == 3
    assert features.sma_short is None
    assert features.sma_long is None
    assert features.rsi is None
    assert features.macd_line is None
    assert features.macd_signal is None
    assert features.momentum_roc is None
    assert features.rolling_volatility_annualized is None
    assert features.period_volatility_annualized is not None  # 3 bars -> 2 returns
    assert features.deterministic_signal == "INSUFFICIENT_DATA"
    assert len(features.missing_or_insufficient_indicators) >= 7


def test_missing_values_in_ohlcv_rejected() -> None:
    """Verify NaN values in input OHLCV DataFrame raise MarketDataValidationError."""
    df = _make_synthetic_ohlcv_series(num_days=15, trend="up")
    df.loc[5, "close"] = np.nan

    with pytest.raises(MarketDataValidationError, match="missing"):
        compute_technical_features(
            symbol="BAD_DATA",
            ohlcv_df=df,
            as_of=datetime(2025, 2, 1, tzinfo=timezone.utc),
        )


def test_invalid_parameter_ordering_rejected() -> None:
    """Verify sma_short_window >= sma_long_window is rejected by schema validation."""
    with pytest.raises(ValidationError, match="sma_short_window"):
        TechnicalIndicatorParams(sma_short_window=30, sma_long_window=20)


# ---------------------------------------------------------------------------
# 3. Look-Ahead Bias Prevention & MarketDataService Integration Tests
# ---------------------------------------------------------------------------


def test_lookahead_bias_prevention_in_technical_agent(tmp_path: Path) -> None:
    """Verify TechnicalAgent strictly excludes bars after `as_of` when calculating indicators."""
    provider = CSVMarketDataProvider(
        csv_path=FIXTURE_PATH,
        source_label="offline_synthetic_csv_fixture",
    )
    service = MarketDataService(
        provider=provider,
        cache=LocalMarketDataCache(tmp_path / "cache"),
        use_cache=True,
    )
    agent = TechnicalAgent(market_data_service=service)

    params = TechnicalIndicatorParams(
        sma_short_window=3,
        sma_long_window=5,
        ema_span=3,
        rsi_period=4,
        macd_fast_span=3,
        macd_slow_span=5,
        macd_signal_span=2,
        momentum_period=3,
        volatility_window=3,
    )

    # Query with `as_of` = 2025-01-08 (only first 5 bars of the 10-bar fixture are public)
    report_cutoff = agent.analyze(
        TechnicalAnalysisInput(
            symbol="SYNTH_TEST",
            start_date=date(2025, 1, 2),
            end_date=date(2025, 1, 15),
            as_of=datetime(2025, 1, 8, 23, 59, 59, tzinfo=timezone.utc),
            parameters=params,
        )
    )

    assert report_cutoff.verified_features.observation_count == 5
    assert report_cutoff.verified_features.latest_close == 105.0
    assert report_cutoff.verified_features.last_bar_timestamp == datetime(
        2025, 1, 8, 0, 0, 0, tzinfo=timezone.utc
    )
    # SMA(3) of [101.0, 105.0, 105.0] = 311 / 3 = 103.6666666667
    assert np.isclose(
        report_cutoff.verified_features.sma_short or 0.0, 311.0 / 3.0, rtol=1e-12
    )


# ---------------------------------------------------------------------------
# 4. LLM Restriction & Signal Integrity Tests
# ---------------------------------------------------------------------------


def test_llm_explanation_cannot_alter_verified_features_or_override_insufficient_data() -> None:
    """Verify LLM only populates explanation and cannot invent indicator numbers or override INSUFFICIENT_DATA."""
    short_df = _make_synthetic_ohlcv_series(num_days=2, trend="up")

    # Mock LLM tries to claim BULLISH with 0.99 confidence when no indicators exist
    mock_llm = CallableMockLLMProvider(
        name="mock_technical_llm",
        response_payload={
            "trend_summary": "Insufficient bars for moving averages.",
            "momentum_and_oscillator_summary": "Insufficient bars for RSI/MACD.",
            "volatility_summary": "Insufficient bars for volatility.",
            "key_observations": ["Only 2 observations available."],
            "signal": "BULLISH",
            "confidence": 0.99,
            "uncertainty_level": "LOW",
            "uncertainty_reasons": [],
        },
    )

    agent = TechnicalAgent(llm_provider=mock_llm)
    report = agent.analyze(
        TechnicalAnalysisInput(
            symbol="SHORT_SYNTH",
            as_of=datetime(2025, 1, 5, tzinfo=timezone.utc),
            ohlcv_dataframe=short_df,
        )
    )

    # Verified features remain strictly None
    assert report.verified_features.rsi is None
    assert report.verified_features.macd_line is None
    assert report.verified_features.deterministic_signal == "INSUFFICIENT_DATA"

    # LLM's invalid "BULLISH" signal was overridden to "INSUFFICIENT_DATA"
    assert report.explanation.signal == "INSUFFICIENT_DATA"
    assert report.explanation.confidence == 0.0
    assert report.explanation.uncertainty_level == "HIGH"
    assert any("Overrode LLM signal" in w for w in report.warnings)
