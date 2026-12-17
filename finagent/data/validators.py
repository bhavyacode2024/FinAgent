"""Validation and point-in-time temporal integrity checks for OHLCV market data."""

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import Optional, Union

import numpy as np
import pandas as pd

REQUIRED_OHLCV_COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")
PRICE_COLUMNS = ("open", "high", "low", "close")
NUMERIC_COLUMNS = ("open", "high", "low", "close", "volume")

TimestampLike = Union[str, date, datetime, pd.Timestamp]


class MarketDataValidationError(ValueError):
    """Raised when market data fails schema, numeric, or temporal validation."""


@dataclass(frozen=True)
class ValidationReport:
    """Audit details produced during OHLCV validation."""

    dataframe: pd.DataFrame
    duplicates_removed: int
    rows_filtered_by_as_of: int
    normalized_as_of: Optional[datetime]


def normalize_utc_timestamp(value: TimestampLike) -> pd.Timestamp:
    """Convert a date, datetime, string, or pandas Timestamp into a UTC Timestamp.

    If a calendar `date` (not `datetime`) is provided, it is normalized to the end
    of that UTC calendar day (23:59:59.999999Z) so daily bars for that date are
    included, while any subsequent date is excluded.
    """
    if isinstance(value, date) and not isinstance(value, datetime):
        dt = datetime.combine(value, time(23, 59, 59, 999999), tzinfo=timezone.utc)
        return pd.Timestamp(dt)

    try:
        ts = pd.Timestamp(value)
    except Exception as exc:
        raise MarketDataValidationError(
            f"Invalid timestamp value '{value}': {exc}"
        ) from exc

    if pd.isna(ts):
        raise MarketDataValidationError(f"Timestamp value '{value}' resolved to NaT.")

    if ts.tzinfo is None:
        return ts.tz_localize("UTC")
    return ts.tz_convert("UTC")


def enforce_point_in_time(
    df: pd.DataFrame,
    as_of: TimestampLike,
    timestamp_col: str = "timestamp",
) -> tuple[pd.DataFrame, int, datetime]:
    """Filter out any market observations after `as_of` to prevent look-ahead bias.

    Args:
        df: DataFrame containing a UTC `timestamp` column.
        as_of: Simulated decision time $t$. Only observations with
            `timestamp <= as_of` are retained.
        timestamp_col: Name of the timestamp column.

    Returns:
        Tuple of (filtered DataFrame, count of excluded future rows, UTC as_of datetime).
    """
    cutoff = normalize_utc_timestamp(as_of)
    initial_count = len(df)
    mask = df[timestamp_col] <= cutoff
    filtered_df = df.loc[mask].copy().reset_index(drop=True)
    removed_count = initial_count - len(filtered_df)

    if filtered_df.empty:
        raise MarketDataValidationError(
            f"No market data observations available at or before as_of={cutoff.isoformat()}."
        )

    return filtered_df, removed_count, cutoff.to_pydatetime()


def validate_ohlcv_dataframe(
    raw_df: pd.DataFrame,
    as_of: Optional[TimestampLike] = None,
) -> ValidationReport:
    """Validate timestamps, missing values, duplicates, numeric bounds, and temporal cutoff.

    Args:
        raw_df: Raw input DataFrame containing OHLCV columns.
        as_of: Optional point-in-time decision timestamp. If provided, any bar with
            `timestamp > as_of` is strictly removed.

    Returns:
        ValidationReport containing the cleaned DataFrame and audit counts.

    Raises:
        MarketDataValidationError: If required columns are missing, values are NaN/non-numeric,
            prices are non-positive, OHLC bounds are violated, or no valid bars remain.
    """
    if raw_df is None or raw_df.empty:
        raise MarketDataValidationError("Input OHLCV DataFrame is empty.")

    df = raw_df.copy()

    # If the index is a DatetimeIndex or named Date/Timestamp, reset it to a column
    if isinstance(df.index, pd.DatetimeIndex) or (
        df.index.name and str(df.index.name).lower() in ("date", "timestamp", "datetime")
    ):
        df = df.reset_index()

    # Normalize column names to lowercase strings
    df.columns = [str(col).strip().lower() for col in df.columns]
    if "date" in df.columns and "timestamp" not in df.columns:
        df = df.rename(columns={"date": "timestamp"})
    if "datetime" in df.columns and "timestamp" not in df.columns:
        df = df.rename(columns={"datetime": "timestamp"})

    missing_cols = [col for col in REQUIRED_OHLCV_COLUMNS if col not in df.columns]
    if missing_cols:
        raise MarketDataValidationError(
            f"Missing required OHLCV columns: {missing_cols}. Found: {list(df.columns)}"
        )

    # Retain required columns in canonical order
    df = df[list(REQUIRED_OHLCV_COLUMNS)].copy()

    # 1. Validate and normalize timestamps to UTC
    if df["timestamp"].isna().any():
        raise MarketDataValidationError("OHLCV data contains missing (NaN/NaT) timestamps.")

    try:
        parsed_timestamps = pd.to_datetime(df["timestamp"], utc=True, errors="raise")
    except Exception as exc:
        raise MarketDataValidationError(
            f"Failed to parse 'timestamp' column as UTC datetimes: {exc}"
        ) from exc

    if parsed_timestamps.isna().any():
        raise MarketDataValidationError("OHLCV data contains unparseable timestamps.")

    df["timestamp"] = parsed_timestamps

    # 2. Deduplicate timestamps and sort chronologically
    initial_rows = len(df)
    df = df.drop_duplicates(subset=["timestamp"], keep="first")
    duplicates_removed = initial_rows - len(df)
    df = df.sort_values("timestamp", ascending=True).reset_index(drop=True)

    # 3. Validate numeric columns and missing values
    for col in NUMERIC_COLUMNS:
        if df[col].isna().any():
            raise MarketDataValidationError(
                f"Column '{col}' contains missing (NaN/null) values."
            )
        if isinstance(df[col].dtype, pd.BooleanDtype) or df[col].dtype == bool:
            raise MarketDataValidationError(
                f"Column '{col}' has boolean dtype instead of numeric."
            )
        try:
            df[col] = pd.to_numeric(df[col], errors="raise").astype(np.float64)
        except (ValueError, TypeError) as exc:
            raise MarketDataValidationError(
                f"Column '{col}' contains non-numeric values: {exc}"
            ) from exc

        if not np.isfinite(df[col].to_numpy()).all():
            raise MarketDataValidationError(
                f"Column '{col}' contains infinite (inf/-inf) values."
            )

    # 4. Validate positive prices, non-negative volume, and OHLC consistency
    for col in PRICE_COLUMNS:
        if (df[col] <= 0).any():
            raise MarketDataValidationError(
                f"Price column '{col}' must contain strictly positive values (> 0)."
            )

    if (df["volume"] < 0).any():
        raise MarketDataValidationError(
            "Column 'volume' cannot contain negative values (< 0)."
        )

    if (df["high"] < df["low"]).any():
        raise MarketDataValidationError(
            "Invalid OHLC bar: 'high' cannot be less than 'low'."
        )

    if (df["high"] < df["open"]).any() or (df["high"] < df["close"]).any():
        raise MarketDataValidationError(
            "Invalid OHLC bar: 'high' must be >= both 'open' and 'close'."
        )

    if (df["low"] > df["open"]).any() or (df["low"] > df["close"]).any():
        raise MarketDataValidationError(
            "Invalid OHLC bar: 'low' must be <= both 'open' and 'close'."
        )

    # 5. Enforce point-in-time cutoff if as_of is specified
    rows_filtered_by_as_of = 0
    normalized_as_of: Optional[datetime] = None
    if as_of is not None:
        df, rows_filtered_by_as_of, normalized_as_of = enforce_point_in_time(
            df, as_of=as_of, timestamp_col="timestamp"
        )

    return ValidationReport(
        dataframe=df,
        duplicates_removed=duplicates_removed,
        rows_filtered_by_as_of=rows_filtered_by_as_of,
        normalized_as_of=normalized_as_of,
    )
