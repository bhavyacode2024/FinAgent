"""Unit tests for Step 8: Risk Manager Gate (VaR, CVaR, Drawdown, and Exposure Limits)."""

from datetime import datetime, timezone
import numpy as np
import pandas as pd

from finagent.agents.portfolio_manager import (
    AssetSignalSynthesis,
    PortfolioAllocationProposal,
    PortfolioConstraints,
    PortfolioRationale,
)
from finagent.risk import (
    RiskLimits,
    RiskManagerGate,
    calculate_historical_cvar,
    calculate_historical_var,
    calculate_max_drawdown,
)


def _sample_proposal(weight_a: float = 0.15, weight_b: float = 0.15) -> PortfolioAllocationProposal:
    ts = datetime(2025, 2, 15, tzinfo=timezone.utc)
    cash = round(1.0 - (weight_a + weight_b), 6)
    return PortfolioAllocationProposal(
        as_of_timestamp=ts,
        target_weights={"SYNTH_A": weight_a, "SYNTH_B": weight_b},
        cash_weight=cash,
        total_invested_weight=round(weight_a + weight_b, 6),
        estimated_turnover=weight_a + weight_b,
        macro_risk_scaler=1.0,
        asset_syntheses={
            "SYNTH_A": AssetSignalSynthesis(
                symbol="SYNTH_A",
                sector="Tech",
                composite_conviction=0.8,
                disagreement_score=0.0,
                active_agent_count=2,
            ),
            "SYNTH_B": AssetSignalSynthesis(
                symbol="SYNTH_B",
                sector="Tech",
                composite_conviction=0.8,
                disagreement_score=0.0,
                active_agent_count=2,
            ),
        },
        rationale=PortfolioRationale(
            allocation_summary="Test allocation",
            debate_and_disagreement_summary="No disagreement",
            macro_and_constraint_notes="Standard limits",
        ),
        provenance_sources=["SYNTH-10K"],
        constraints_applied=PortfolioConstraints(),
        llm_provider_used="unconfigured",
    )


def test_var_cvar_and_max_drawdown_exact_values() -> None:
    """Verify exact numerical outputs for VaR, CVaR, and Max Drawdown."""
    # 20 returns: 2 tail days of -10% and -5%, plus 18 days of +1%
    returns = np.array([-0.10, -0.05] + [0.01] * 18, dtype=np.float64)
    var_95 = calculate_historical_var(returns, confidence_level=0.95)
    cvar_95 = calculate_historical_cvar(returns, confidence_level=0.95)

    assert var_95 > 0.05
    assert cvar_95 >= var_95
    assert np.isclose(cvar_95, 0.10, rtol=1e-6)

    # Wealth path: 1.0 -> 1.10 (+10%) -> 0.88 (-20% from peak 1.10) -> 0.968 (+10%)
    # Peak is 1.10, trough is 0.88 -> drawdown = (1.10 - 0.88) / 1.10 = 0.20 (20%)
    dd_returns = np.array([0.10, -0.20, 0.10], dtype=np.float64)
    max_dd = calculate_max_drawdown(dd_returns)
    assert np.isclose(max_dd, 0.20, rtol=1e-12)


def test_risk_gate_approves_compliant_proposal() -> None:
    """Verify RiskManagerGate returns APPROVE when all limits and VaR/CVaR pass."""
    proposal = _sample_proposal(weight_a=0.15, weight_b=0.15)
    returns_df = pd.DataFrame(
        {
            "SYNTH_A": [0.005, -0.004, 0.003, 0.002, -0.003] * 4,
            "SYNTH_B": [0.004, -0.003, 0.002, 0.001, -0.002] * 4,
        }
    )
    gate = RiskManagerGate(limits=RiskLimits())
    decision = gate.evaluate(proposal, asset_returns_df=returns_df)

    assert decision.decision == "APPROVE"
    assert decision.violations == []
    assert decision.recommended_revision_factor == 1.0


def test_risk_gate_rejects_excessive_var_and_position_limits() -> None:
    """Verify RiskManagerGate returns REVISE with violation details on breaches."""
    # 0.35 weight breaches max_position_weight=0.20, and combined 0.70 in Tech breaches max_sector_weight=0.50
    proposal = _sample_proposal(weight_a=0.35, weight_b=0.35)
    # Severe daily losses (-12%) causing VaR/CVaR and drawdown breaches
    returns_df = pd.DataFrame(
        {
            "SYNTH_A": [-0.12, -0.10, -0.08, 0.01, 0.01] * 4,
            "SYNTH_B": [-0.12, -0.10, -0.08, 0.01, 0.01] * 4,
        }
    )
    gate = RiskManagerGate(limits=RiskLimits(max_position_weight=0.20, max_sector_weight=0.50))
    decision = gate.evaluate(proposal, asset_returns_df=returns_df)

    assert decision.decision == "REVISE"
    assert len(decision.violations) >= 3
    assert decision.recommended_revision_factor < 1.0
    assert any("max_position_weight" in v for v in decision.violations)
    assert any("max_sector_weight" in v for v in decision.violations)
    assert any("VaR" in v for v in decision.violations)
