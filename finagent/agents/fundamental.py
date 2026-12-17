"""FinAgent Fundamental Analyst Agent.

Combines deterministic financial statement calculations with retrieved corporate
filing evidence and an isolated LLM qualitative reasoning layer.
"""

from datetime import datetime, timezone
import json
import logging
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from finagent.agents.fundamental_metrics import (
    FinancialStatementPeriod,
    VerifiedFinancialMetrics,
    compute_verified_financial_metrics,
)
from finagent.agents.llm import (
    LLMError,
    LLMProvider,
    UnconfiguredLLMProvider,
)
from finagent.agents.retrieval import FilingRetriever, FilingSnippet

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class FundamentalTemporalError(ValueError):
    """Raised when a financial statement's filing_date is after the decision `as_of` time."""


class FundamentalAnalysisInput(BaseModel):
    """Typed input schema for the Fundamental Agent."""

    symbol: str = Field(..., min_length=1, description="Company ticker symbol (e.g., 'AAPL')")
    as_of: datetime = Field(
        ...,
        description="Simulated decision timestamp (UTC). Filings after this timestamp are rejected.",
    )
    current_period: FinancialStatementPeriod = Field(
        ..., description="Most recent publicly available financial statement period"
    )
    previous_period: Optional[FinancialStatementPeriod] = Field(
        default=None,
        description="Prior comparison period for growth calculations",
    )
    retrieved_snippets: list[FilingSnippet] = Field(
        default_factory=list,
        description="Pre-retrieved filing passages (optional if a retriever is attached)",
    )
    retrieval_query: str = Field(
        default="revenue growth operating margin cash flow debt leverage material business risks",
        description="Query string passed to the filing retriever",
    )
    top_k_snippets: int = Field(default=5, ge=1, le=20)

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


class QualitativeInterpretation(BaseModel):
    """Qualitative analyst interpretation separated from deterministic numbers."""

    revenue_and_growth_view: str = Field(
        ..., min_length=1, description="Assessment of revenue trajectory and growth drivers"
    )
    profitability_and_cash_flow_view: str = Field(
        ..., min_length=1, description="Assessment of margins and free cash flow conversion"
    )
    leverage_and_balance_sheet_view: str = Field(
        ..., min_length=1, description="Assessment of debt, liquidity, and balance sheet health"
    )
    material_business_risks: list[str] = Field(
        default_factory=list,
        description="Material operational, regulatory, or financial risks identified in filings",
    )
    positive_drivers: list[str] = Field(
        default_factory=list,
        description="Positive catalysts or operational strengths supported by evidence",
    )
    negative_drivers: list[str] = Field(
        default_factory=list,
        description="Headwinds or weaknesses supported by evidence",
    )
    cited_source_ids: list[str] = Field(
        default_factory=list,
        description="List of verified source_reference or source_id strings cited",
    )
    signal: Literal["BULLISH", "NEUTRAL", "BEARISH", "INSUFFICIENT_DATA"] = Field(
        ..., description="Directional fundamental research signal"
    )
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Confidence score in [0.0, 1.0]"
    )
    uncertainty_level: Literal["LOW", "MODERATE", "HIGH"] = Field(
        ..., description="Overall epistemic and data uncertainty level"
    )
    uncertainty_reasons: list[str] = Field(
        default_factory=list,
        description="Reasons for uncertainty (e.g., missing statement fields, limited filing text)",
    )


class FundamentalAnalysisReport(BaseModel):
    """Complete structured output from the Fundamental Agent.

    Explicitly separates `verified_metrics` (deterministic Python calculations)
    from `qualitative_interpretation` (LLM or fallback synthesis).
    """

    agent_name: str = "fundamental_agent"
    symbol: str
    as_of_timestamp: datetime
    analyzed_periods: list[str]
    verified_metrics: VerifiedFinancialMetrics
    qualitative_interpretation: QualitativeInterpretation
    supporting_sources: list[str]
    retrieved_evidence: list[FilingSnippet]
    llm_provider_used: str
    degraded_mode: bool = Field(
        default=False,
        description="True if the LLM service failed/was unavailable and deterministic fallback was used",
    )
    warnings: list[str] = Field(default_factory=list)


SYSTEM_PROMPT = """You are the FinAgent Fundamental Analyst.
Your role is to interpret verified financial statement ratios and retrieved public filing excerpts.

STRICT RULES:
1. Never invent, alter, or recalculate financial numbers. Rely strictly on `verified_metrics`.
2. Cite only `source_id` or `source_reference` values explicitly provided in the input context.
3. Clearly identify revenue growth, profitability, leverage, cash flow, and material business risks.
4. Reflect any missing financial fields or limited evidence in `uncertainty_level` and `uncertainty_reasons`.
5. Respond ONLY with a valid JSON object matching the QualitativeInterpretation schema."""


class FundamentalAgent:
    """Fundamental research agent combining deterministic ratios, filing retrieval, and LLM analysis."""

    def __init__(
        self,
        llm_provider: Optional[LLMProvider] = None,
        retriever: Optional[FilingRetriever] = None,
    ) -> None:
        self.llm_provider: LLMProvider = llm_provider or UnconfiguredLLMProvider()
        self.retriever: Optional[FilingRetriever] = retriever

    def analyze(self, analysis_input: FundamentalAnalysisInput) -> FundamentalAnalysisReport:
        """Run fundamental analysis for a company as of a specific decision timestamp."""
        warnings: list[str] = []
        as_of = analysis_input.as_of

        # 1. Enforce temporal integrity on financial statements
        if analysis_input.current_period.filing_date > as_of:
            raise FundamentalTemporalError(
                f"Look-ahead violation: current_period ({analysis_input.current_period.fiscal_period}) "
                f"was filed at {analysis_input.current_period.filing_date.isoformat()}, "
                f"which is after as_of={as_of.isoformat()}."
            )

        valid_previous: Optional[FinancialStatementPeriod] = analysis_input.previous_period
        if valid_previous is not None and valid_previous.filing_date > as_of:
            raise FundamentalTemporalError(
                f"Look-ahead violation: previous_period ({valid_previous.fiscal_period}) "
                f"was filed at {valid_previous.filing_date.isoformat()}, "
                f"which is after as_of={as_of.isoformat()}."
            )

        # 2. Compute deterministic financial ratios in Python
        verified_metrics = compute_verified_financial_metrics(
            symbol=analysis_input.symbol,
            current=analysis_input.current_period,
            previous=valid_previous,
        )

        # 3. Collect and validate point-in-time retrieved filing snippets
        snippets_by_id: dict[str, FilingSnippet] = {}
        for snippet in analysis_input.retrieved_snippets:
            if snippet.filing_date <= as_of:
                snippets_by_id[snippet.source_id] = snippet
            else:
                warnings.append(
                    f"Excluded future filing snippet '{snippet.source_id}' "
                    f"(filed {snippet.filing_date.isoformat()} > as_of {as_of.isoformat()})."
                )

        if self.retriever is not None:
            try:
                retrieved = self.retriever.retrieve(
                    symbol=analysis_input.symbol,
                    query=analysis_input.retrieval_query,
                    as_of=as_of,
                    top_k=analysis_input.top_k_snippets,
                )
                for snippet in retrieved:
                    if snippet.filing_date <= as_of:
                        snippets_by_id.setdefault(snippet.source_id, snippet)
                    else:
                        warnings.append(
                            f"Excluded future retriever snippet '{snippet.source_id}'."
                        )
            except Exception as exc:
                logger.warning("Filing retriever failed for %s: %s", analysis_input.symbol, exc)
                warnings.append(f"Filing retrieval unavailable: {exc}")

        valid_snippets = list(snippets_by_id.values())

        # Allowed source references for anti-fabrication verification
        allowed_sources = set(verified_metrics.source_references) | {
            s.source_id for s in valid_snippets
        }

        # 4. Generate qualitative interpretation via LLM provider (with graceful fallback)
        degraded_mode = False
        user_prompt = self._build_user_prompt(
            symbol=analysis_input.symbol,
            as_of=as_of,
            verified_metrics=verified_metrics,
            snippets=valid_snippets,
        )

        try:
            interpretation = self.llm_provider.generate_structured(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                response_model=QualitativeInterpretation,
            )
            interpretation = self._sanitize_citations(
                interpretation=interpretation,
                allowed_sources=allowed_sources,
                warnings=warnings,
            )
        except LLMError as exc:
            logger.warning(
                "LLM provider '%s' unavailable or returned invalid response for %s (%s). "
                "Using deterministic fallback summary.",
                self.llm_provider.provider_name,
                analysis_input.symbol,
                exc,
            )
            degraded_mode = True
            warnings.append(f"LLM interpretation fallback triggered: {exc}")
            interpretation = self._build_fallback_interpretation(
                verified_metrics=verified_metrics,
                snippets=valid_snippets,
            )

        analyzed_periods = [analysis_input.current_period.fiscal_period]
        if valid_previous is not None:
            analyzed_periods.append(valid_previous.fiscal_period)

        return FundamentalAnalysisReport(
            symbol=analysis_input.symbol,
            as_of_timestamp=as_of,
            analyzed_periods=analyzed_periods,
            verified_metrics=verified_metrics,
            qualitative_interpretation=interpretation,
            supporting_sources=sorted(allowed_sources),
            retrieved_evidence=valid_snippets,
            llm_provider_used=self.llm_provider.provider_name,
            degraded_mode=degraded_mode,
            warnings=warnings,
        )

    @staticmethod
    def _build_user_prompt(
        symbol: str,
        as_of: datetime,
        verified_metrics: VerifiedFinancialMetrics,
        snippets: list[FilingSnippet],
    ) -> str:
        payload = {
            "symbol": symbol,
            "as_of": as_of.isoformat(),
            "verified_metrics": verified_metrics.model_dump(mode="json"),
            "retrieved_snippets": [s.model_dump(mode="json") for s in snippets],
        }
        return json.dumps(payload, indent=2)

    @staticmethod
    def _sanitize_citations(
        interpretation: QualitativeInterpretation,
        allowed_sources: set[str],
        warnings: list[str],
    ) -> QualitativeInterpretation:
        """Strip any fabricated or unverified source IDs from the LLM output."""
        verified_citations: list[str] = []
        removed_citations: list[str] = []

        for cited in interpretation.cited_source_ids:
            if cited in allowed_sources:
                if cited not in verified_citations:
                    verified_citations.append(cited)
            else:
                removed_citations.append(cited)

        if removed_citations:
            warnings.append(
                f"Removed unverified citation(s) from LLM output: {removed_citations}"
            )

        return interpretation.model_copy(update={"cited_source_ids": verified_citations})

    @staticmethod
    def _build_fallback_interpretation(
        verified_metrics: VerifiedFinancialMetrics,
        snippets: list[FilingSnippet],
    ) -> QualitativeInterpretation:
        """Construct a conservative, non-fabricating fallback when LLM service is unavailable."""
        uncertainty_reasons = [
            "LLM service unavailable or returned invalid output; using rule-based metric summary."
        ]
        if verified_metrics.missing_or_uncomputable_metrics:
            uncertainty_reasons.append(
                f"{len(verified_metrics.missing_or_uncomputable_metrics)} financial metric(s) "
                "could not be computed due to missing inputs."
            )
        if not snippets:
            uncertainty_reasons.append("No filing text snippets were retrieved.")

        if verified_metrics.revenue_growth_rate is not None:
            rev_view = (
                f"Verified revenue growth rate for {verified_metrics.current_fiscal_period} "
                f"is {verified_metrics.revenue_growth_rate:.2%}."
            )
        elif verified_metrics.reported_revenue is not None:
            rev_view = (
                f"Reported revenue for {verified_metrics.current_fiscal_period} is "
                f"{verified_metrics.reported_revenue:,.2f} {verified_metrics.currency} "
                "(prior period unavailable for growth rate)."
            )
        else:
            rev_view = "Revenue figures were not provided in the input statement."

        prof_parts: list[str] = []
        if verified_metrics.operating_margin is not None:
            prof_parts.append(f"operating margin is {verified_metrics.operating_margin:.2%}")
        if verified_metrics.free_cash_flow is not None:
            prof_parts.append(
                f"free cash flow is {verified_metrics.free_cash_flow:,.2f} {verified_metrics.currency}"
            )
        prof_view = (
            "Verified " + " and ".join(prof_parts) + "."
            if prof_parts
            else "Profitability and cash flow ratios could not be computed from available inputs."
        )

        lev_parts: list[str] = []
        if verified_metrics.debt_to_equity is not None:
            lev_parts.append(f"debt-to-equity is {verified_metrics.debt_to_equity:.2f}x")
        if verified_metrics.current_ratio is not None:
            lev_parts.append(f"current ratio is {verified_metrics.current_ratio:.2f}x")
        lev_view = (
            "Verified " + " and ".join(lev_parts) + "."
            if lev_parts
            else "Leverage and liquidity ratios could not be computed from available inputs."
        )

        cited = list(verified_metrics.source_references) + [s.source_id for s in snippets]

        # Determine if critical metrics are present
        has_core_metrics = any(
            m is not None
            for m in (
                verified_metrics.operating_margin,
                verified_metrics.free_cash_flow,
                verified_metrics.debt_to_equity,
            )
        )
        signal: Literal["BULLISH", "NEUTRAL", "BEARISH", "INSUFFICIENT_DATA"] = (
            "NEUTRAL" if has_core_metrics else "INSUFFICIENT_DATA"
        )

        return QualitativeInterpretation(
            revenue_and_growth_view=rev_view,
            profitability_and_cash_flow_view=prof_view,
            leverage_and_balance_sheet_view=lev_view,
            material_business_risks=[
                f"Refer to retrieved passage {s.source_id} ({s.section or s.filing_type})"
                for s in snippets
            ],
            positive_drivers=[],
            negative_drivers=[],
            cited_source_ids=cited,
            signal=signal,
            confidence=0.25 if has_core_metrics else 0.0,
            uncertainty_level="HIGH",
            uncertainty_reasons=uncertainty_reasons,
        )
