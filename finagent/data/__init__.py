"""Public financial data pipelines and point-in-time timestamp validation.

Exposes the historical OHLCV market-data interface, FRED macroeconomic series
interface, providers, cache, validators, and deterministic return/volatility/SMA calculators.
"""

from finagent.data.cache import LocalMarketDataCache
from finagent.data.fred import (
    DEFAULT_MACRO_SERIES,
    FREDHttpDataProvider,
    InMemoryMacroDataProvider,
    MacroDataError,
    MacroDataProvider,
    MacroDataUnavailableError,
    MacroObservation,
    MacroSeriesMetadata,
    MacroSeriesSummary,
    align_and_summarize_macro_series,
)
from finagent.data.metrics import (
    add_return_and_volatility_columns,
    calculate_daily_returns,
    calculate_log_returns,
    calculate_period_volatility,
    calculate_rolling_volatility,
    calculate_simple_moving_average,
    compute_market_data_summary,
)
from finagent.data.models import (
    HistoricalMarketData,
    MarketDataProvenance,
    MarketDataSummary,
)
from finagent.data.providers import (
    CSVMarketDataProvider,
    EmptyMarketDataError,
    MarketDataProvider,
    MarketDataProviderError,
    MarketDataRateLimitError,
    YahooFinanceProvider,
)
from finagent.data.service import MarketDataService
from finagent.data.validators import (
    MarketDataValidationError,
    ValidationReport,
    enforce_point_in_time,
    normalize_utc_timestamp,
    validate_ohlcv_dataframe,
)

__all__ = [
    "CSVMarketDataProvider",
    "DEFAULT_MACRO_SERIES",
    "EmptyMarketDataError",
    "FREDHttpDataProvider",
    "HistoricalMarketData",
    "InMemoryMacroDataProvider",
    "LocalMarketDataCache",
    "MacroDataError",
    "MacroDataProvider",
    "MacroDataUnavailableError",
    "MacroObservation",
    "MacroSeriesMetadata",
    "MacroSeriesSummary",
    "MarketDataProvenance",
    "MarketDataProvider",
    "MarketDataProviderError",
    "MarketDataRateLimitError",
    "MarketDataService",
    "MarketDataSummary",
    "MarketDataValidationError",
    "ValidationReport",
    "YahooFinanceProvider",
    "add_return_and_volatility_columns",
    "align_and_summarize_macro_series",
    "calculate_daily_returns",
    "calculate_log_returns",
    "calculate_period_volatility",
    "calculate_rolling_volatility",
    "calculate_simple_moving_average",
    "compute_market_data_summary",
    "enforce_point_in_time",
    "normalize_utc_timestamp",
    "validate_ohlcv_dataframe",
]
