"""Pure view-model builders for the FinAgent Dashboard (Step 12).

Formats multi-agent orchestration results, inter-agent disagreement scores,
portfolio holdings, and risk metrics into structured UI state.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from finagent.agents.orchestrator import OrchestrationResult
from finagent.portfolio.engine import PortfolioSnapshot, SimulatedOrder


class AssetDebateRow(BaseModel):
    """Single row in the Dashboard Multi-Agent Debate & Allocation table."""

    symbol: str
    sector: str
    fundamental_signal: str
    technical_signal: str
    sentiment_signal: str
    composite_conviction: float
    disagreement_score: float
    disagreement_label: str
    target_weight: float
    supporting_sources: list[str]
    plain_english_takeaway: str = ""


class DashboardRiskPanel(BaseModel):
    """Risk and Virtual Portfolio metrics displayed on the Dashboard."""

    risk_gate_status: str
    revision_iterations: int
    virtual_initial_capital: float
    portfolio_equity: float
    cash_balance: float
    cash_weight: float
    cumulative_return: float
    daily_var_95_pct: float
    daily_var_95_dollar: float
    daily_cvar_95_pct: float
    daily_cvar_95_dollar: float
    max_drawdown_pct: float
    annualized_volatility_pct: float
    hhi_concentration: float
    violations: list[str] = Field(default_factory=list)


class DashboardViewModel(BaseModel):
    """Complete structured state rendered by the FinAgent Dashboard."""

    decision_id: str
    as_of_timestamp: datetime
    macro_regime: str
    macro_risk_signal: str
    debate_rows: list[AssetDebateRow]
    risk_panel: DashboardRiskPanel
    recent_orders: list[SimulatedOrder]
    workflow_trace_steps: list[str]


def generate_plain_english_takeaway(
    symbol: str,
    target_weight: float,
    conviction: float,
    disagreement_label: str,
    fund_sig: str,
    tech_sig: str,
    sent_sig: str,
) -> str:
    """Translate quantitative signals and debate status into an intuitive plain-English sentence."""
    w_pct = round(target_weight * 100, 1)
    if target_weight >= 0.25:
        if disagreement_label == "CONSENSUS" or conviction >= 0.55:
            return (
                f"🟢 Strong Buy ({w_pct}% weight): Fundamentals ({fund_sig.lower()}), "
                f"price trend ({tech_sig.lower()}), and news align bullishly."
            )
        else:
            return (
                f"🟡 Top Pick with Divergence ({w_pct}% weight): Solid growth "
                f"outweighs technical hesitation. Sized for balanced exposure."
            )
    elif target_weight >= 0.10:
        if disagreement_label == "HIGH_DISAGREEMENT":
            return (
                f"🟡 Divided Agents ({w_pct}% weight): Conflicting signals between "
                f"analysts. Position cautiously sized to limit portfolio downside."
            )
        else:
            return (
                f"🟡 Moderate Stance ({w_pct}% weight): Steady fundamentals with balanced "
                f"risk. Allocated standard core weight."
            )
    else:
        return (
            f"🔴 Cautious / Light ({w_pct}% weight): Weak conviction or elevated risk limits. "
            f"Exposure minimized to preserve virtual capital."
        )


def build_dashboard_view_model(
    result: OrchestrationResult,
    snapshot: Optional[PortfolioSnapshot] = None,
    recent_orders: Optional[list[SimulatedOrder]] = None,
    default_capital: float = 1_000_000.0,
) -> DashboardViewModel:
    """Transform an OrchestrationResult and PortfolioSnapshot into a DashboardViewModel."""
    proposal = result.final_proposal
    debate_rows: list[AssetDebateRow] = []

    for sym in result.symbols:
        syn = proposal.asset_syntheses[sym]
        if syn.disagreement_score >= 0.65:
            d_label = "HIGH_DISAGREEMENT"
        elif syn.disagreement_score >= 0.30:
            d_label = "MODERATE_DISAGREEMENT"
        else:
            d_label = "CONSENSUS"

        t_weight = proposal.target_weights.get(sym, 0.0)
        takeaway = generate_plain_english_takeaway(
            symbol=sym,
            target_weight=t_weight,
            conviction=syn.composite_conviction,
            disagreement_label=d_label,
            fund_sig=syn.fundamental_signal,
            tech_sig=syn.technical_signal,
            sent_sig=syn.sentiment_signal,
        )

        debate_rows.append(
            AssetDebateRow(
                symbol=sym,
                sector=syn.sector,
                fundamental_signal=syn.fundamental_signal,
                technical_signal=syn.technical_signal,
                sentiment_signal=syn.sentiment_signal,
                composite_conviction=syn.composite_conviction,
                disagreement_score=syn.disagreement_score,
                disagreement_label=d_label,
                target_weight=t_weight,
                supporting_sources=syn.supporting_sources,
                plain_english_takeaway=takeaway,
            )
        )

    init_cap = snapshot.initial_capital if snapshot else default_capital
    equity = snapshot.total_equity if snapshot else default_capital
    cash_bal = snapshot.cash if snapshot else default_capital * proposal.cash_weight
    cum_ret = snapshot.cumulative_return if snapshot else 0.0

    rg = result.risk_gate_decision
    var_pct = rg.metrics.daily_var if rg else 0.0
    cvar_pct = rg.metrics.daily_cvar if rg else 0.0
    dd_pct = rg.metrics.max_drawdown if rg else 0.0
    vol_pct = rg.metrics.annualized_volatility if rg else 0.0
    hhi = rg.metrics.hhi_concentration if rg else 0.0
    rg_status = rg.decision if rg else ("BYPASSED" if result.approved_for_execution else "REJECTED")
    violations = rg.violations if rg else []

    risk_panel = DashboardRiskPanel(
        risk_gate_status=rg_status,
        revision_iterations=result.revision_iterations,
        virtual_initial_capital=init_cap,
        portfolio_equity=equity,
        cash_balance=cash_bal,
        cash_weight=proposal.cash_weight,
        cumulative_return=cum_ret,
        daily_var_95_pct=var_pct,
        daily_var_95_dollar=round(var_pct * equity, 2),
        daily_cvar_95_pct=cvar_pct,
        daily_cvar_95_dollar=round(cvar_pct * equity, 2),
        max_drawdown_pct=dd_pct,
        annualized_volatility_pct=vol_pct,
        hhi_concentration=hhi,
        violations=violations,
    )

    macro_regime = (
        result.macro_report.regime_interpretation.regime_classification
        if result.macro_report
        else "NOT_EVALUATED"
    )
    macro_sig = (
        result.macro_report.regime_interpretation.risk_context_signal
        if result.macro_report
        else "NEUTRAL"
    )

    return DashboardViewModel(
        decision_id=result.decision_id,
        as_of_timestamp=result.as_of_timestamp,
        macro_regime=macro_regime,
        macro_risk_signal=macro_sig,
        debate_rows=debate_rows,
        risk_panel=risk_panel,
        recent_orders=list(recent_orders or []),
        workflow_trace_steps=[
            f"[{e.step_index}] {e.node_name}: {e.summary}" for e in result.trace
        ],
    )
