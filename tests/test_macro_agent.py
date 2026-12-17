"""Unit tests for the FinAgent Macro Agent, FRED data provider,
point-in-time vintage alignment, and deterministic trend calculations.
"""

from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from finagent.agents import (
    CallableMockLLMProvider,
    MacroAgent,
    MacroAnalysisInput,
)
from finagent.data import (
    FREDHttpDataProvider,
    InMemoryMacroDataProvider,
    MacroDataUnavailableError,
    MacroObservation,
    align_and_summarize_macro_series,
)


def _sample_offline_macro_observations() -> dict[str, list[MacroObservation]]:
    """Clearly labelled synthetic macroeconomic observations for offline unit tests."""
    return {
        "FEDFUNDS": [
            MacroObservation(
                series_id="FEDFUNDS",
                observation_date=date(2024, 11, 1),
                available_at=datetime(2024, 12, 2, 0, 0, 0, tzinfo=timezone.utc),
                value=4.60,
                frequency="monthly",
                source="SYNTH_FRED_FIXTURE:FEDFUNDS",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="FEDFUNDS",
                observation_date=date(2024, 12, 1),
                available_at=datetime(2025, 1, 2, 0, 0, 0, tzinfo=timezone.utc),
                value=4.48,
                frequency="monthly",
                source="SYNTH_FRED_FIXTURE:FEDFUNDS",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="FEDFUNDS",
                observation_date=date(2025, 1, 1),
                available_at=datetime(2025, 2, 3, 0, 0, 0, tzinfo=timezone.utc),
                value=4.33,
                frequency="monthly",
                source="SYNTH_FRED_FIXTURE:FEDFUNDS",
                is_test_fixture=True,
            ),
        ],
        "CPIAUCSL": [
            MacroObservation(
                series_id="CPIAUCSL",
                observation_date=date(2024, 11, 1),
                available_at=datetime(2024, 12, 11, 13, 30, 0, tzinfo=timezone.utc),
                value=316.0,
                frequency="monthly",
                source="SYNTH_FRED_FIXTURE:CPIAUCSL",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="CPIAUCSL",
                observation_date=date(2024, 12, 1),
                available_at=datetime(2025, 1, 15, 13, 30, 0, tzinfo=timezone.utc),
                value=317.6,
                frequency="monthly",
                source="SYNTH_FRED_FIXTURE:CPIAUCSL",
                is_test_fixture=True,
            ),
            # January 2025 CPI released on 2025-02-12 (after a 2025-02-05 decision time!)
            MacroObservation(
                series_id="CPIAUCSL",
                observation_date=date(2025, 1, 1),
                available_at=datetime(2025, 2, 12, 13, 30, 0, tzinfo=timezone.utc),
                value=319.0,
                frequency="monthly",
                source="SYNTH_FRED_FIXTURE:CPIAUCSL",
                is_test_fixture=True,
            ),
        ],
        "GDPC1": [
            MacroObservation(
                series_id="GDPC1",
                observation_date=date(2024, 7, 1),
                available_at=datetime(2024, 10, 30, 12, 30, 0, tzinfo=timezone.utc),
                value=23_200.0,
                frequency="quarterly",
                source="SYNTH_FRED_FIXTURE:GDPC1",
                is_test_fixture=True,
            ),
            # Advance Q4 GDP release on 2025-01-30
            MacroObservation(
                series_id="GDPC1",
                observation_date=date(2024, 10, 1),
                available_at=datetime(2025, 1, 30, 13, 30, 0, tzinfo=timezone.utc),
                value=23_500.0,
                frequency="quarterly",
                source="SYNTH_FRED_FIXTURE:GDPC1",
                is_test_fixture=True,
            ),
            # Second revision of Q4 GDP published later on 2025-02-27 (future revision!)
            MacroObservation(
                series_id="GDPC1",
                observation_date=date(2024, 10, 1),
                available_at=datetime(2025, 2, 27, 13, 30, 0, tzinfo=timezone.utc),
                value=23_545.0,
                frequency="quarterly",
                source="SYNTH_FRED_FIXTURE:GDPC1",
                is_test_fixture=True,
            ),
        ],
        "UNRATE": [
            MacroObservation(
                series_id="UNRATE",
                observation_date=date(2024, 11, 1),
                available_at=datetime(2024, 12, 6, 13, 30, 0, tzinfo=timezone.utc),
                value=4.2,
                frequency="monthly",
                source="SYNTH_FRED_FIXTURE:UNRATE",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id="UNRATE",
                observation_date=date(2024, 12, 1),
                available_at=datetime(2025, 1, 10, 13, 30, 0, tzinfo=timezone.utc),
                value=4.1,
                frequency="monthly",
                source="SYNTH_FRED_FIXTURE:UNRATE",
                is_test_fixture=True,
            ),
        ],
    }


# ---------------------------------------------------------------------------
# 1. Point-in-Time Alignment & Vintage Revision Handling Tests
# ---------------------------------------------------------------------------


def test_point_in_time_alignment_excludes_future_releases_and_future_revisions() -> None:
    """Verify observations or revisions published after `as_of` are strictly excluded."""
    obs_map = _sample_offline_macro_observations()

    # Decision time: 2025-02-05 UTC
    # - CPIAUCSL 2025-01-01 was published on 2025-02-12 -> must be excluded!
    # - GDPC1 2024-10-01 had advance release on 2025-01-30 (23,500.0) and revision on 2025-02-27 (23,545.0)
    #   -> as of 2025-02-05, must use 23,500.0 and exclude the 2025-02-27 revision!
    as_of = datetime(2025, 2, 5, 18, 0, 0, tzinfo=timezone.utc)

    aligned_cpi, cpi_summary = align_and_summarize_macro_series(
        "CPIAUCSL", obs_map["CPIAUCSL"], as_of=as_of
    )
    assert len(aligned_cpi) == 2
    assert cpi_summary.future_observations_excluded == 1
    assert cpi_summary.latest_observation_date == date(2024, 12, 1)
    assert np.isclose(cpi_summary.latest_value or 0.0, 317.6)

    aligned_gdp, gdp_summary = align_and_summarize_macro_series(
        "GDPC1", obs_map["GDPC1"], as_of=as_of
    )
    assert len(aligned_gdp) == 2
    assert gdp_summary.future_observations_excluded == 1
    assert np.isclose(gdp_summary.latest_value or 0.0, 23_500.0)
    assert np.isclose(gdp_summary.period_over_period_change or 0.0, 300.0)
    assert gdp_summary.trend_direction == "RISING"


# ---------------------------------------------------------------------------
# 2. Deterministic Descriptive Changes & Trend Direction Tests
# ---------------------------------------------------------------------------


def test_deterministic_changes_and_trends_exact_values() -> None:
    """Verify exact period-over-period and lookback changes on FEDFUNDS fixture."""
    obs_map = _sample_offline_macro_observations()
    as_of = datetime(2025, 2, 5, 18, 0, 0, tzinfo=timezone.utc)

    _, summary = align_and_summarize_macro_series(
        "FEDFUNDS", obs_map["FEDFUNDS"], as_of=as_of
    )

    assert summary.observation_count == 3
    assert summary.frequency == "monthly"
    assert summary.category == "interest_rates"
    assert np.isclose(summary.latest_value or 0.0, 4.33)
    assert np.isclose(summary.previous_value or 0.0, 4.48)
    # Period-over-period change: 4.33 - 4.48 = -0.15
    assert np.isclose(summary.period_over_period_change or 0.0, -0.15, rtol=1e-12)
    assert np.isclose(
        summary.period_over_period_pct_change or 0.0, -0.15 / 4.48, rtol=1e-12
    )
    # Lookback change across window: 4.33 - 4.60 = -0.27
    assert np.isclose(summary.lookback_change or 0.0, -0.27, rtol=1e-12)
    assert summary.trend_direction == "FALLING"


# ---------------------------------------------------------------------------
# 3. Official FRED API Provider Specification & Missing Key / "." Value Tests
# ---------------------------------------------------------------------------


def test_fred_http_provider_missing_api_key_raises_unavailable() -> None:
    """Verify FREDHttpDataProvider raises MacroDataUnavailableError when key is empty."""
    provider = FREDHttpDataProvider(api_key="")
    with pytest.raises(MacroDataUnavailableError, match="FRED_API_KEY is not configured"):
        provider.fetch_series_observations(
            series_id="FEDFUNDS",
            start_date=date(2024, 1, 1),
            end_date=date(2025, 1, 1),
            as_of=datetime(2025, 1, 15, tzinfo=timezone.utc),
        )


def test_fred_http_provider_parses_official_json_and_skips_missing_dots() -> None:
    """Verify FREDHttpDataProvider parses FRED JSON and ignores '.' missing value markers."""
    official_fred_json = {
        "realtime_start": "2025-02-01",
        "realtime_end": "2025-02-01",
        "observation_start": "2025-01-01",
        "observation_end": "2025-02-01",
        "units": "lin",
        "output_type": 1,
        "file_type": "json",
        "order_by": "observation_date",
        "sort_order": "asc",
        "count": 3,
        "offset": 0,
        "limit": 100000,
        "observations": [
            {
                "realtime_start": "2025-01-03",
                "realtime_end": "9999-12-31",
                "date": "2025-01-01",
                "value": ".",  # Holiday / missing observation in FRED
            },
            {
                "realtime_start": "2025-01-03",
                "realtime_end": "9999-12-31",
                "date": "2025-01-02",
                "value": "4.56",
            },
        ],
    }

    mock_response = MagicMock()
    mock_response.json.return_value = official_fred_json
    mock_response.raise_for_status.return_value = None

    with patch("finagent.data.fred.httpx.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.get.return_value = mock_response
        mock_client_cls.return_value.__enter__.return_value = mock_client

        provider = FREDHttpDataProvider(api_key="test_dummy_key_32_chars_00000000")
        observations = provider.fetch_series_observations(
            series_id="DGS10",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 10),
            as_of=datetime(2025, 2, 1, tzinfo=timezone.utc),
        )

    assert len(observations) == 1
    assert observations[0].series_id == "DGS10"
    assert observations[0].observation_date == date(2025, 1, 2)
    assert observations[0].available_at == datetime(2025, 1, 3, 0, 0, 0, tzinfo=timezone.utc)
    assert np.isclose(observations[0].value, 4.56)
    assert observations[0].frequency == "daily"


# ---------------------------------------------------------------------------
# 4. MacroAgent End-to-End Offline Integration & Citation Sanitization Tests
# ---------------------------------------------------------------------------


def test_macro_agent_with_offline_fixtures_and_llm_citation_sanitization() -> None:
    """Verify MacroAgent aligns multi-frequency series, sanitizes citations, and tracks fixtures."""
    provider = InMemoryMacroDataProvider(_sample_offline_macro_observations())
    mock_llm = CallableMockLLMProvider(
        name="mock_macro_llm",
        response_payload={
            "overall_regime_summary": "Easing policy rates alongside steady GDP growth and low unemployment.",
            "rates_and_monetary_policy_view": "FEDFUNDS declined 15 bps to 4.33%.",
            "inflation_and_growth_view": "CPI rose modestly to 317.6 while real GDP expanded to 23,500B.",
            "labor_market_view": "Unemployment edged down to 4.1%.",
            "key_macro_risks": ["Sticky services inflation"],
            "cited_series_ids": [
                "FEDFUNDS",
                "CPIAUCSL",
                "GDPC1",
                "UNRATE",
                "FAKE_SERIES_XYZ",  # Must be stripped!
            ],
            "regime_classification": "EXPANSIONARY",
            "risk_context_signal": "SUPPORTIVE",
            "confidence": 0.80,
            "uncertainty_level": "LOW",
            "uncertainty_reasons": [],
        },
    )

    agent = MacroAgent(data_provider=provider, llm_provider=mock_llm)
    report = agent.analyze(
        MacroAnalysisInput(
            as_of=datetime(2025, 2, 5, 18, 0, 0, tzinfo=timezone.utc),
            start_date=date(2024, 7, 1),
            end_date=date(2025, 2, 5),
            series_ids=["FEDFUNDS", "CPIAUCSL", "GDPC1", "UNRATE"],
        )
    )

    assert report.contains_test_fixtures is True
    assert report.data_degraded is False
    assert report.llm_degraded is False
    assert set(report.series_summaries.keys()) == {
        "FEDFUNDS",
        "CPIAUCSL",
        "GDPC1",
        "UNRATE",
    }
    assert "FAKE_SERIES_XYZ" not in report.regime_interpretation.cited_series_ids
    assert len(report.regime_interpretation.cited_series_ids) == 4
    assert any("Removed unverified macro series citation" in w for w in report.warnings)


def test_macro_agent_graceful_degradation_when_credentials_and_llm_unavailable() -> None:
    """Verify MacroAgent degrades cleanly when FRED_API_KEY and LLM are unconfigured."""
    unconfigured_fred = FREDHttpDataProvider(api_key="")
    agent = MacroAgent(data_provider=unconfigured_fred)

    report = agent.analyze(
        MacroAnalysisInput(
            as_of=datetime(2025, 2, 5, 18, 0, 0, tzinfo=timezone.utc),
            start_date=date(2024, 7, 1),
            end_date=date(2025, 2, 5),
            series_ids=["FEDFUNDS", "CPIAUCSL"],
        )
    )

    assert report.data_degraded is True
    assert report.llm_degraded is True
    assert report.regime_interpretation.regime_classification == "INSUFFICIENT_DATA"
    assert report.regime_interpretation.risk_context_signal == "INSUFFICIENT_DATA"
    assert report.regime_interpretation.uncertainty_level == "HIGH"
    assert any("FRED_API_KEY is not configured" in w for w in report.warnings)
