"""Local CSV provider for offline testing and frozen dataset evaluation."""

from datetime import date, datetime, time, timezone
from pathlib import Path

import pandas as pd

from finagent.data.providers.base import EmptyMarketDataError, MarketDataProvider


class CSVMarketDataProvider(MarketDataProvider):
    """Loads historical OHLCV bars from a local CSV file.

    Used for deterministic offline unit tests and reproducible experiments
    without requiring live network calls.
    """

    def __init__(
        self,
        csv_path: Path | str,
        source_label: str = "offline_test_csv",
    ) -> None:
        self.csv_path = Path(csv_path)
        self._source_label = source_label

    @property
    def provider_name(self) -> str:
        return self._source_label

    def fetch_ohlcv(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:
        """Load OHLCV bars for `symbol` within [start_date, end_date] from CSV."""
        if not self.csv_path.exists():
            raise FileNotFoundError(f"CSV market data file not found: {self.csv_path}")

        clean_symbol = symbol.strip().upper()
        df = pd.read_csv(self.csv_path)
        df.columns = [str(c).strip().lower() for c in df.columns]

        if "symbol" in df.columns:
            df = df[df["symbol"].astype(str).str.upper() == clean_symbol].copy()

        if "date" in df.columns and "timestamp" not in df.columns:
            df = df.rename(columns={"date": "timestamp"})

        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)

        start_ts = pd.Timestamp(
            datetime.combine(start_date, time(0, 0, 0), tzinfo=timezone.utc)
        )
        end_ts = pd.Timestamp(
            datetime.combine(end_date, time(23, 59, 59, 999999), tzinfo=timezone.utc)
        )

        mask = (df["timestamp"] >= start_ts) & (df["timestamp"] <= end_ts)
        filtered = df.loc[mask].copy().reset_index(drop=True)

        if filtered.empty:
            raise EmptyMarketDataError(
                f"No records found for symbol '{clean_symbol}' in [{start_date}, {end_date}] "
                f"within {self.csv_path}"
            )

        filtered["symbol"] = clean_symbol
        required_cols = ["timestamp", "symbol", "open", "high", "low", "close", "volume"]
        return filtered[required_cols].copy()
