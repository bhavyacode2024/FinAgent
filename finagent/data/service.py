"""High-level service for loading, caching, validating, and enriching OHLCV market data."""

from datetime import date, datetime, timezone
from typing import Optional, Sequence

from finagent.data.cache import LocalMarketDataCache
from finagent.data.metrics import (
    add_return_and_volatility_columns,
    compute_market_data_summary,
)
from finagent.data.models import HistoricalMarketData, MarketDataProvenance
from finagent.data.providers.base import MarketDataProvider
from finagent.data.providers.yahoo import YahooFinanceProvider
from finagent.data.validators import TimestampLike, validate_ohlcv_dataframe


class MarketDataService:
    """Orchestrates fetching, local caching, validation, and return/volatility/SMA calculation."""

    def __init__(
        self,
        provider: Optional[MarketDataProvider] = None,
        cache: Optional[LocalMarketDataCache] = None,
        use_cache: bool = True,
        volatility_window: int = 5,
        sma_windows: Sequence[int] = (5, 20),
    ) -> None:
        self.provider: MarketDataProvider = provider or YahooFinanceProvider()
        self.cache: Optional[LocalMarketDataCache] = (
            cache if cache is not None else (LocalMarketDataCache() if use_cache else None)
        )
        self.use_cache = use_cache and (self.cache is not None)
        self.volatility_window = volatility_window
        self.sma_windows = tuple(sma_windows)

    def get_historical_data(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
        as_of: Optional[TimestampLike] = None,
    ) -> HistoricalMarketData:
        """Load validated historical OHLCV data, returns, volatility, and SMAs for a symbol.

        Args:
            symbol: Ticker symbol (e.g., 'AAPL').
            start_date: Inclusive start calendar date.
            end_date: Inclusive end calendar date.
            as_of: Optional simulated decision timestamp $t$. Any bar with
                `timestamp > as_of` is strictly filtered out to prevent look-ahead bias.

        Returns:
            HistoricalMarketData containing the enriched DataFrame, provenance, and summary.
        """
        clean_symbol = symbol.strip().upper()
        if not clean_symbol:
            raise ValueError("Ticker symbol must be a non-empty string.")
        if end_date < start_date:
            raise ValueError(
                f"end_date ({end_date}) cannot be earlier than start_date ({start_date})."
            )

        from_cache = False
        raw_df = None
        fetched_at: datetime = datetime.now(timezone.utc)

        if self.use_cache and self.cache is not None:
            cached = self.cache.get(
                provider_name=self.provider.provider_name,
                symbol=clean_symbol,
                start_date=start_date,
                end_date=end_date,
            )
            if cached is not None:
                raw_df, fetched_at = cached
                from_cache = True

        if raw_df is None:
            fetched_at = datetime.now(timezone.utc)
            raw_df = self.provider.fetch_ohlcv(
                symbol=clean_symbol,
                start_date=start_date,
                end_date=end_date,
            )
            # Validate full range before persisting to cache
            base_report = validate_ohlcv_dataframe(raw_df, as_of=None)
            if self.use_cache and self.cache is not None:
                self.cache.put(
                    provider_name=self.provider.provider_name,
                    symbol=clean_symbol,
                    start_date=start_date,
                    end_date=end_date,
                    df=base_report.dataframe,
                    fetched_at=fetched_at,
                )

        # Always run full validation + point-in-time `as_of` cutoff on the dataset
        report = validate_ohlcv_dataframe(raw_df, as_of=as_of)

        enriched_df = add_return_and_volatility_columns(
            report.dataframe,
            price_col="close",
            vol_window=self.volatility_window,
            sma_windows=self.sma_windows,
        )
        enriched_df.insert(1, "symbol", clean_symbol)

        summary = compute_market_data_summary(
            symbol=clean_symbol,
            df=enriched_df,
            price_col="close",
        )

        first_ts = enriched_df["timestamp"].iloc[0].to_pydatetime()
        last_ts = enriched_df["timestamp"].iloc[-1].to_pydatetime()

        provenance = MarketDataProvenance(
            source=self.provider.provider_name,
            symbol=clean_symbol,
            fetched_at=fetched_at,
            requested_start=start_date,
            requested_end=end_date,
            as_of_timestamp=report.normalized_as_of,
            from_cache=from_cache,
            row_count=len(enriched_df),
            first_bar_timestamp=first_ts,
            last_bar_timestamp=last_ts,
            duplicates_removed=report.duplicates_removed,
            rows_filtered_by_as_of=report.rows_filtered_by_as_of,
        )

        return HistoricalMarketData(
            symbol=clean_symbol,
            dataframe=enriched_df,
            provenance=provenance,
            summary=summary,
        )
