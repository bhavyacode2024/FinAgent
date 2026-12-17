"""Abstract interface and error hierarchy for historical market data providers."""

from abc import ABC, abstractmethod
from datetime import date

import pandas as pd


class MarketDataProviderError(RuntimeError):
    """Raised when an upstream market data provider fails due to network or API errors."""


class MarketDataRateLimitError(MarketDataProviderError):
    """Raised when a market data provider rejects a request due to rate limiting (HTTP 429)."""


class EmptyMarketDataError(MarketDataProviderError, ValueError):
    """Raised when a market data provider returns an empty OHLCV response."""


class MarketDataProvider(ABC):
    """Abstract base class defining the contract for historical OHLCV providers.

    All provider-specific HTTP, SDK, and response-parsing details must be
    encapsulated inside concrete subclasses.
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Unique string identifier for this data provider (e.g., 'yahoo_finance')."""

    @abstractmethod
    def fetch_ohlcv(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:
        """Fetch raw historical daily OHLCV bars for `symbol` in [start_date, end_date].

        Args:
            symbol: Ticker symbol (e.g., 'AAPL').
            start_date: Inclusive start calendar date.
            end_date: Inclusive end calendar date.

        Returns:
            DataFrame containing at least ('timestamp', 'open', 'high', 'low', 'close', 'volume').
        """
