"""Deterministic technical indicator calculations using Pandas and NumPy.

Indicator Definitions & Formulas:
---------------------------------
1. Simple Moving Average (SMA):
   SMA_t(n) = (1 / n) * sum_{i=0}^{n-1} P_{t-i}
   Requires at least `n` observations (`min_periods=n`).

2. Exponential Moving Average (EMA):
   EMA_t(s) = alpha * P_t + (1 - alpha) * EMA_{t-1}(s), where alpha = 2 / (s + 1)
   Requires at least `s` observations (`min_periods=s`, `adjust=False`).

3. Relative Strength Index (RSI, period `n`, default 14):
   Delta_t = P_t - P_{t-1}
   Gain_t = max(Delta_t, 0), Loss_t = max(-Delta_t, 0)
   AvgGain_t = (1 / n) * sum_{i=0}^{n-1} Gain_{t-i}
   AvgLoss_t = (1 / n) * sum_{i=0}^{n-1} Loss_{t-i}
   RS_t = AvgGain_t / AvgLoss_t
   RSI_t = 100 - (100 / (1 + RS_t))
   Boundary conventions:
   - If AvgLoss_t == 0 and AvgGain_t > 0 -> RSI_t = 100.0
   - If AvgGain_t == 0 and AvgLoss_t > 0 -> RSI_t = 0.0
   - If AvgGain_t == 0 and AvgLoss_t == 0 -> RSI_t = 50.0
   Requires at least `n + 1` price observations.

4. Moving Average Convergence Divergence (MACD, fast=12, slow=26, signal=9):
   MACD_t = EMA_t(fast) - EMA_t(slow)
   Signal_t = EMA_t(MACD, signal)
   Histogram_t = MACD_t - Signal_t
   MACD line requires `slow` observations; Signal & Histogram require `slow + signal - 1` observations.

5. Rate-of-Change Momentum (MOM / ROC, period `k`, default 10):
   MOM_t(k) = (P_t / P_{t-k}) - 1
   Requires at least `k + 1` price observations.

6. Realized Volatility (window `w`, annualized by sqrt(252)):
   Sample standard deviation (`ddof=1`) of daily arithmetic returns over `w` trading days,
   scaled by sqrt(trading_days_per_year).
"""

from datetime import datetime
from typing import Literal, Optional

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, model_validator

from finagent.data.metrics import (
    calculate_daily_returns,
    calculate_period_volatility,
    calculate_rolling_volatility,
)
from finagent.data.validators import TimestampLike, validate_ohlcv_dataframe


class TechnicalIndicatorParams(BaseModel):
    """Configurable window parameters for deterministic technical indicators."""

    sma_short_window: int = Field(default=10, ge=2, description="Short SMA lookback window")
    sma_long_window: int = Field(default=30, ge=3, description="Long SMA lookback window")
    ema_span: int = Field(default=12, ge=2, description="EMA span")
    rsi_period: int = Field(default=14, ge=2, description="RSI lookback period")
    macd_fast_span: int = Field(default=12, ge=2, description="MACD fast EMA span")
    macd_slow_span: int = Field(default=26, ge=3, description="MACD slow EMA span")
    macd_signal_span: int = Field(default=9, ge=2, description="MACD signal EMA span")
    momentum_period: int = Field(default=10, ge=1, description="Momentum ROC period")
    volatility_window: int = Field(
        default=10, ge=2, description="Rolling realized volatility window"
    )
    trading_days_per_year: int = Field(default=252, ge=1)

    @model_validator(mode="after")
    def validate_window_ordering(self) -> "TechnicalIndicatorParams":
        if self.sma_short_window >= self.sma_long_window:
            raise ValueError(
                f"sma_short_window ({self.sma_short_window}) must be strictly less than "
                f"sma_long_window ({self.sma_long_window})."
            )
        if self.macd_fast_span >= self.macd_slow_span:
            raise ValueError(
                f"macd_fast_span ({self.macd_fast_span}) must be strictly less than "
                f"macd_slow_span ({self.macd_slow_span})."
            )
        return self


class VerifiedTechnicalFeatures(BaseModel):
    """Deterministically computed technical indicators and rule-based signal.

    Strictly computed in Python; never generated or modified by an LLM.
    """

    symbol: str
    as_of_timestamp: datetime
    last_bar_timestamp: datetime
    observation_count: int = Field(..., ge=1)

    # Latest verified price and volume
    latest_close: float
    latest_volume: float
    latest_daily_return: Optional[float] = None

    # Moving Averages
    sma_short: Optional[float] = None
    sma_long: Optional[float] = None
    ema: Optional[float] = None

    # Oscillators & Momentum
    rsi: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    macd_line: Optional[float] = None
    macd_signal: Optional[float] = None
    macd_histogram: Optional[float] = None
    momentum_roc: Optional[float] = None

    # Volatility
    rolling_volatility_annualized: Optional[float] = None
    period_volatility_annualized: Optional[float] = None

    # Deterministic rule-based baseline signal
    deterministic_signal: Literal[
        "BULLISH", "NEUTRAL", "BEARISH", "INSUFFICIENT_DATA"
    ]
    deterministic_score: float = Field(
        ...,
        ge=-1.0,
        le=1.0,
        description="Normalized composite score in [-1.0, 1.0] across available indicators",
    )
    missing_or_insufficient_indicators: list[str] = Field(
        default_factory=list,
        description="Indicators that could not be computed due to insufficient bars",
    )


def calculate_sma(prices: pd.Series, window: int) -> pd.Series:
    """Calculate Simple Moving Average (SMA) over `window` observations."""
    if window < 1:
        raise ValueError("SMA window must be >= 1.")
    return prices.rolling(window=window, min_periods=window).mean()


def calculate_ema(prices: pd.Series, span: int) -> pd.Series:
    """Calculate Exponential Moving Average (EMA) with `span` and `min_periods=span`."""
    if span < 1:
        raise ValueError("EMA span must be >= 1.")
    return prices.ewm(span=span, min_periods=span, adjust=False).mean()


def calculate_rsi(prices: pd.Series, period: int = 14) -> pd.Series:
    """Calculate Relative Strength Index (RSI) in [0, 100] over `period` changes."""
    if period < 2:
        raise ValueError("RSI period must be >= 2.")
    if len(prices) < period + 1:
        return pd.Series(np.nan, index=prices.index, dtype=np.float64)

    delta = prices.diff()
    gains = delta.clip(lower=0.0)
    losses = (-delta).clip(lower=0.0)

    avg_gain = gains.rolling(window=period, min_periods=period).mean()
    avg_loss = losses.rolling(window=period, min_periods=period).mean()

    rsi = pd.Series(np.nan, index=prices.index, dtype=np.float64)
    valid_mask = avg_gain.notna() & avg_loss.notna()

    for idx in prices.index[valid_mask]:
        g = float(avg_gain.loc[idx])
        l = float(avg_loss.loc[idx])
        if l == 0.0 and g == 0.0:
            rsi.loc[idx] = 50.0
        elif l == 0.0:
            rsi.loc[idx] = 100.0
        elif g == 0.0:
            rsi.loc[idx] = 0.0
        else:
            rs = g / l
            rsi.loc[idx] = 100.0 - (100.0 / (1.0 + rs))

    return rsi


def calculate_macd(
    prices: pd.Series,
    fast_span: int = 12,
    slow_span: int = 26,
    signal_span: int = 9,
) -> pd.DataFrame:
    """Calculate MACD line, signal line, and MACD histogram."""
    if fast_span >= slow_span:
        raise ValueError("fast_span must be strictly less than slow_span.")
    if signal_span < 1:
        raise ValueError("signal_span must be >= 1.")

    ema_fast = calculate_ema(prices, span=fast_span)
    ema_slow = calculate_ema(prices, span=slow_span)
    macd_line = ema_fast - ema_slow
    macd_signal = macd_line.ewm(
        span=signal_span, min_periods=signal_span, adjust=False
    ).mean()
    macd_histogram = macd_line - macd_signal

    return pd.DataFrame(
        {
            "macd_line": macd_line,
            "macd_signal": macd_signal,
            "macd_histogram": macd_histogram,
        },
        index=prices.index,
    )


def calculate_momentum(prices: pd.Series, period: int = 10) -> pd.Series:
    """Calculate Rate-of-Change (ROC) momentum: (P_t / P_{t-period}) - 1."""
    if period < 1:
        raise ValueError("Momentum period must be >= 1.")
    if (prices <= 0).any():
        raise ValueError("Prices must be strictly positive (> 0) to calculate momentum.")
    return (prices / prices.shift(period)) - 1.0


def _last_valid_float(series: pd.Series) -> Optional[float]:
    if series.empty:
        return None
    val = series.iloc[-1]
    if pd.isna(val) or not np.isfinite(val):
        return None
    return float(val)


def _derive_deterministic_signal(
    latest_close: float,
    sma_short: Optional[float],
    sma_long: Optional[float],
    rsi: Optional[float],
    macd_histogram: Optional[float],
    momentum_roc: Optional[float],
) -> tuple[Literal["BULLISH", "NEUTRAL", "BEARISH", "INSUFFICIENT_DATA"], float]:
    """Compute a transparent, deterministic composite signal from available indicators."""
    votes: list[float] = []

    if sma_short is not None:
        votes.append(1.0 if latest_close > sma_short else (-1.0 if latest_close < sma_short else 0.0))

    if sma_short is not None and sma_long is not None:
        votes.append(1.0 if sma_short > sma_long else (-1.0 if sma_short < sma_long else 0.0))

    if macd_histogram is not None:
        votes.append(1.0 if macd_histogram > 0.0 else (-1.0 if macd_histogram < 0.0 else 0.0))

    if momentum_roc is not None:
        votes.append(1.0 if momentum_roc > 0.0 else (-1.0 if momentum_roc < 0.0 else 0.0))

    if rsi is not None:
        if rsi >= 70.0:
            # Overbought mean-reversion caution
            votes.append(-0.5)
        elif rsi <= 30.0:
            # Oversold bounce potential
            votes.append(0.5)
        elif rsi > 55.0:
            votes.append(0.5)
        elif rsi < 45.0:
            votes.append(-0.5)
        else:
            votes.append(0.0)

    if not votes:
        return "INSUFFICIENT_DATA", 0.0

    score = float(np.clip(np.mean(votes), -1.0, 1.0))
    if score >= 0.25:
        return "BULLISH", score
    if score <= -0.25:
        return "BEARISH", score
    return "NEUTRAL", score


def compute_technical_features(
    symbol: str,
    ohlcv_df: pd.DataFrame,
    as_of: TimestampLike,
    params: Optional[TechnicalIndicatorParams] = None,
) -> VerifiedTechnicalFeatures:
    """Validate OHLCV series as of `as_of` and calculate all technical features.

    Enforces zero look-ahead bias by filtering `timestamp <= as_of` before
    calculating any moving average, oscillator, or volatility series.
    """
    cfg = params or TechnicalIndicatorParams()
    report = validate_ohlcv_dataframe(ohlcv_df, as_of=as_of)
    df = report.dataframe
    n_obs = len(df)
    closes = df["close"]

    missing: list[str] = []

    # Daily returns
    daily_returns = calculate_daily_returns(closes)
    latest_daily_return = _last_valid_float(daily_returns)
    if latest_daily_return is None:
        missing.append("latest_daily_return (requires >= 2 observations)")

    # SMA Short & Long
    sma_short = _last_valid_float(calculate_sma(closes, cfg.sma_short_window))
    if sma_short is None:
        missing.append(
            f"sma_short (requires >= {cfg.sma_short_window} observations, got {n_obs})"
        )

    sma_long = _last_valid_float(calculate_sma(closes, cfg.sma_long_window))
    if sma_long is None:
        missing.append(
            f"sma_long (requires >= {cfg.sma_long_window} observations, got {n_obs})"
        )

    # EMA
    ema_val = _last_valid_float(calculate_ema(closes, cfg.ema_span))
    if ema_val is None:
        missing.append(f"ema (requires >= {cfg.ema_span} observations, got {n_obs})")

    # RSI
    rsi_val = _last_valid_float(calculate_rsi(closes, cfg.rsi_period))
    if rsi_val is None:
        missing.append(
            f"rsi (requires >= {cfg.rsi_period + 1} observations, got {n_obs})"
        )

    # MACD
    macd_df = calculate_macd(
        closes,
        fast_span=cfg.macd_fast_span,
        slow_span=cfg.macd_slow_span,
        signal_span=cfg.macd_signal_span,
    )
    macd_line = _last_valid_float(macd_df["macd_line"])
    macd_signal = _last_valid_float(macd_df["macd_signal"])
    macd_hist = _last_valid_float(macd_df["macd_histogram"])
    if macd_line is None:
        missing.append(
            f"macd_line (requires >= {cfg.macd_slow_span} observations, got {n_obs})"
        )
    if macd_signal is None or macd_hist is None:
        min_macd_sig = cfg.macd_slow_span + cfg.macd_signal_span - 1
        missing.append(
            f"macd_signal/histogram (requires >= {min_macd_sig} observations, got {n_obs})"
        )

    # Momentum ROC
    mom_val = _last_valid_float(calculate_momentum(closes, cfg.momentum_period))
    if mom_val is None:
        missing.append(
            f"momentum_roc (requires >= {cfg.momentum_period + 1} observations, got {n_obs})"
        )

    # Volatility
    rolling_vol_series = calculate_rolling_volatility(
        daily_returns,
        window=cfg.volatility_window,
        annualize=True,
        trading_days=cfg.trading_days_per_year,
    )
    rolling_vol = _last_valid_float(rolling_vol_series)
    if rolling_vol is None:
        missing.append(
            f"rolling_volatility_annualized (requires >= {cfg.volatility_window + 1} observations, got {n_obs})"
        )

    period_vol = calculate_period_volatility(
        daily_returns,
        annualize=True,
        trading_days=cfg.trading_days_per_year,
    )
    if period_vol is None:
        missing.append("period_volatility_annualized (requires >= 3 observations)")

    latest_close = float(closes.iloc[-1])
    latest_volume = float(df["volume"].iloc[-1])
    last_bar_ts = df["timestamp"].iloc[-1].to_pydatetime()
    assert report.normalized_as_of is not None

    det_signal, det_score = _derive_deterministic_signal(
        latest_close=latest_close,
        sma_short=sma_short,
        sma_long=sma_long,
        rsi=rsi_val,
        macd_histogram=macd_hist,
        momentum_roc=mom_val,
    )

    return VerifiedTechnicalFeatures(
        symbol=symbol.strip().upper(),
        as_of_timestamp=report.normalized_as_of,
        last_bar_timestamp=last_bar_ts,
        observation_count=n_obs,
        latest_close=latest_close,
        latest_volume=latest_volume,
        latest_daily_return=latest_daily_return,
        sma_short=sma_short,
        sma_long=sma_long,
        ema=ema_val,
        rsi=rsi_val,
        macd_line=macd_line,
        macd_signal=macd_signal,
        macd_histogram=macd_hist,
        momentum_roc=mom_val,
        rolling_volatility_annualized=rolling_vol,
        period_volatility_annualized=period_vol,
        deterministic_signal=det_signal,
        deterministic_score=det_score,
        missing_or_insufficient_indicators=missing,
    )
