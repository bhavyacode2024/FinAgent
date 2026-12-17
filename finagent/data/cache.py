"""Local disk cache for historical OHLCV market data."""

from datetime import date, datetime
import json
import logging
from pathlib import Path
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)


class LocalMarketDataCache:
    """Disk-backed cache storing OHLCV DataFrames and fetch timestamps."""

    def __init__(self, cache_dir: Path | str = Path("data/cache/market")) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _get_paths(
        self,
        provider_name: str,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> tuple[Path, Path]:
        safe_provider = provider_name.strip().lower().replace("/", "_")
        safe_symbol = symbol.strip().upper().replace("/", "_")
        stem = (
            f"{safe_provider}_{safe_symbol}_"
            f"{start_date.isoformat()}_{end_date.isoformat()}"
        )
        csv_path = self.cache_dir / f"{stem}.csv"
        meta_path = self.cache_dir / f"{stem}.meta.json"
        return csv_path, meta_path

    def get(
        self,
        provider_name: str,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> Optional[tuple[pd.DataFrame, datetime]]:
        """Retrieve cached OHLCV DataFrame and original fetch timestamp if present."""
        csv_path, meta_path = self._get_paths(
            provider_name, symbol, start_date, end_date
        )
        if not csv_path.exists() or not meta_path.exists():
            return None

        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            fetched_at = datetime.fromisoformat(meta["fetched_at"])
            df = pd.read_csv(csv_path)
            df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
            logger.debug("Cache hit for %s (%s)", symbol, csv_path.name)
            return df, fetched_at
        except Exception as exc:
            logger.warning(
                "Corrupted cache entry for %s (%s), ignoring: %s",
                symbol,
                csv_path.name,
                exc,
            )
            return None

    def put(
        self,
        provider_name: str,
        symbol: str,
        start_date: date,
        end_date: date,
        df: pd.DataFrame,
        fetched_at: datetime,
    ) -> Path:
        """Persist OHLCV DataFrame and metadata to the local cache directory."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        csv_path, meta_path = self._get_paths(
            provider_name, symbol, start_date, end_date
        )

        # Save only canonical OHLCV columns to cache so derived metrics are computed fresh
        cols_to_save = ["timestamp", "open", "high", "low", "close", "volume"]
        df[cols_to_save].to_csv(csv_path, index=False)

        meta = {
            "provider": provider_name,
            "symbol": symbol.upper(),
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "fetched_at": fetched_at.isoformat(),
            "row_count": len(df),
        }
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return csv_path
