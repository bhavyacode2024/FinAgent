"""Deterministic daily return, rolling volatility, and moving average calculations.

Formulas & Observation Window Requirements:
-------------------------------------------
1. **Daily Simple Return (`calculate_daily_returns`):**
   - Formula: $r_t = \\frac{P_t}{P_{t-1}} - 1$
   - Required Window: At least $N \\ge 2$ price observations to yield 1 non-NaN return
     (index $0$ is always `NaN`). All prices must be strictly positive ($P_t > 0$).

2. **Daily Logarithmic Return (`calculate_log_returns`):**
   - Formula: $r^{\\log}_t = \\ln(P_t / P_{t-1})$
   - Required Window: At least $N \\ge 2$ strictly positive price observations.

3. **Rolling Realized Volatility (`calculate_rolling_volatility`):**
   - Formula:
     $$\\sigma_{t,W} = \\sqrt{\\frac{1}{W - 1} \\sum_{i=0}^{W-1} (r_{t-i} - \\bar{r}_{t,W})^2} \\times \\sqrt{D}$$
     where $W \\ge 2$ is the rolling window in trading days and $D = 252$ when annualized.
   - Required Window: At least $W$ non-NaN daily returns (which requires $W + 1$ price bars).
     The first $W$ rows (including the initial `NaN` return at index $0$) are `NaN`.

4. **Simple Moving Average (`calculate_simple_moving_average`):**
   - Formula:
     $$\\text{SMA}_{t,W} = \\frac{1}{W} \\sum_{i=0}^{W-1} P_{t-i}$$
   - Required Window: $W \\ge 1$ price observations. The first $W - 1$ rows are `NaN`.
"""

from typing import Optional, Sequence

import numpy as np
import pandas as pd

from finagent.data.models import MarketDataSummary


def calculate_daily_returns(prices: pd.Series) -> pd.Series:
    """Calculate simple daily arithmetic returns: r_t = (P_t / P_{t-1}) - 1.

    Args:
        prices: Chronologically ordered price series (e.g., closing prices).

    Returns:
        Series of daily returns (first element is NaN).
    """
    if prices.empty:
        return pd.Series(dtype=np.float64)
    if (prices <= 0).any():
        raise ValueError("Prices must be strictly positive (> 0) to compute returns.")
    return prices.pct_change()


def calculate_log_returns(prices: pd.Series) -> pd.Series:
    """Calculate daily logarithmic returns: ln(P_t / P_{t-1}).

    Args:
        prices: Chronologically ordered price series.

    Returns:
        Series of log returns (first element is NaN).
    """
    if prices.empty:
        return pd.Series(dtype=np.float64)
    if (prices <= 0).any():
        raise ValueError("Prices must be strictly positive (> 0) to compute log returns.")
    return np.log(prices / prices.shift(1))


def calculate_simple_moving_average(prices: pd.Series, window: int = 5) -> pd.Series:
    """Calculate Simple Moving Average (SMA) over `window` observations.

    Formula:
        SMA_{t,W} = (1 / W) * sum_{i=0}^{W-1} P_{t-i}

    Args:
        prices: Chronologically ordered price series.
        window: Rolling window length W (must be >= 1). Requires W observations
            before producing the first non-NaN average.

    Returns:
        Series of SMA values (first W - 1 elements are NaN).
    """
    if window < 1:
        raise ValueError(f"Simple moving average window must be >= 1 (got {window}).")
    if prices.empty:
        return pd.Series(dtype=np.float64)
    if (prices <= 0).any():
        raise ValueError("Prices must be strictly positive (> 0) to compute SMA.")
    return prices.astype(np.float64).rolling(window=window, min_periods=window).mean()


def calculate_rolling_volatility(
    returns: pd.Series,
    window: int = 20,
    annualize: bool = True,
    trading_days: int = 252,
) -> pd.Series:
    """Calculate rolling realized volatility from daily returns.

    Args:
        returns: Series of daily returns.
        window: Rolling window size in trading days (must be >= 2).
        annualize: Whether to scale by sqrt(trading_days).
        trading_days: Number of trading days per year (default: 252).

    Returns:
        Series of rolling volatility values.
    """
    if window < 2:
        raise ValueError("Volatility rolling window must be at least 2.")

    rolling_std = returns.rolling(window=window, min_periods=window).std(ddof=1)
    if annualize:
        return rolling_std * float(np.sqrt(trading_days))
    return rolling_std


def calculate_period_volatility(
    returns: pd.Series,
    annualize: bool = True,
    trading_days: int = 252,
) -> Optional[float]:
    """Calculate overall sample volatility over a return series.

    Args:
        returns: Series of periodic returns (NaNs are ignored).
        annualize: Whether to scale by sqrt(trading_days).
        trading_days: Number of trading days per year (default: 252).

    Returns:
        Scalar volatility float, or None if fewer than 2 non-NaN returns exist.
    """
    clean_returns = returns.dropna()
    if len(clean_returns) < 2:
        return None

    daily_vol = float(np.std(clean_returns.to_numpy(), ddof=1))
    if annualize:
        return daily_vol * float(np.sqrt(trading_days))
    return daily_vol


def add_return_and_volatility_columns(
    df: pd.DataFrame,
    price_col: str = "close",
    vol_window: int = 5,
    trading_days: int = 252,
    sma_windows: Sequence[int] = (5, 20),
) -> pd.DataFrame:
    """Return a copy of the OHLCV DataFrame enriched with daily returns, rolling volatility, and SMAs."""
    enriched = df.copy()
    enriched["daily_return"] = calculate_daily_returns(enriched[price_col])
    enriched["rolling_volatility"] = calculate_rolling_volatility(
        enriched["daily_return"],
        window=vol_window,
        annualize=True,
        trading_days=trading_days,
    )
    for w in sma_windows:
        enriched[f"sma_{w}"] = calculate_simple_moving_average(
            enriched[price_col], window=w
        )
    return enriched


def compute_market_data_summary(
    symbol: str,
    df: pd.DataFrame,
    price_col: str = "close",
    trading_days: int = 252,
) -> MarketDataSummary:
    """Compute summary return and volatility statistics for a validated OHLCV DataFrame."""
    n_obs = len(df)
    if n_obs < 2:
        return MarketDataSummary(symbol=symbol.upper(), observations=n_obs)

    returns = (
        df["daily_return"]
        if "daily_return" in df.columns
        else calculate_daily_returns(df[price_col])
    )
    clean_returns = returns.dropna()

    if clean_returns.empty:
        return MarketDataSummary(symbol=symbol.upper(), observations=n_obs)

    mean_ret = float(np.mean(clean_returns.to_numpy()))
    cum_ret = float((df[price_col].iloc[-1] / df[price_col].iloc[0]) - 1.0)
    daily_vol = calculate_period_volatility(
        clean_returns, annualize=False, trading_days=trading_days
    )
    ann_vol = calculate_period_volatility(
        clean_returns, annualize=True, trading_days=trading_days
    )

    return MarketDataSummary(
        symbol=symbol.upper(),
        observations=n_obs,
        mean_daily_return=mean_ret,
        cumulative_return=cum_ret,
        daily_volatility=daily_vol,
        annualized_volatility=ann_vol,
    )
