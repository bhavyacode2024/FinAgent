"""FRED macroeconomic data interface, point-in-time vintage alignment, and deterministic trends.

Official FRED API Specification Checked:
----------------------------------------
- **Endpoint:** `GET https://api.stlouisfed.org/fred/series/observations`
- **Documentation:** https://fred.stlouisfed.org/docs/api/fred/series_observations.html
- **Authentication:** Requires `api_key` (32-character alphanumeric key loaded from
  `Settings.FRED_API_KEY` via `.env`).
- **Parameters Used:**
  - `series_id`: FRED series identifier (e.g., `FEDFUNDS`, `CPIAUCSL`, `GDPC1`, `UNRATE`, `DGS10`).
  - `file_type="json"`: Requests JSON response instead of the default XML.
  - `observation_start` / `observation_end`: `YYYY-MM-DD` bounds for observation dates.
  - `realtime_end`: Set to `as_of` date (`YYYY-MM-DD`) so FRED only returns vintage values
    known on or before the simulated decision date.
- **Missing Value Convention:** FRED represents missing observations (e.g., market holidays)
  with the literal string `"."`, which is filtered out during ingestion.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
import logging
from typing import Literal, Optional

import httpx
import numpy as np
from pydantic import BaseModel, Field, field_validator

from finagent.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

MacroFrequency = Literal["daily", "weekly", "monthly", "quarterly", "annual"]
MacroCategory = Literal["interest_rates", "inflation", "gdp", "unemployment", "other"]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class MacroDataError(Exception):
    """Base exception for macroeconomic data retrieval and validation errors."""


class MacroDataUnavailableError(MacroDataError):
    """Raised when FRED credentials are unconfigured or the endpoint is unreachable."""


@dataclass(frozen=True)
class MacroSeriesMetadata:
    """Static metadata describing a supported macroeconomic series."""

    series_id: str
    title: str
    category: MacroCategory
    frequency: MacroFrequency
    units: str


DEFAULT_MACRO_SERIES: dict[str, MacroSeriesMetadata] = {
    "FEDFUNDS": MacroSeriesMetadata(
        series_id="FEDFUNDS",
        title="Effective Federal Funds Rate",
        category="interest_rates",
        frequency="monthly",
        units="percent",
    ),
    "DGS10": MacroSeriesMetadata(
        series_id="DGS10",
        title="Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity",
        category="interest_rates",
        frequency="daily",
        units="percent",
    ),
    "CPIAUCSL": MacroSeriesMetadata(
        series_id="CPIAUCSL",
        title="Consumer Price Index for All Urban Consumers: All Items",
        category="inflation",
        frequency="monthly",
        units="index_1982_1984_100",
    ),
    "GDPC1": MacroSeriesMetadata(
        series_id="GDPC1",
        title="Real Gross Domestic Product",
        category="gdp",
        frequency="quarterly",
        units="billions_chained_2017_usd",
    ),
    "UNRATE": MacroSeriesMetadata(
        series_id="UNRATE",
        title="Unemployment Rate",
        category="unemployment",
        frequency="monthly",
        units="percent",
    ),
}


class MacroObservation(BaseModel):
    """Single macroeconomic observation with observation date and publication availability."""

    series_id: str = Field(..., min_length=1, description="FRED series identifier")
    observation_date: date = Field(
        ..., description="Reference economic date of the observation"
    )
    available_at: datetime = Field(
        ...,
        description="UTC timestamp when this observation became publicly available",
    )
    value: float = Field(..., description="Numeric observation value")
    frequency: MacroFrequency = Field(
        default="monthly", description="Native reporting frequency of the series"
    )
    source: str = Field(
        default="FRED",
        min_length=1,
        description="Data source identifier (e.g., 'FRED:FEDFUNDS')",
    )
    is_test_fixture: bool = Field(
        default=False,
        description="Explicit flag marking synthetic/offline test fixtures",
    )

    @field_validator("series_id")
    @classmethod
    def normalize_series_id(cls, value: str) -> str:
        clean = value.strip().upper()
        if not clean:
            raise ValueError("series_id cannot be blank.")
        return clean

    @field_validator("available_at")
    @classmethod
    def normalize_available_at(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @field_validator("value")
    @classmethod
    def validate_finite_value(cls, value: float) -> float:
        if not np.isfinite(value):
            raise ValueError("Macro observation value must be finite.")
        return float(value)


class MacroSeriesSummary(BaseModel):
    """Deterministic descriptive changes and trend statistics for one macroeconomic series."""

    series_id: str
    title: str
    category: MacroCategory
    frequency: MacroFrequency
    units: str
    source: str
    observation_count: int = Field(..., ge=0)
    latest_observation_date: Optional[date] = None
    latest_available_at: Optional[datetime] = None
    latest_value: Optional[float] = None
    previous_value: Optional[float] = None
    period_over_period_change: Optional[float] = Field(
        default=None, description="Latest value minus immediately preceding observation (V_t - V_{t-1})"
    )
    period_over_period_pct_change: Optional[float] = Field(
        default=None, description="(V_t - V_{t-1}) / |V_{t-1}|"
    )
    lookback_change: Optional[float] = Field(
        default=None, description="Change from first aligned observation in window (V_t - V_0)"
    )
    lookback_pct_change: Optional[float] = Field(
        default=None, description="(V_t - V_0) / |V_0|"
    )
    trend_direction: Literal["RISING", "FALLING", "FLAT", "INSUFFICIENT_DATA"]
    future_observations_excluded: int = Field(default=0, ge=0)


class MacroDataProvider(ABC):
    """Abstract interface for retrieving macroeconomic time series."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Unique identifier for the macroeconomic data provider."""

    @abstractmethod
    def fetch_series_observations(
        self,
        series_id: str,
        start_date: date,
        end_date: date,
        as_of: datetime,
    ) -> list[MacroObservation]:
        """Retrieve observations for `series_id` in [start_date, end_date] available as of `as_of`."""


class FREDHttpDataProvider(MacroDataProvider):
    """Official St. Louis Fed FRED API provider (`fred/series/observations`)."""

    BASE_URL = "https://api.stlouisfed.org/fred/series/observations"

    def __init__(
        self,
        api_key: Optional[str] = None,
        timeout_seconds: float = 20.0,
        settings: Optional[Settings] = None,
    ) -> None:
        cfg = settings or get_settings()
        self.api_key = (
            api_key
            if api_key is not None
            else (
                ""
                if cfg.FRED_API_KEY == "your_fred_api_key_here"
                else cfg.FRED_API_KEY
            )
        )
        self.timeout_seconds = timeout_seconds

    @property
    def provider_name(self) -> str:
        return "stlouisfed_fred_api"

    def fetch_series_observations(
        self,
        series_id: str,
        start_date: date,
        end_date: date,
        as_of: datetime,
    ) -> list[MacroObservation]:
        clean_id = series_id.strip().upper()
        if not self.api_key:
            raise MacroDataUnavailableError(
                "FRED_API_KEY is not configured. Set FRED_API_KEY in .env to query live FRED data."
            )

        as_of_utc = _ensure_utc(as_of)
        meta = DEFAULT_MACRO_SERIES.get(
            clean_id,
            MacroSeriesMetadata(
                series_id=clean_id,
                title=clean_id,
                category="other",
                frequency="monthly",
                units="units",
            ),
        )

        params = {
            "series_id": clean_id,
            "api_key": self.api_key,
            "file_type": "json",
            "observation_start": start_date.isoformat(),
            "observation_end": min(end_date, as_of_utc.date()).isoformat(),
            "realtime_end": as_of_utc.date().isoformat(),
            "sort_order": "asc",
        }

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.get(self.BASE_URL, params=params)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as exc:
            raise MacroDataUnavailableError(
                f"FRED HTTP request failed for series '{clean_id}': {exc}"
            ) from exc
        except ValueError as exc:
            raise MacroDataError(
                f"Invalid JSON returned by FRED for series '{clean_id}': {exc}"
            ) from exc

        raw_obs = payload.get("observations", [])
        observations: list[MacroObservation] = []
        for item in raw_obs:
            val_str = str(item.get("value", "")).strip()
            # FRED encodes missing observations as "."
            if not val_str or val_str == ".":
                continue

            obs_date = date.fromisoformat(item["date"])
            realtime_start_str = item.get("realtime_start", item["date"])
            realtime_date = date.fromisoformat(realtime_start_str)
            # Effective availability cannot precede the observation date itself
            effective_pub_date = max(obs_date, realtime_date)
            available_dt = datetime.combine(
                effective_pub_date, time(0, 0, 0), tzinfo=timezone.utc
            )

            observations.append(
                MacroObservation(
                    series_id=clean_id,
                    observation_date=obs_date,
                    available_at=available_dt,
                    value=float(val_str),
                    frequency=meta.frequency,
                    source=f"FRED:{clean_id}",
                    is_test_fixture=False,
                )
            )

        return observations


class InMemoryMacroDataProvider(MacroDataProvider):
    """Offline macroeconomic provider for deterministic unit tests and sample fixtures."""

    def __init__(
        self,
        observations_by_series: Optional[dict[str, list[MacroObservation]]] = None,
        raise_error: Optional[Exception] = None,
        name: str = "offline_macro_fixture_provider",
    ) -> None:
        self._data: dict[str, list[MacroObservation]] = {
            k.strip().upper(): list(v)
            for k, v in (observations_by_series or {}).items()
        }
        self._raise_error = raise_error
        self._name = name

    @property
    def provider_name(self) -> str:
        return self._name

    def fetch_series_observations(
        self,
        series_id: str,
        start_date: date,
        end_date: date,
        as_of: datetime,
    ) -> list[MacroObservation]:
        if self._raise_error is not None:
            raise self._raise_error

        clean_id = series_id.strip().upper()
        all_obs = self._data.get(clean_id, [])
        return [
            obs
            for obs in all_obs
            if start_date <= obs.observation_date <= end_date
        ]


def align_and_summarize_macro_series(
    series_id: str,
    observations: list[MacroObservation],
    as_of: datetime,
    flat_tolerance: float = 1e-9,
) -> tuple[list[MacroObservation], MacroSeriesSummary]:
    """Align observations to `as_of` without look-ahead bias and calculate deterministic trends.

    Enforces:
    1. `obs.available_at <= as_of` (publication availability cutoff)
    2. `obs.observation_date <= as_of.date()` (observation reference date cutoff)
    3. If multiple vintage revisions exist for the same `observation_date` at or before
       `as_of`, retains only the latest available vintage as of `as_of`.
    """
    clean_id = series_id.strip().upper()
    cutoff = _ensure_utc(as_of)

    meta = DEFAULT_MACRO_SERIES.get(
        clean_id,
        MacroSeriesMetadata(
            series_id=clean_id,
            title=clean_id,
            category="other",
            frequency=observations[0].frequency if observations else "monthly",
            units="units",
        ),
    )

    eligible: list[MacroObservation] = []
    future_excluded = 0
    for obs in observations:
        if obs.series_id != clean_id:
            continue
        if obs.available_at <= cutoff and obs.observation_date <= cutoff.date():
            eligible.append(obs)
        else:
            future_excluded += 1

    # Deduplicate revisions for the same observation_date by keeping latest available_at <= cutoff
    eligible.sort(key=lambda o: (o.observation_date, o.available_at))
    by_obs_date: dict[date, MacroObservation] = {}
    for obs in eligible:
        by_obs_date[obs.observation_date] = obs

    aligned = [by_obs_date[d] for d in sorted(by_obs_date.keys())]
    n_obs = len(aligned)
    source_label = aligned[-1].source if aligned else f"FRED:{clean_id}"

    if n_obs == 0:
        return aligned, MacroSeriesSummary(
            series_id=clean_id,
            title=meta.title,
            category=meta.category,
            frequency=meta.frequency,
            units=meta.units,
            source=source_label,
            observation_count=0,
            trend_direction="INSUFFICIENT_DATA",
            future_observations_excluded=future_excluded,
        )

    latest = aligned[-1]
    if n_obs == 1:
        return aligned, MacroSeriesSummary(
            series_id=clean_id,
            title=meta.title,
            category=meta.category,
            frequency=latest.frequency,
            units=meta.units,
            source=source_label,
            observation_count=1,
            latest_observation_date=latest.observation_date,
            latest_available_at=latest.available_at,
            latest_value=latest.value,
            trend_direction="INSUFFICIENT_DATA",
            future_observations_excluded=future_excluded,
        )

    prev = aligned[-2]
    first = aligned[0]

    pop_change = float(latest.value - prev.value)
    pop_pct = (
        float(pop_change / abs(prev.value)) if abs(prev.value) > flat_tolerance else None
    )

    lb_change = float(latest.value - first.value)
    lb_pct = (
        float(lb_change / abs(first.value)) if abs(first.value) > flat_tolerance else None
    )

    if abs(pop_change) <= flat_tolerance and abs(lb_change) <= flat_tolerance:
        trend: Literal["RISING", "FALLING", "FLAT", "INSUFFICIENT_DATA"] = "FLAT"
    elif pop_change > flat_tolerance:
        trend = "RISING"
    elif pop_change < -flat_tolerance:
        trend = "FALLING"
    elif lb_change > flat_tolerance:
        trend = "RISING"
    elif lb_change < -flat_tolerance:
        trend = "FALLING"
    else:
        trend = "FLAT"

    return aligned, MacroSeriesSummary(
        series_id=clean_id,
        title=meta.title,
        category=meta.category,
        frequency=latest.frequency,
        units=meta.units,
        source=source_label,
        observation_count=n_obs,
        latest_observation_date=latest.observation_date,
        latest_available_at=latest.available_at,
        latest_value=latest.value,
        previous_value=prev.value,
        period_over_period_change=pop_change,
        period_over_period_pct_change=pop_pct,
        lookback_change=lb_change,
        lookback_pct_change=lb_pct,
        trend_direction=trend,
        future_observations_excluded=future_excluded,
    )
