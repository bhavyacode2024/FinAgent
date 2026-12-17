"""Data models and provenance schemas for historical market data."""

from datetime import date, datetime
from typing import Optional

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field


class MarketDataProvenance(BaseModel):
    """Records the origin, timestamps, and validation audit trail of market data."""

    source: str = Field(..., description="Identifier of the data provider or fixture")
    symbol: str = Field(..., description="Ticker symbol in uppercase (e.g., AAPL)")
    fetched_at: datetime = Field(
        ..., description="UTC timestamp when data was fetched or loaded"
    )
    requested_start: date = Field(..., description="Start date of the query")
    requested_end: date = Field(..., description="End date of the query")
    as_of_timestamp: Optional[datetime] = Field(
        default=None,
        description="Simulated decision cutoff timestamp (enforces zero look-ahead bias)",
    )
    from_cache: bool = Field(
        default=False, description="Whether the dataset was loaded from local cache"
    )
    row_count: int = Field(..., ge=0, description="Number of valid OHLCV bars")
    first_bar_timestamp: Optional[datetime] = Field(
        default=None, description="UTC timestamp of the earliest observation"
    )
    last_bar_timestamp: Optional[datetime] = Field(
        default=None, description="UTC timestamp of the latest observation"
    )
    duplicates_removed: int = Field(
        default=0, ge=0, description="Number of duplicate timestamps deduplicated"
    )
    rows_filtered_by_as_of: int = Field(
        default=0,
        ge=0,
        description="Number of future bars excluded by the point-in-time cutoff",
    )


class MarketDataSummary(BaseModel):
    """Deterministic return and volatility summary statistics."""

    symbol: str
    observations: int
    mean_daily_return: Optional[float] = None
    cumulative_return: Optional[float] = None
    daily_volatility: Optional[float] = None
    annualized_volatility: Optional[float] = None


class HistoricalMarketData(BaseModel):
    """Container combining validated OHLCV DataFrame, provenance, and summary metrics."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    symbol: str
    dataframe: pd.DataFrame
    provenance: MarketDataProvenance
    summary: MarketDataSummary
