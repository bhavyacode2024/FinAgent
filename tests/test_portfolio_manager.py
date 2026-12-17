"""Unit tests for Step 7: Portfolio Manager Agent."""

from datetime import date, datetime, timezone
import numpy as np

from finagent.agents import (
    FinancialStatementPeriod,
    FundamentalAgent,
    FundamentalAnalysisInput,
)
from finagent.agents.portfolio_manager import (
    AssetResearchBundle,
    PortfolioAllocationInput,
    PortfolioConstraints,
    PortfolioManagerAgent,
    enforce_portfolio_constraints,
    synthesize_asset_signals,
)
from finagent.agents.technical import (
    TechnicalAnalysisReport,
    TechnicalExplanation,
)
from finagent.agents.technical_indicators import (
    TechnicalIndicatorParams,
    VerifiedTechnicalFeatures,
)


def _make_tech_report(
    symbol: str,
    signal: str = "BULLISH",
    confidence: float = 0.80,
) -> TechnicalAnalysisReport:
    ts = datetime(2025, 2, 15, tzinfo=timezone.utc)
    return TechnicalAnalysisReport(
        symbol=symbol,
        as_of_timestamp=ts,
        parameters=TechnicalIndicatorParams(),
        verified_features=VerifiedTechnicalFeatures(
            symbol=symbol,
            as_of_timestamp=ts,
            last_bar_timestamp=ts,
            observation_count=30,
            latest_close=110.0,
            latest_volume=100_000.0,
            deterministic_signal=signal,  # type: ignore[arg-type]
            deterministic_score=0.75 if signal == "BULLISH" else -0.75,
        ),
        explanation=TechnicalExplanation(
            trend_summary="Uptrend",
            momentum_and_oscillator_summary="Positive momentum",
            volatility_summary="Moderate volatility",
            signal=signal,  # type: ignore[arg-type]
            confidence=confidence,
            uncertainty_level="LOW",
        ),
        data_source="offline_synthetic_csv",
        llm_provider_used="unconfigured",
    )


def test_disagreement_calculation_between_conflicting_agents() -> None:
    """Verify disagreement_score=1.0 when one agent is BULLISH (+1) and another is BEARISH (-1)."""
    ts = datetime(2025, 2, 15, tzinfo=timezone.utc)
    f_report = FundamentalAgent().analyze(
        FundamentalAnalysisInput(
            symbol="AAPL",
            as_of=ts,
            current_period=FinancialStatementPeriod(
                fiscal_period="FY2024",
                period_end_date=date(2024, 12, 31),
                filing_date=datetime(2025, 2, 1, tzinfo=timezone.utc),
                source_reference="SYNTH-10K",
                revenue=1000.0,
                operating_income=250.0,
            ),
        )
    )
    # Override qualitative signal to BULLISH vs BEARISH technical report
    f_report.qualitative_interpretation.signal = "BULLISH"
    f_report.qualitative_interpretation.confidence = 0.80
    f_report.qualitative_interpretation.uncertainty_level = "LOW"

    t_report = _make_tech_report("AAPL", signal="BEARISH", confidence=0.80)

    bundle = AssetResearchBundle(
        symbol="AAPL",
        sector="Technology",
        fundamental_report=f_report,
        technical_report=t_report,
    )
    syn = synthesize_asset_signals(bundle)

    assert syn.active_agent_count == 2
    assert np.isclose(syn.composite_conviction, 0.0)
    assert np.isclose(syn.disagreement_score, 1.0)


def test_enforce_portfolio_constraints_respects_all_limits() -> None:
    """Verify max_position_weight, max_sector_weight, min_cash_weight, and max_turnover."""
    convictions = {"AAPL": 0.90, "MSFT": 0.85, "NVDA": 0.80, "XOM": -0.50}
    sectors = {
        "AAPL": "Tech",
        "MSFT": "Tech",
        "NVDA": "Tech",
        "XOM": "Energy",
    }
    constraints = PortfolioConstraints(
        max_position_weight=0.25,
        min_cash_weight=0.10,
        max_sector_weight=0.45,
        max_turnover=0.30,
    )

    weights, cash, turnover = enforce_portfolio_constraints(
        raw_Convictions=convictions,
        sectors=sectors,
        current_weights={"AAPL": 0.0, "MSFT": 0.0, "NVDA": 0.0, "XOM": 0.0},
        constraints=constraints,
    )

    assert weights["XOM"] == 0.0  # Negative conviction receives 0 weight
    assert all(w <= constraints.max_position_weight + 1e-6 for w in weights.values())
    assert sum(weights[s] for s in ("AAPL", "MSFT", "NVDA")) <= constraints.max_sector_weight + 1e-6
    assert cash >= constraints.min_cash_weight - 1e-6
    assert turnover <= constraints.max_turnover + 1e-6
    assert np.isclose(sum(weights.values()) + cash, 1.0, atol=1e-5)


def test_portfolio_manager_generates_valid_proposal() -> None:
    """Verify PortfolioManagerAgent produces constrained weights and preserves provenance."""
    ts = datetime(2025, 2, 15, tzinfo=timezone.utc)
    bundles = [
        AssetResearchBundle(
            symbol="SYNTH_A",
            sector="Tech",
            technical_report=_make_tech_report("SYNTH_A", "BULLISH", 0.85),
        ),
        AssetResearchBundle(
            symbol="SYNTH_B",
            sector="Healthcare",
            technical_report=_make_tech_report("SYNTH_B", "BULLISH", 0.75),
        ),
    ]
    pm = PortfolioManagerAgent()
    proposal = pm.allocate(
        PortfolioAllocationInput(
            as_of=ts,
            asset_bundles=bundles,
            constraints=PortfolioConstraints(max_position_weight=0.20, min_cash_weight=0.05),
        )
    )

    assert proposal.target_weights["SYNTH_A"] <= 0.20
    assert proposal.target_weights["SYNTH_B"] <= 0.20
    assert proposal.cash_weight >= 0.05
    assert "market_data:offline_synthetic_csv" in proposal.provenance_sources
