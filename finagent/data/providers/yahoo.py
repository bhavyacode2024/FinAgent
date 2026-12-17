"""Yahoo Finance historical OHLCV provider implementation.

Provider Evaluation Summary:
----------------------------
- **Provider:** Yahoo Finance (via `yfinance` open-source Python library)
- **Availability & Access Requirements:** Free, publicly accessible without requiring an
  API key or paid subscription during initial development and academic evaluation.
- **Rate Limits:** Unofficial public endpoints enforce IP-based throttling (~2,000
  requests/hour per IP). HTTP 429 / rate-limit errors are caught and raised as
  `MarketDataRateLimitError`, and repeated requests are prevented via `LocalMarketDataCache`.
- **Licensing & Scope:** Intended strictly for personal, educational, and academic
  research use (aligned with FinAgent's B.Tech academic research scope). Not licensed
  for commercial redistribution.
- **Limitations:**
  1. Daily bars represent completed session aggregates; timestamps are normalized to
     UTC session dates (`00:00:00Z`) to prevent intraday look-ahead ambiguity.
  2. Delisted tickers may not be available (survivorship bias limitation noted in AGENTS.md).
"""

from datetime import date, timedelta
import logging

import pandas as pd
import yfinance as yf

from finagent.data.providers.base import (
    EmptyMarketDataError,
    MarketDataProvider,
    MarketDataProviderError,
    MarketDataRateLimitError,
)

logger = logging.getLogger(__name__)


class YahooFinanceProvider(MarketDataProvider):
    """Fetches daily historical OHLCV data from Yahoo Finance."""

    def __init__(self, auto_adjust: bool = True) -> None:
        """Initialize the Yahoo Finance provider.

        Args:
            auto_adjust: Whether to adjust OHLC prices for splits and dividends.
        """
        self.auto_adjust = auto_adjust

    @property
    def provider_name(self) -> str:
        return "yahoo_finance"

    def fetch_ohlcv(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:
        """Fetch historical daily OHLCV bars from Yahoo Finance.

        Note: yfinance treats the `end` date parameter as exclusive, so 1 calendar day
        is added to `end_date` to make the query range [start_date, end_date] inclusive.

        Raises:
            ValueError: If symbol or date range arguments are invalid.
            MarketDataRateLimitError: If Yahoo Finance rate-limits the request (HTTP 429).
            EmptyMarketDataError: If Yahoo Finance returns no rows for the query.
            MarketDataProviderError: If a network or upstream provider error occurs.
        """
        clean_symbol = symbol.strip().upper()
        if not clean_symbol:
            raise ValueError("Ticker symbol must be a non-empty string.")
        if end_date < start_date:
            raise ValueError(
                f"end_date ({end_date}) cannot be earlier than start_date ({start_date})."
            )

        exclusive_end = end_date + timedelta(days=1)
        logger.info(
            "Fetching OHLCV from %s for %s [%s to %s]",
            self.provider_name,
            clean_symbol,
            start_date.isoformat(),
            end_date.isoformat(),
        )

        try:
            ticker = yf.Ticker(clean_symbol)
            raw_df = ticker.history(
                start=start_date.isoformat(),
                end=exclusive_end.isoformat(),
                interval="1d",
                auto_adjust=self.auto_adjust,
            )
        except Exception as exc:
            msg = str(exc).lower()
            if "429" in msg or "rate limit" in msg or "too many requests" in msg:
                raise MarketDataRateLimitError(
                    f"Rate limit exceeded while fetching '{clean_symbol}' from {self.provider_name}: {exc}"
                ) from exc
            raise MarketDataProviderError(
                f"Network or provider error fetching '{clean_symbol}' from {self.provider_name}: {exc}"
            ) from exc

        if raw_df is None or raw_df.empty:
            raise EmptyMarketDataError(
                f"No OHLCV data returned by {self.provider_name} for symbol '{clean_symbol}' "
                f"between {start_date} and {end_date}."
            )

        df = raw_df.reset_index()
        df.columns = [str(c).strip().lower() for c in df.columns]
        if "date" in df.columns and "timestamp" not in df.columns:
            df = df.rename(columns={"date": "timestamp"})

        # Normalize daily session dates to UTC timestamps (00:00:00+00:00 of the session date)
        ts_series = pd.to_datetime(df["timestamp"], utc=True)
        df["timestamp"] = ts_series.dt.normalize()
        df["symbol"] = clean_symbol

        required_cols = ["timestamp", "symbol", "open", "high", "low", "close", "volume"]
        return df[required_cols].copy()
