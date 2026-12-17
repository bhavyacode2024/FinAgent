"""FinAgent Portfolio Manager Agent (Step 7).

Combines structured reports from the Fundamental, Technical, Sentiment, and Macro
agents, quantifies inter-agent disagreement, preserves full evidence provenance,
and generates deterministically constrained target portfolio weights.
"""

from datetime import datetime, timezone
import logging
from typing import Literal, Optional

import numpy as np
from pydantic import BaseModel, Field, field_validator, model_validator

from finagent.agents.fundamental import FundamentalAnalysisReport
from finagent.agents.llm import LLMError, LLMProvider, UnconfiguredLLMProvider
from finagent.agents.macro import MacroAnalysisReport
from finagent.agents.sentiment import SentimentAnalysisReport
from finagent.agents.technical import TechnicalAnalysisReport

logger = logging.getLogger(__name__)

SIGNAL_TO_NUMERIC: dict[str, float] = {
    "BULLISH": 1.0,
    "NEUTRAL": 0.0,
    "BEARISH": -1.0,
    "INSUFFICIENT_DATA": 0.0,
}

UNCERTAINTY_PENALTY: dict[str, float] = {
    "LOW": 1.0,
    "MODERATE": 0.75,
    "HIGH": 0.40,
}

MACRO_RISK_SCALER: dict[str, float] = {
    "SUPPORTIVE": 1.00,
    "NEUTRAL": 0.85,
    "CAUTIOUS": 0.60,
    "INSUFFICIENT_DATA": 0.75,
}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class PortfolioConstraints(BaseModel):
    """Explicit portfolio construction constraints enforced deterministically."""

    max_position_weight: float = Field(
        default=0.20, gt=0.0, le=1.0, description="Maximum weight in any single asset"
    )
    min_cash_weight: float = Field(
        default=0.05, ge=0.0, lt=1.0, description="Minimum portfolio weight held in cash"
    )
    max_sector_weight: float = Field(
        default=0.50, gt=0.0, le=1.0, description="Maximum combined weight in a single sector"
    )
    max_turnover: float = Field(
        default=1.00,
        gt=0.0,
        le=2.0,
        description="Maximum one-way or total weight turnover sum(|w_t - w_{t-1}|)",
    )


class AssetResearchBundle(BaseModel):
    """Aggregated specialist agent reports for a single asset at decision time $t$."""

    symbol: str = Field(..., min_length=1)
    sector: str = Field(default="UNCLASSIFIED", min_length=1)
    fundamental_report: Optional[FundamentalAnalysisReport] = None
    technical_report: Optional[TechnicalAnalysisReport] = None
    sentiment_report: Optional[SentimentAnalysisReport] = None

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return value.strip().upper()


class AssetSignalSynthesis(BaseModel):
    """Per-asset synthesis of specialist signals, disagreement, and provenance."""

    symbol: str
    sector: str
    fundamental_signal: str = "INSUFFICIENT_DATA"
    technical_signal: str = "INSUFFICIENT_DATA"
    sentiment_signal: str = "INSUFFICIENT_DATA"
    composite_conviction: float = Field(
        ..., ge=-1.0, le=1.0, description="Confidence-weighted net conviction in [-1, 1]"
    )
    disagreement_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Normalized dispersion across active agent signals (0=unanimous, 1=polarized)",
    )
    active_agent_count: int = Field(..., ge=0, le=3)
    supporting_sources: list[str] = Field(default_factory=list)


class PortfolioAllocationInput(BaseModel):
    """Typed input schema for the Portfolio Manager."""

    as_of: datetime = Field(..., description="Simulated decision timestamp (UTC)")
    asset_bundles: list[AssetResearchBundle] = Field(..., min_length=1)
    macro_report: Optional[MacroAnalysisReport] = None
    current_weights: dict[str, float] = Field(
        default_factory=dict,
        description="Existing asset weights prior to rebalancing (symbol -> weight)",
    )
    constraints: PortfolioConstraints = Field(default_factory=PortfolioConstraints)
    risk_revision_factor: float = Field(
        default=1.0,
        gt=0.0,
        le=1.0,
        description="Exposure scaling factor applied when Risk Manager requests revision",
    )
    revision_notes: list[str] = Field(default_factory=list)

    @field_validator("as_of")
    @classmethod
    def normalize_as_of(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class PortfolioRationale(BaseModel):
    """Narrative rationale explaining the proposed allocation and agent debate."""

    allocation_summary: str = Field(..., min_length=1)
    debate_and_disagreement_summary: str = Field(..., min_length=1)
    macro_and_constraint_notes: str = Field(..., min_length=1)


class PortfolioAllocationProposal(BaseModel):
    """Constrained target portfolio proposal produced by the Portfolio Manager."""

    agent_name: str = "portfolio_manager"
    as_of_timestamp: datetime
    target_weights: dict[str, float] = Field(
        ..., description="Constrained target asset weights (symbol -> weight in [0, max_position_weight])"
    )
    cash_weight: float = Field(..., ge=0.0, le=1.0)
    total_invested_weight: float = Field(..., ge=0.0, le=1.0)
    estimated_turnover: float = Field(..., ge=0.0)
    macro_risk_scaler: float = Field(..., gt=0.0, le=1.0)
    asset_syntheses: dict[str, AssetSignalSynthesis]
    rationale: PortfolioRationale
    provenance_sources: list[str]
    constraints_applied: PortfolioConstraints
    llm_provider_used: str
    degraded_mode: bool = False
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def verify_weights_sum_to_one(self) -> "PortfolioAllocationProposal":
        invested = sum(self.target_weights.values())
        if not np.isclose(invested + self.cash_weight, 1.0, atol=1e-6):
            raise ValueError(
                f"Target asset weights ({invested:.6f}) + cash_weight ({self.cash_weight:.6f}) "
                "must sum to 1.0."
            )
        return self


def synthesize_asset_signals(bundle: AssetResearchBundle) -> AssetSignalSynthesis:
    """Deterministically combine Fundamental, Technical, and Sentiment reports for one asset."""
    f_sig = "INSUFFICIENT_DATA"
    t_sig = "INSUFFICIENT_DATA"
    s_sig = "INSUFFICIENT_DATA"

    weighted_scores: list[float] = []
    raw_directions: list[float] = []
    sources: set[str] = set()

    if bundle.fundamental_report is not None:
        interp = bundle.fundamental_report.qualitative_interpretation
        f_sig = interp.signal
        sources.update(bundle.fundamental_report.supporting_sources)
        if f_sig != "INSUFFICIENT_DATA":
            d = SIGNAL_TO_NUMERIC[f_sig]
            w = interp.confidence * UNCERTAINTY_PENALTY[interp.uncertainty_level]
            weighted_scores.append(d * w)
            raw_directions.append(d)

    if bundle.technical_report is not None:
        expl = bundle.technical_report.explanation
        t_sig = expl.signal
        sources.add(f"market_data:{bundle.technical_report.data_source}")
        if t_sig != "INSUFFICIENT_DATA":
            d = SIGNAL_TO_NUMERIC[t_sig]
            w = expl.confidence * UNCERTAINTY_PENALTY[expl.uncertainty_level]
            weighted_scores.append(d * w)
            raw_directions.append(d)

    if bundle.sentiment_report is not None:
        ev = bundle.sentiment_report.event_interpretation
        s_sig = ev.signal
        sources.update(bundle.sentiment_report.supporting_sources)
        if s_sig != "INSUFFICIENT_DATA":
            d = SIGNAL_TO_NUMERIC[s_sig]
            w = ev.confidence * UNCERTAINTY_PENALTY[ev.uncertainty_level]
            weighted_scores.append(d * w)
            raw_directions.append(d)

    active_count = len(weighted_scores)
    if active_count == 0:
        conviction = 0.0
        disagreement = 0.0
    else:
        conviction = float(np.clip(np.mean(weighted_scores), -1.0, 1.0))
        # Disagreement: standard deviation of directional votes in [-1, 1] has max 1.0
        disagreement = (
            float(np.clip(np.std(raw_directions, ddof=0), 0.0, 1.0))
            if active_count >= 2
            else 0.0
        )

    return AssetSignalSynthesis(
        symbol=bundle.symbol,
        sector=bundle.sector,
        fundamental_signal=f_sig,
        technical_signal=t_sig,
        sentiment_signal=s_sig,
        composite_conviction=conviction,
        disagreement_score=disagreement,
        active_agent_count=active_count,
        supporting_sources=sorted(sources),
    )


def enforce_portfolio_constraints(
    raw_Convictions: dict[str, float],
    sectors: dict[str, str],
    current_weights: dict[str, float],
    constraints: PortfolioConstraints,
    macro_scaler: float = 1.0,
    risk_revision_factor: float = 1.0,
) -> tuple[dict[str, float], float, float]:
    """Convert convictions into long-only target weights obeying all portfolio constraints.

    Enforces:
    1. Long-only: w_i >= 0 (only assets with positive conviction > 0 receive capital).
    2. Position limit: w_i <= max_position_weight.
    3. Sector limit: sum_{i in sector} w_i <= max_sector_weight.
    4. Cash reserve: sum_i w_i <= (1.0 - min_cash_weight) * macro_scaler * risk_revision_factor.
    5. Turnover limit: sum_i |w_{i,t} - w_{i,t-1}| <= max_turnover.
    """
    symbols = sorted(raw_Convictions.keys())
    pos_scores = {
        sym: max(0.0, float(raw_Convictions[sym])) for sym in symbols
    }
    total_pos = sum(pos_scores.values())

    max_investable = (
        (1.0 - constraints.min_cash_weight)
        * float(np.clip(macro_scaler, 0.0, 1.0))
        * float(np.clip(risk_revision_factor, 0.0, 1.0))
    )

    if total_pos <= 1e-12 or max_investable <= 1e-12:
        weights = {sym: 0.0 for sym in symbols}
    else:
        # Initial proportional weights scaled by conviction strength
        conviction_utilization = min(1.0, total_pos)
        target_invested = max_investable * conviction_utilization
        weights = {
            sym: (pos_scores[sym] / total_pos) * target_invested for sym in symbols
        }

    # 1. Cap individual position weights (scaled by risk_revision_factor on revisions)
    effective_max_pos = constraints.max_position_weight * float(
        np.clip(risk_revision_factor, 0.0, 1.0)
    )
    for sym in symbols:
        weights[sym] = min(weights[sym], effective_max_pos)

    # 2. Cap sector weights proportionally
    sector_groups: dict[str, list[str]] = {}
    for sym in symbols:
        sec = sectors.get(sym, "UNCLASSIFIED")
        sector_groups.setdefault(sec, []).append(sym)

    for sec, sec_syms in sector_groups.items():
        sec_weight = sum(weights[s] for s in sec_syms)
        if sec_weight > constraints.max_sector_weight and sec_weight > 0:
            scale = constraints.max_sector_weight / sec_weight
            for s in sec_syms:
                weights[s] *= scale

    # 3. Ensure total invested does not exceed 1.0 - min_cash_weight
    total_w = sum(weights.values())
    hard_max_invested = 1.0 - constraints.min_cash_weight
    if total_w > hard_max_invested and total_w > 0:
        scale = hard_max_invested / total_w
        for sym in symbols:
            weights[sym] *= scale

    # 4. Enforce turnover constraint relative to current_weights (if current_weights provided)
    all_known_syms = set(symbols) | set(current_weights.keys())
    turnover = sum(
        abs(weights.get(s, 0.0) - current_weights.get(s, 0.0)) for s in all_known_syms
    )
    if turnover > constraints.max_turnover and turnover > 0:
        alpha = constraints.max_turnover / turnover
        for sym in symbols:
            prev_w = current_weights.get(sym, 0.0)
            weights[sym] = max(0.0, prev_w + alpha * (weights[sym] - prev_w))
            weights[sym] = min(weights[sym], constraints.max_position_weight)

        # Re-check hard cash floor after turnover blending
        total_w = sum(weights.values())
        if total_w > hard_max_invested and total_w > 0:
            scale = hard_max_invested / total_w
            for sym in symbols:
                weights[sym] *= scale

        turnover = sum(
            abs(weights.get(s, 0.0) - current_weights.get(s, 0.0))
            for s in all_known_syms
        )

    weights = {sym: round(float(weights[sym]), 6) for sym in symbols}
    invested = round(sum(weights.values()), 6)
    cash_weight = round(max(0.0, 1.0 - invested), 6)
    return weights, cash_weight, float(turnover)


class PortfolioManagerAgent:
    """Synthesizes specialist agent reports into constrained target weights."""

    def __init__(self, llm_provider: Optional[LLMProvider] = None) -> None:
        self.llm_provider: LLMProvider = llm_provider or UnconfiguredLLMProvider()

    def allocate(
        self, allocation_input: PortfolioAllocationInput
    ) -> PortfolioAllocationProposal:
        """Synthesize analyst reports and compute constrained target weights."""
        warnings: list[str] = list(allocation_input.revision_notes)
        syntheses: dict[str, AssetSignalSynthesis] = {}
        convictions: dict[str, float] = {}
        sectors: dict[str, str] = {}
        all_sources: set[str] = set()

        for bundle in allocation_input.asset_bundles:
            syn = synthesize_asset_signals(bundle)
            syntheses[bundle.symbol] = syn
            convictions[bundle.symbol] = syn.composite_conviction
            sectors[bundle.symbol] = bundle.sector
            all_sources.update(syn.supporting_sources)

        macro_scaler = 1.0
        if allocation_input.macro_report is not None:
            macro_sig = (
                allocation_input.macro_report.regime_interpretation.risk_context_signal
            )
            macro_scaler = MACRO_RISK_SCALER.get(macro_sig, 0.85)
            all_sources.update(allocation_input.macro_report.supporting_sources)

        target_weights, cash_weight, turnover = enforce_portfolio_constraints(
            raw_Convictions=convictions,
            sectors=sectors,
            current_weights=allocation_input.current_weights,
            constraints=allocation_input.constraints,
            macro_scaler=macro_scaler,
            risk_revision_factor=allocation_input.risk_revision_factor,
        )

        degraded_mode = False
        try:
            rationale = self.llm_provider.generate_structured(
                system_prompt="Explain the constrained portfolio weights and agent disagreement in JSON.",
                user_prompt=str(target_weights),
                response_model=PortfolioRationale,
            )
        except LLMError as exc:
            degraded_mode = True
            warnings.append(f"Deterministic portfolio rationale used: {exc}")
            rationale = self._build_deterministic_rationale(
                target_weights=target_weights,
                cash_weight=cash_weight,
                syntheses=syntheses,
                macro_scaler=macro_scaler,
                constraints=allocation_input.constraints,
            )

        return PortfolioAllocationProposal(
            as_of_timestamp=allocation_input.as_of,
            target_weights=target_weights,
            cash_weight=cash_weight,
            total_invested_weight=round(1.0 - cash_weight, 6),
            estimated_turnover=turnover,
            macro_risk_scaler=macro_scaler,
            asset_syntheses=syntheses,
            rationale=rationale,
            provenance_sources=sorted(all_sources),
            constraints_applied=allocation_input.constraints,
            llm_provider_used=self.llm_provider.provider_name,
            degraded_mode=degraded_mode,
            warnings=warnings,
        )

    @staticmethod
    def _build_deterministic_rationale(
        target_weights: dict[str, float],
        cash_weight: float,
        syntheses: dict[str, AssetSignalSynthesis],
        macro_scaler: float,
        constraints: PortfolioConstraints,
    ) -> PortfolioRationale:
        alloc_parts = [
            f"{sym}: {w:.2%}" for sym, w in target_weights.items() if w > 0
        ]
        alloc_str = (
            f"Allocated {', '.join(alloc_parts)} with {cash_weight:.2%} in cash."
            if alloc_parts
            else f"No bullish conviction assets; 100.00% held in cash ({cash_weight:.2%})."
        )

        debate_parts = [
            f"{sym} (F={s.fundamental_signal}, T={s.technical_signal}, S={s.sentiment_signal}, "
            f"conviction={s.composite_conviction:+.2f}, disagreement={s.disagreement_score:.2f})"
            for sym, s in syntheses.items()
        ]
        debate_str = "; ".join(debate_parts)

        macro_str = (
            f"Applied macro risk scaler={macro_scaler:.2f} under max_position_weight="
            f"{constraints.max_position_weight:.0%}, min_cash_weight={constraints.min_cash_weight:.0%}."
        )

        return PortfolioRationale(
            allocation_summary=alloc_str,
            debate_and_disagreement_summary=debate_str,
            macro_and_constraint_notes=macro_str,
        )
