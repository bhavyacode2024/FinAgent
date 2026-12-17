"""FinAgent Technical Analyst Agent.

Uses the existing MarketDataService interface and deterministic Python indicator
functions (SMA, EMA, RSI, MACD, Momentum, Realized Volatility) to produce
structured technical features and an interpretable signal.
"""

from datetime import date, datetime, timezone
import json
import logging
from typing import Literal, Optional

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from finagent.agents.llm import (
    LLMError,
    LLMProvider,
    UnconfiguredLLMProvider,
)
from finagent.agents.technical_indicators import (
    TechnicalIndicatorParams,
    VerifiedTechnicalFeatures,
    compute_technical_features,
)
from finagent.data.service import MarketDataService

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class TechnicalAnalysisInput(BaseModel):
    """Typed input schema for the Technical Agent.

    Supports either loading historical OHLCV bars via `MarketDataService` using
    (`start_date`, `end_date`) or passing a pre-loaded `ohlcv_dataframe`.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    symbol: str = Field(..., min_length=1, description="Ticker symbol (e.g., 'AAPL')")
    as_of: datetime = Field(
        ...,
        description="Simulated decision timestamp (UTC). Bars after `as_of` are strictly excluded.",
    )
    start_date: Optional[date] = Field(
        default=None, description="Start date when querying MarketDataService"
    )
    end_date: Optional[date] = Field(
        default=None, description="End date when querying MarketDataService"
    )
    ohlcv_dataframe: Optional[pd.DataFrame] = Field(
        default=None, description="Optional pre-loaded OHLCV DataFrame"
    )
    data_source_label: str = Field(
        default="direct_dataframe",
        description="Source label recorded when `ohlcv_dataframe` is passed directly",
    )
    parameters: TechnicalIndicatorParams = Field(
        default_factory=TechnicalIndicatorParams,
        description="Window and span parameters for indicator calculations",
    )

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        clean = value.strip().upper()
        if not clean:
            raise ValueError("Symbol cannot be blank.")
        return clean

    @field_validator("as_of")
    @classmethod
    def normalize_as_of(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @model_validator(mode="after")
    def verify_data_source_configuration(self) -> "TechnicalAnalysisInput":
        has_df = self.ohlcv_dataframe is not None
        has_dates = self.start_date is not None and self.end_date is not None
        if not has_df and not has_dates:
            raise ValueError(
                "Provide either `ohlcv_dataframe` or both (`start_date`, `end_date`)."
            )
        if has_dates and self.end_date < self.start_date:  # type: ignore[operator]
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class TechnicalExplanation(BaseModel):
    """Narrative interpretation restricted strictly to explaining pre-calculated indicators.

    Contains no numerical indicator fields so an LLM cannot invent or overwrite
    verified Python indicator values.
    """

    trend_summary: str = Field(
        ..., min_length=1, description="Explanation of price relative to SMA/EMA trend"
    )
    momentum_and_oscillator_summary: str = Field(
        ..., min_length=1, description="Explanation of RSI, MACD, and ROC momentum regime"
    )
    volatility_summary: str = Field(
        ..., min_length=1, description="Explanation of realized volatility regime"
    )
    key_observations: list[str] = Field(
        default_factory=list,
        description="Bullet points highlighting specific calculated indicators",
    )
    signal: Literal["BULLISH", "NEUTRAL", "BEARISH", "INSUFFICIENT_DATA"] = Field(
        ..., description="Interpretable directional technical signal"
    )
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Signal confidence in [0.0, 1.0]"
    )
    uncertainty_level: Literal["LOW", "MODERATE", "HIGH"] = Field(
        ..., description="Uncertainty level based on indicator agreement and history length"
    )
    uncertainty_reasons: list[str] = Field(
        default_factory=list,
        description="Reasons for technical uncertainty (e.g., missing long-window indicators)",
    )


class TechnicalAnalysisReport(BaseModel):
    """Structured output report from the Technical Agent."""

    agent_name: str = "technical_agent"
    symbol: str
    as_of_timestamp: datetime
    parameters: TechnicalIndicatorParams
    verified_features: VerifiedTechnicalFeatures
    explanation: TechnicalExplanation
    data_source: str
    llm_provider_used: str
    degraded_mode: bool = Field(
        default=False,
        description="True if LLM explanation was unavailable and deterministic explanation was used",
    )
    warnings: list[str] = Field(default_factory=list)


TECHNICAL_SYSTEM_PROMPT = """You are the FinAgent Technical Analyst.
Your sole responsibility is to explain the pre-calculated technical indicators in `verified_features`.

STRICT RULES:
1. Do NOT calculate, invent, or guess any indicator values. Use only the numbers in `verified_features`.
2. If an indicator in `verified_features` is null/None, explicitly state that historical observations were insufficient to compute it.
3. Explain the combined trend (SMA/EMA), momentum/oscillators (RSI, MACD, ROC), and realized volatility regime.
4. Respond ONLY with a valid JSON object matching the TechnicalExplanation schema."""


class TechnicalAgent:
    """Technical analysis agent combining deterministic Python indicators with structured explanation."""

    def __init__(
        self,
        market_data_service: Optional[MarketDataService] = None,
        llm_provider: Optional[LLMProvider] = None,
    ) -> None:
        self.market_data_service = market_data_service
        self.llm_provider: LLMProvider = llm_provider or UnconfiguredLLMProvider()

    def analyze(self, analysis_input: TechnicalAnalysisInput) -> TechnicalAnalysisReport:
        """Compute deterministic indicators as of `as_of` and produce a TechnicalAnalysisReport."""
        warnings: list[str] = []

        # 1. Obtain OHLCV data via MarketDataService or direct DataFrame
        if analysis_input.ohlcv_dataframe is not None:
            raw_df = analysis_input.ohlcv_dataframe
            data_source = analysis_input.data_source_label
        else:
            service = self.market_data_service or MarketDataService()
            assert analysis_input.start_date is not None
            assert analysis_input.end_date is not None
            market_data = service.get_historical_data(
                symbol=analysis_input.symbol,
                start_date=analysis_input.start_date,
                end_date=analysis_input.end_date,
                as_of=analysis_input.as_of,
            )
            raw_df = market_data.dataframe
            data_source = market_data.provenance.source

        # 2. Compute deterministic technical indicators with strict `as_of` cutoff
        verified_features = compute_technical_features(
            symbol=analysis_input.symbol,
            ohlcv_df=raw_df,
            as_of=analysis_input.as_of,
            params=analysis_input.parameters,
        )

        if verified_features.missing_or_insufficient_indicators:
            warnings.append(
                f"{len(verified_features.missing_or_insufficient_indicators)} indicator(s) "
                "could not be computed due to insufficient historical bars."
            )

        # 3. Generate narrative explanation (via LLM or deterministic fallback)
        degraded_mode = False
        user_prompt = json.dumps(
            {
                "parameters": analysis_input.parameters.model_dump(mode="json"),
                "verified_features": verified_features.model_dump(mode="json"),
            },
            indent=2,
        )

        try:
            explanation = self.llm_provider.generate_structured(
                system_prompt=TECHNICAL_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                response_model=TechnicalExplanation,
            )
            explanation = self._enforce_signal_integrity(
                explanation=explanation,
                verified_features=verified_features,
                warnings=warnings,
            )
        except LLMError as exc:
            logger.info(
                "Using deterministic technical explanation for %s (LLM provider '%s': %s)",
                analysis_input.symbol,
                self.llm_provider.provider_name,
                exc,
            )
            degraded_mode = True
            warnings.append(f"Deterministic technical explanation used: {exc}")
            explanation = self._build_deterministic_explanation(
                verified_features=verified_features,
                params=analysis_input.parameters,
            )

        return TechnicalAnalysisReport(
            symbol=analysis_input.symbol,
            as_of_timestamp=verified_features.as_of_timestamp,
            parameters=analysis_input.parameters,
            verified_features=verified_features,
            explanation=explanation,
            data_source=data_source,
            llm_provider_used=self.llm_provider.provider_name,
            degraded_mode=degraded_mode,
            warnings=warnings,
        )

    @staticmethod
    def _enforce_signal_integrity(
        explanation: TechnicalExplanation,
        verified_features: VerifiedTechnicalFeatures,
        warnings: list[str],
    ) -> TechnicalExplanation:
        """Prevent LLM from claiming a directional signal when data is insufficient."""
        if verified_features.deterministic_signal == "INSUFFICIENT_DATA":
            if explanation.signal != "INSUFFICIENT_DATA":
                warnings.append(
                    f"Overrode LLM signal '{explanation.signal}' to 'INSUFFICIENT_DATA' "
                    "because no technical indicators could be computed."
                )
            return explanation.model_copy(
                update={
                    "signal": "INSUFFICIENT_DATA",
                    "confidence": 0.0,
                    "uncertainty_level": "HIGH",
                }
            )
        return explanation

    @staticmethod
    def _build_deterministic_explanation(
        verified_features: VerifiedTechnicalFeatures,
        params: TechnicalIndicatorParams,
    ) -> TechnicalExplanation:
        """Generate an interpretable explanation directly from calculated indicator values."""
        observations: list[str] = [
            f"Latest close is {verified_features.latest_close:.2f} across "
            f"{verified_features.observation_count} point-in-time observations."
        ]

        # Trend summary
        trend_parts: list[str] = []
        if verified_features.sma_short is not None:
            rel = "above" if verified_features.latest_close > verified_features.sma_short else "below"
            trend_parts.append(
                f"Close ({verified_features.latest_close:.2f}) is {rel} "
                f"SMA({params.sma_short_window})={verified_features.sma_short:.2f}"
            )
        if verified_features.sma_short is not None and verified_features.sma_long is not None:
            cross = (
                "bullish alignment"
                if verified_features.sma_short > verified_features.sma_long
                else "bearish alignment"
            )
            trend_parts.append(
                f"SMA({params.sma_short_window}) vs SMA({params.sma_long_window})="
                f"{verified_features.sma_long:.2f} shows {cross}"
            )
        if verified_features.ema is not None:
            trend_parts.append(
                f"EMA({params.ema_span})={verified_features.ema:.2f}"
            )
        trend_summary = (
            "; ".join(trend_parts) + "."
            if trend_parts
            else "Insufficient observations to compute moving average trend indicators."
        )

        # Momentum and Oscillator summary
        mom_parts: list[str] = []
        if verified_features.rsi is not None:
            regime = (
                "overbought (>=70)"
                if verified_features.rsi >= 70.0
                else ("oversold (<=30)" if verified_features.rsi <= 30.0 else "neutral (30-70)")
            )
            mom_parts.append(
                f"RSI({params.rsi_period})={verified_features.rsi:.2f} ({regime})"
            )
        if verified_features.macd_line is not None:
            if verified_features.macd_histogram is not None:
                mom_parts.append(
                    f"MACD line={verified_features.macd_line:.4f}, "
                    f"signal={verified_features.macd_signal:.4f}, "
                    f"histogram={verified_features.macd_histogram:.4f}"
                )
            else:
                mom_parts.append(
                    f"MACD line={verified_features.macd_line:.4f} (signal line requires more bars)"
                )
        if verified_features.momentum_roc is not None:
            mom_parts.append(
                f"{params.momentum_period}-day ROC momentum={verified_features.momentum_roc:.2%}"
            )
        momentum_summary = (
            "; ".join(mom_parts) + "."
            if mom_parts
            else "Insufficient observations to compute RSI, MACD, or momentum indicators."
        )

        # Volatility summary
        vol_parts: list[str] = []
        if verified_features.rolling_volatility_annualized is not None:
            vol_parts.append(
                f"{params.volatility_window}-day annualized rolling volatility="
                f"{verified_features.rolling_volatility_annualized:.2%}"
            )
        if verified_features.period_volatility_annualized is not None:
            vol_parts.append(
                f"full-window annualized volatility="
                f"{verified_features.period_volatility_annualized:.2%}"
            )
        volatility_summary = (
            "; ".join(vol_parts) + "."
            if vol_parts
            else "Insufficient observations to compute realized volatility."
        )

        observations.extend(trend_parts + mom_parts + vol_parts)

        uncertainty_reasons: list[str] = []
        if verified_features.missing_or_insufficient_indicators:
            uncertainty_reasons.extend(verified_features.missing_or_insufficient_indicators)

        if verified_features.deterministic_signal == "INSUFFICIENT_DATA":
            uncertainty_level: Literal["LOW", "MODERATE", "HIGH"] = "HIGH"
            confidence = 0.0
        elif verified_features.missing_or_insufficient_indicators:
            uncertainty_level = "MODERATE"
            confidence = round(min(0.75, abs(verified_features.deterministic_score) * 0.8), 2)
        else:
            uncertainty_level = "LOW"
            confidence = round(min(0.90, max(0.50, abs(verified_features.deterministic_score))), 2)

        return TechnicalExplanation(
            trend_summary=trend_summary,
            momentum_and_oscillator_summary=momentum_summary,
            volatility_summary=volatility_summary,
            key_observations=observations,
            signal=verified_features.deterministic_signal,
            confidence=confidence,
            uncertainty_level=uncertainty_level,
            uncertainty_reasons=uncertainty_reasons,
        )
