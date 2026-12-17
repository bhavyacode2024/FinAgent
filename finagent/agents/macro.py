"""FinAgent Macroeconomic Analyst Agent.

Retrieves and aligns FRED macroeconomic series (interest rates, inflation, GDP,
unemployment) as of a simulated decision timestamp, calculates deterministic
descriptive changes, and produces a structured macroeconomic regime report.
"""

from datetime import date, datetime, timezone
import json
import logging
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from finagent.agents.llm import (
    LLMError,
    LLMProvider,
    UnconfiguredLLMProvider,
)
from finagent.data.fred import (
    FREDHttpDataProvider,
    MacroDataError,
    MacroDataProvider,
    MacroObservation,
    MacroSeriesSummary,
    align_and_summarize_macro_series,
)

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class MacroAnalysisInput(BaseModel):
    """Typed input schema for the Macro Agent."""

    as_of: datetime = Field(
        ...,
        description="Simulated decision timestamp (UTC). Future releases/revisions are excluded.",
    )
    start_date: date = Field(..., description="Start of the macroeconomic lookback window")
    end_date: date = Field(..., description="End of the macroeconomic lookback window")
    series_ids: list[str] = Field(
        default_factory=lambda: ["FEDFUNDS", "CPIAUCSL", "GDPC1", "UNRATE"],
        min_length=1,
        description="FRED series IDs to analyze",
    )

    @field_validator("as_of")
    @classmethod
    def normalize_as_of(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @field_validator("series_ids")
    @classmethod
    def normalize_series_ids(cls, values: list[str]) -> list[str]:
        cleaned = [v.strip().upper() for v in values if v.strip()]
        if not cleaned:
            raise ValueError("series_ids must contain at least one valid series identifier.")
        return list(dict.fromkeys(cleaned))

    @model_validator(mode="after")
    def validate_date_ordering(self) -> "MacroAnalysisInput":
        if self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class MacroRegimeInterpretation(BaseModel):
    """Qualitative macroeconomic regime synthesis separated from deterministic figures."""

    overall_regime_summary: str = Field(
        ..., min_length=1, description="High-level macroeconomic regime overview"
    )
    rates_and_monetary_policy_view: str = Field(
        ..., min_length=1, description="Assessment of interest rates and monetary policy trend"
    )
    inflation_and_growth_view: str = Field(
        ..., min_length=1, description="Assessment of inflation trajectory and GDP growth"
    )
    labor_market_view: str = Field(
        ..., min_length=1, description="Assessment of unemployment and labor conditions"
    )
    key_macro_risks: list[str] = Field(
        default_factory=list, description="Key macroeconomic tail risks or headwinds"
    )
    cited_series_ids: list[str] = Field(
        default_factory=list, description="Verified FRED series IDs supporting the analysis"
    )
    regime_classification: Literal[
        "EXPANSIONARY",
        "RESTRICTIVE",
        "STAGFLATIONARY",
        "CONTRACTIONARY",
        "MIXED",
        "INSUFFICIENT_DATA",
    ] = Field(..., description="Classified macroeconomic regime")
    risk_context_signal: Literal[
        "SUPPORTIVE", "NEUTRAL", "CAUTIOUS", "INSUFFICIENT_DATA"
    ] = Field(
        ..., description="Macro risk adjustment context for downstream portfolio synthesis"
    )
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Confidence score in [0.0, 1.0]"
    )
    uncertainty_level: Literal["LOW", "MODERATE", "HIGH"] = Field(
        ..., description="Uncertainty level based on series coverage and publication lags"
    )
    uncertainty_reasons: list[str] = Field(
        default_factory=list, description="Explicit reasons for macroeconomic uncertainty"
    )


class MacroAnalysisReport(BaseModel):
    """Structured output report from the Macro Agent."""

    agent_name: str = "macro_agent"
    as_of_timestamp: datetime
    contains_test_fixtures: bool = Field(
        ..., description="True if any aligned observation is marked `is_test_fixture=True`"
    )
    series_summaries: dict[str, MacroSeriesSummary] = Field(
        ..., description="Deterministic descriptive changes and trends keyed by series_id"
    )
    regime_interpretation: MacroRegimeInterpretation
    supporting_sources: list[str]
    data_provider_used: str
    llm_provider_used: str
    data_degraded: bool = Field(
        default=False,
        description="True if one or more series could not be retrieved from the data provider",
    )
    llm_degraded: bool = Field(
        default=False,
        description="True if LLM synthesis failed/was unavailable and deterministic fallback was used",
    )
    warnings: list[str] = Field(default_factory=list)


MACRO_SYSTEM_PROMPT = """You are the FinAgent Macroeconomic Analyst.
You analyze deterministically aligned FRED macroeconomic series summaries (rates, inflation, GDP, unemployment).

STRICT RULES:
1. Never invent, alter, or recalculate observation values or percentage changes.
2. Cite ONLY `series_id` strings present in `series_summaries`.
3. Treat macroeconomic indicators as broad regime context and risk adjustment, not as direct causal predictors of single-stock moves.
4. Reflect any missing series, low observation counts, or publication lags in `uncertainty_level` and `uncertainty_reasons`.
5. Respond ONLY with a valid JSON object matching the MacroRegimeInterpretation schema."""


class MacroAgent:
    """Macroeconomic research agent combining FRED series alignment with regime synthesis."""

    def __init__(
        self,
        data_provider: Optional[MacroDataProvider] = None,
        llm_provider: Optional[LLMProvider] = None,
    ) -> None:
        self.data_provider: MacroDataProvider = data_provider or FREDHttpDataProvider()
        self.llm_provider: LLMProvider = llm_provider or UnconfiguredLLMProvider()

    def analyze(self, analysis_input: MacroAnalysisInput) -> MacroAnalysisReport:
        """Retrieve, align, and summarize macroeconomic series as of `as_of`."""
        warnings: list[str] = []
        as_of = analysis_input.as_of
        series_summaries: dict[str, MacroSeriesSummary] = {}
        supporting_sources_set: set[str] = set()
        contains_fixtures = False
        data_degraded = False

        for series_id in analysis_input.series_ids:
            try:
                raw_obs = self.data_provider.fetch_series_observations(
                    series_id=series_id,
                    start_date=analysis_input.start_date,
                    end_date=analysis_input.end_date,
                    as_of=as_of,
                )
            except MacroDataError as exc:
                logger.warning(
                    "Macro data provider '%s' failed for series %s: %s",
                    self.data_provider.provider_name,
                    series_id,
                    exc,
                )
                data_degraded = True
                warnings.append(f"Failed to retrieve series '{series_id}': {exc}")
                raw_obs = []

            aligned_obs, summary = align_and_summarize_macro_series(
                series_id=series_id,
                observations=raw_obs,
                as_of=as_of,
            )
            series_summaries[series_id] = summary

            if summary.future_observations_excluded > 0:
                warnings.append(
                    f"Excluded {summary.future_observations_excluded} future observation(s) "
                    f"for '{series_id}' published after as_of={as_of.isoformat()}."
                )

            if aligned_obs:
                supporting_sources_set.add(summary.source)
                if any(o.is_test_fixture for o in aligned_obs):
                    contains_fixtures = True

        if contains_fixtures:
            warnings.append(
                "Macroeconomic dataset contains test fixture observations (`is_test_fixture=True`)."
            )

        available_series_ids = {
            sid for sid, s in series_summaries.items() if s.observation_count > 0
        }

        # Generate regime interpretation via LLM or deterministic fallback
        llm_degraded = False
        user_prompt = json.dumps(
            {
                "as_of": as_of.isoformat(),
                "series_summaries": {
                    k: v.model_dump(mode="json") for k, v in series_summaries.items()
                },
            },
            indent=2,
        )

        if not available_series_ids:
            llm_degraded = True
            warnings.append(
                f"No macroeconomic observations available as of {as_of.isoformat()}."
            )
            interpretation = self._build_fallback_interpretation(
                series_summaries=series_summaries,
                data_degraded=data_degraded,
            )
        else:
            try:
                interpretation = self.llm_provider.generate_structured(
                    system_prompt=MACRO_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    response_model=MacroRegimeInterpretation,
                )
                interpretation = self._sanitize_series_citations(
                    interpretation=interpretation,
                    allowed_ids=available_series_ids,
                    warnings=warnings,
                )
            except LLMError as exc:
                logger.info(
                    "Using deterministic macro fallback (LLM '%s': %s)",
                    self.llm_provider.provider_name,
                    exc,
                )
                llm_degraded = True
                warnings.append(f"LLM macro regime fallback used: {exc}")
                interpretation = self._build_fallback_interpretation(
                    series_summaries=series_summaries,
                    data_degraded=data_degraded,
                )

        return MacroAnalysisReport(
            as_of_timestamp=as_of,
            contains_test_fixtures=contains_fixtures,
            series_summaries=series_summaries,
            regime_interpretation=interpretation,
            supporting_sources=sorted(supporting_sources_set),
            data_provider_used=self.data_provider.provider_name,
            llm_provider_used=self.llm_provider.provider_name,
            data_degraded=data_degraded,
            llm_degraded=llm_degraded,
            warnings=warnings,
        )

    @staticmethod
    def _sanitize_series_citations(
        interpretation: MacroRegimeInterpretation,
        allowed_ids: set[str],
        warnings: list[str],
    ) -> MacroRegimeInterpretation:
        """Remove any unverified series_id citations from LLM output."""
        valid: list[str] = []
        removed: list[str] = []
        for sid in interpretation.cited_series_ids:
            norm = sid.strip().upper()
            if norm in allowed_ids:
                if norm not in valid:
                    valid.append(norm)
            else:
                removed.append(sid)

        if removed:
            warnings.append(
                f"Removed unverified macro series citation(s) from LLM output: {removed}"
            )
        return interpretation.model_copy(update={"cited_series_ids": valid})

    @staticmethod
    def _build_fallback_interpretation(
        series_summaries: dict[str, MacroSeriesSummary],
        data_degraded: bool,
    ) -> MacroRegimeInterpretation:
        """Construct a deterministic macroeconomic summary when LLM is unavailable."""
        available = [s for s in series_summaries.values() if s.observation_count > 0]
        missing = [s.series_id for s in series_summaries.values() if s.observation_count == 0]

        uncertainty_reasons: list[str] = [
            "LLM service unavailable; macroeconomic regime derived from deterministic rules."
        ]
        if data_degraded:
            uncertainty_reasons.append("One or more FRED series requests failed.")
        if missing:
            uncertainty_reasons.append(f"Missing observations for series: {missing}")

        if not available:
            return MacroRegimeInterpretation(
                overall_regime_summary="No macroeconomic observations available as of decision timestamp.",
                rates_and_monetary_policy_view="Interest rate observations unavailable.",
                inflation_and_growth_view="Inflation and GDP observations unavailable.",
                labor_market_view="Unemployment observations unavailable.",
                key_macro_risks=["Missing macroeconomic data coverage"],
                cited_series_ids=[],
                regime_classification="INSUFFICIENT_DATA",
                risk_context_signal="INSUFFICIENT_DATA",
                confidence=0.0,
                uncertainty_level="HIGH",
                uncertainty_reasons=uncertainty_reasons,
            )

        def _describe_series(s: MacroSeriesSummary) -> str:
            if s.latest_value is None:
                return f"{s.series_id}: no observations"
            if s.period_over_period_change is not None:
                return (
                    f"{s.series_id} ({s.frequency}) latest={s.latest_value:.2f} "
                    f"(as of {s.latest_observation_date}, Δ={s.period_over_period_change:+.2f}, "
                    f"trend={s.trend_direction})"
                )
            return f"{s.series_id} ({s.frequency}) latest={s.latest_value:.2f} (1 observation)"

        rates = [s for s in available if s.category == "interest_rates"]
        inflation = [s for s in available if s.category == "inflation"]
        gdp = [s for s in available if s.category == "gdp"]
        labor = [s for s in available if s.category == "unemployment"]

        rates_view = (
            "; ".join(_describe_series(s) for s in rates)
            if rates
            else "No interest rate series available."
        )
        inf_gdp_parts = [_describe_series(s) for s in (inflation + gdp)]
        inf_gdp_view = (
            "; ".join(inf_gdp_parts)
            if inf_gdp_parts
            else "No inflation or GDP series available."
        )
        labor_view = (
            "; ".join(_describe_series(s) for s in labor)
            if labor
            else "No labor market series available."
        )

        # Deterministic regime heuristic
        rates_rising = any(s.trend_direction == "RISING" for s in rates)
        gdp_rising = any(s.trend_direction == "RISING" for s in gdp)
        gdp_falling = any(s.trend_direction == "FALLING" for s in gdp)
        unrate_rising = any(s.trend_direction == "RISING" for s in labor)

        risks: list[str] = []
        if rates_rising:
            risks.append("Tightening interest rate trend")
        if gdp_falling or unrate_rising:
            risks.append("Slowing economic growth or rising unemployment")

        if gdp_rising and not rates_rising and not unrate_rising:
            regime: Literal[
                "EXPANSIONARY",
                "RESTRICTIVE",
                "STAGFLATIONARY",
                "CONTRACTIONARY",
                "MIXED",
                "INSUFFICIENT_DATA",
            ] = "EXPANSIONARY"
            risk_sig: Literal["SUPPORTIVE", "NEUTRAL", "CAUTIOUS", "INSUFFICIENT_DATA"] = (
                "SUPPORTIVE"
            )
        elif rates_rising and (gdp_falling or unrate_rising):
            regime = "CONTRACTIONARY"
            risk_sig = "CAUTIOUS"
        elif rates_rising:
            regime = "RESTRICTIVE"
            risk_sig = "CAUTIOUS"
        else:
            regime = "MIXED"
            risk_sig = "NEUTRAL"

        overall = (
            f"Evaluated {len(available)} macroeconomic series across frequencies "
            f"{sorted({s.frequency for s in available})}; classified regime as {regime}."
        )

        uncertainty: Literal["LOW", "MODERATE", "HIGH"] = (
            "MODERATE" if not missing and not data_degraded else "HIGH"
        )

        return MacroRegimeInterpretation(
            overall_regime_summary=overall,
            rates_and_monetary_policy_view=rates_view,
            inflation_and_growth_view=inf_gdp_view,
            labor_market_view=labor_view,
            key_macro_risks=risks,
            cited_series_ids=[s.series_id for s in available],
            regime_classification=regime,
            risk_context_signal=risk_sig,
            confidence=0.60 if uncertainty == "MODERATE" else 0.30,
            uncertainty_level=uncertainty,
            uncertainty_reasons=uncertainty_reasons,
        )
