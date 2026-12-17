"""LangGraph-style Stateful Multi-Agent Orchestrator (Step 9).

Connects the 4 specialist research agents (Fundamental, Technical, Sentiment,
Macro), the Portfolio Manager, and the independent Risk Manager Gate into a
traceable workflow with conditional revision routing.
"""

from datetime import datetime, timezone
from typing import Any, Literal, Optional
import uuid

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from finagent.agents.fundamental import (
    FundamentalAgent,
    FundamentalAnalysisInput,
    FundamentalAnalysisReport,
)
from finagent.agents.llm import LLMProvider, create_llm_provider
from finagent.agents.macro import (
    MacroAgent,
    MacroAnalysisInput,
    MacroAnalysisReport,
)
from finagent.agents.portfolio_manager import (
    AssetResearchBundle,
    PortfolioAllocationInput,
    PortfolioAllocationProposal,
    PortfolioConstraints,
    PortfolioManagerAgent,
)
from finagent.agents.sentiment import (
    SentimentAgent,
    SentimentAnalysisInput,
    SentimentAnalysisReport,
)
from finagent.agents.sentiment_model import FinancialSentimentModel
from finagent.agents.technical import (
    TechnicalAgent,
    TechnicalAnalysisInput,
    TechnicalAnalysisReport,
)
from finagent.data.fred import MacroDataProvider
from finagent.risk.gate import RiskGateDecision, RiskLimits, RiskManagerGate


class WorkflowTraceEvent(BaseModel):
    """Single observable audit step in the multi-agent execution graph."""

    step_index: int
    node_name: str
    timestamp: datetime
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class OrchestrationInput(BaseModel):
    """Input bundle for one multi-agent research and allocation cycle."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    as_of: datetime
    symbols: list[str] = Field(..., min_length=1)
    sectors: dict[str, str] = Field(default_factory=dict)
    fundamental_inputs: dict[str, FundamentalAnalysisInput] = Field(default_factory=dict)
    technical_inputs: dict[str, TechnicalAnalysisInput] = Field(default_factory=dict)
    sentiment_inputs: dict[str, SentimentAnalysisInput] = Field(default_factory=dict)
    macro_input: Optional[MacroAnalysisInput] = None
    asset_returns_df: Optional[pd.DataFrame] = None
    current_weights: dict[str, float] = Field(default_factory=dict)
    current_drawdown: float = 0.0
    constraints: PortfolioConstraints = Field(default_factory=PortfolioConstraints)
    max_revisions: int = Field(default=3, ge=0, le=10)
    enabled_agents: set[
        Literal["fundamental", "technical", "sentiment", "macro", "risk_gate"]
    ] = Field(
        default_factory=lambda: {
            "fundamental",
            "technical",
            "sentiment",
            "macro",
            "risk_gate",
        }
    )


class OrchestrationResult(BaseModel):
    """Complete traceable result of a multi-agent decision cycle."""

    decision_id: str
    as_of_timestamp: datetime
    symbols: list[str]
    fundamental_reports: dict[str, FundamentalAnalysisReport]
    technical_reports: dict[str, TechnicalAnalysisReport]
    sentiment_reports: dict[str, SentimentAnalysisReport]
    macro_report: Optional[MacroAnalysisReport] = None
    final_proposal: PortfolioAllocationProposal
    risk_gate_decision: Optional[RiskGateDecision] = None
    revision_iterations: int
    approved_for_execution: bool
    trace: list[WorkflowTraceEvent]


class FinAgentOrchestrator:
    """Stateful multi-agent graph orchestrator with Risk Gate revision loop."""

    def __init__(
        self,
        fundamental_agent: Optional[FundamentalAgent] = None,
        technical_agent: Optional[TechnicalAgent] = None,
        sentiment_agent: Optional[SentimentAgent] = None,
        macro_agent: Optional[MacroAgent] = None,
        portfolio_manager: Optional[PortfolioManagerAgent] = None,
        risk_gate: Optional[RiskManagerGate] = None,
    ) -> None:
        self.fundamental_agent = fundamental_agent or FundamentalAgent()
        self.technical_agent = technical_agent or TechnicalAgent()
        self.sentiment_agent = sentiment_agent or SentimentAgent()
        self.macro_agent = macro_agent or MacroAgent()
        self.portfolio_manager = portfolio_manager or PortfolioManagerAgent()
        self.risk_gate = risk_gate or RiskManagerGate()

    def run_cycle(self, cycle_input: OrchestrationInput) -> OrchestrationResult:
        """Execute the full stateful workflow for decision timestamp `as_of`."""
        decision_id = f"dec-{uuid.uuid4().hex[:12]}"
        trace: list[WorkflowTraceEvent] = []

        def _record(node: str, summary: str, details: Optional[dict[str, Any]] = None) -> None:
            trace.append(
                WorkflowTraceEvent(
                    step_index=len(trace) + 1,
                    node_name=node,
                    timestamp=datetime.now(timezone.utc),
                    summary=summary,
                    details=details or {},
                )
            )

        symbols = [s.strip().upper() for s in cycle_input.symbols]
        f_reports: dict[str, FundamentalAnalysisReport] = {}
        t_reports: dict[str, TechnicalAnalysisReport] = {}
        s_reports: dict[str, SentimentAnalysisReport] = {}
        m_report: Optional[MacroAnalysisReport] = None

        # Node 1: Fundamental Agent
        if "fundamental" in cycle_input.enabled_agents:
            for sym in symbols:
                if sym in cycle_input.fundamental_inputs:
                    f_reports[sym] = self.fundamental_agent.analyze(
                        cycle_input.fundamental_inputs[sym]
                    )
            _record(
                "fundamental_node",
                f"Executed Fundamental Agent for {len(f_reports)} symbol(s).",
                {"symbols": sorted(f_reports.keys())},
            )

        # Node 2: Technical Agent
        if "technical" in cycle_input.enabled_agents:
            for sym in symbols:
                if sym in cycle_input.technical_inputs:
                    t_reports[sym] = self.technical_agent.analyze(
                        cycle_input.technical_inputs[sym]
                    )
            _record(
                "technical_node",
                f"Executed Technical Agent for {len(t_reports)} symbol(s).",
                {"symbols": sorted(t_reports.keys())},
            )

        # Node 3: Sentiment Agent
        if "sentiment" in cycle_input.enabled_agents:
            for sym in symbols:
                if sym in cycle_input.sentiment_inputs:
                    s_reports[sym] = self.sentiment_agent.analyze(
                        cycle_input.sentiment_inputs[sym]
                    )
            _record(
                "sentiment_node",
                f"Executed Sentiment Agent for {len(s_reports)} symbol(s).",
                {"symbols": sorted(s_reports.keys())},
            )

        # Node 4: Macro Agent
        if "macro" in cycle_input.enabled_agents and cycle_input.macro_input is not None:
            m_report = self.macro_agent.analyze(cycle_input.macro_input)
            _record(
                "macro_node",
                f"Executed Macro Agent (regime={m_report.regime_interpretation.regime_classification}).",
                {
                    "regime": m_report.regime_interpretation.regime_classification,
                    "risk_signal": m_report.regime_interpretation.risk_context_signal,
                },
            )

        # Build AssetResearchBundles
        bundles = [
            AssetResearchBundle(
                symbol=sym,
                sector=cycle_input.sectors.get(sym, "UNCLASSIFIED"),
                fundamental_report=f_reports.get(sym),
                technical_report=t_reports.get(sym),
                sentiment_report=s_reports.get(sym),
            )
            for sym in symbols
        ]

        # Node 5 & 6: Portfolio Manager <-> Risk Manager Gate Loop
        revision_count = 0
        risk_revision_factor = 1.0
        revision_notes: list[str] = []
        proposal: Optional[PortfolioAllocationProposal] = None
        risk_decision: Optional[RiskGateDecision] = None
        approved = False

        while True:
            proposal = self.portfolio_manager.allocate(
                PortfolioAllocationInput(
                    as_of=cycle_input.as_of,
                    asset_bundles=bundles,
                    macro_report=m_report,
                    current_weights=cycle_input.current_weights,
                    constraints=cycle_input.constraints,
                    risk_revision_factor=risk_revision_factor,
                    revision_notes=revision_notes,
                )
            )
            _record(
                "portfolio_manager_node",
                f"Proposed target weights (iteration {revision_count}, "
                f"invested={proposal.total_invested_weight:.2%}, cash={proposal.cash_weight:.2%}).",
                {
                    "iteration": revision_count,
                    "target_weights": proposal.target_weights,
                    "cash_weight": proposal.cash_weight,
                },
            )

            if "risk_gate" not in cycle_input.enabled_agents:
                approved = True
                _record(
                    "risk_gate_bypassed",
                    "Risk gate disabled in enabled_agents (ablation mode).",
                )
                break

            risk_decision = self.risk_gate.evaluate(
                proposal=proposal,
                asset_returns_df=cycle_input.asset_returns_df,
                current_portfolio_drawdown=cycle_input.current_drawdown,
            )
            _record(
                "risk_gate_node",
                f"Risk Manager returned {risk_decision.decision} "
                f"(violations={len(risk_decision.violations)}).",
                {
                    "decision": risk_decision.decision,
                    "violations": risk_decision.violations,
                    "daily_var": risk_decision.metrics.daily_var,
                    "daily_cvar": risk_decision.metrics.daily_cvar,
                },
            )

            if risk_decision.decision == "APPROVE":
                approved = True
                break

            if revision_count >= cycle_input.max_revisions:
                # Fallback to 100% cash defensive allocation if max revisions exhausted
                zero_weights = {sym: 0.0 for sym in symbols}
                proposal = proposal.model_copy(
                    update={
                        "target_weights": zero_weights,
                        "cash_weight": 1.0,
                        "total_invested_weight": 0.0,
                        "warnings": proposal.warnings
                        + ["Max risk revisions exhausted; defaulted to 100% cash."],
                    }
                )
                approved = False
                _record(
                    "risk_fallback_cash",
                    "Max risk revisions reached without approval; holding 100% cash.",
                )
                break

            revision_count += 1
            risk_revision_factor = round(
                risk_revision_factor * risk_decision.recommended_revision_factor, 4
            )
            revision_notes = [
                f"Revision {revision_count} triggered by Risk Gate: {v}"
                for v in risk_decision.violations
            ]

        assert proposal is not None
        return OrchestrationResult(
            decision_id=decision_id,
            as_of_timestamp=cycle_input.as_of,
            symbols=symbols,
            fundamental_reports=f_reports,
            technical_reports=t_reports,
            sentiment_reports=s_reports,
            macro_report=m_report,
            final_proposal=proposal,
            risk_gate_decision=risk_decision,
            revision_iterations=revision_count,
            approved_for_execution=approved,
            trace=trace,
        )


def build_configured_orchestrator(
    llm_provider: Optional[LLMProvider] = None,
    sentiment_model: Optional[FinancialSentimentModel] = None,
    macro_provider: Optional[MacroDataProvider] = None,
    risk_limits: Optional[RiskLimits] = None,
) -> FinAgentOrchestrator:
    """Build a `FinAgentOrchestrator` sharing one configured `LLMProvider` across all agents."""
    llm = llm_provider or create_llm_provider()
    return FinAgentOrchestrator(
        fundamental_agent=FundamentalAgent(llm_provider=llm),
        technical_agent=TechnicalAgent(llm_provider=llm),
        sentiment_agent=SentimentAgent(
            sentiment_model=sentiment_model,
            llm_provider=llm,
        ),
        macro_agent=MacroAgent(
            data_provider=macro_provider,
            llm_provider=llm,
        ),
        portfolio_manager=PortfolioManagerAgent(llm_provider=llm),
        risk_gate=RiskManagerGate(limits=risk_limits),
    )
