"""Unit tests for Step 9: Multi-Agent Orchestrator and Risk Gate Revision Loop."""

from datetime import datetime, timedelta, timezone
import pandas as pd

from finagent.agents.orchestrator import (
    FinAgentOrchestrator,
    OrchestrationInput,
)
from finagent.agents.technical import TechnicalAnalysisInput
from finagent.risk import RiskLimits, RiskManagerGate


def _make_uptrend_df(days: int = 35) -> pd.DataFrame:
    base = datetime(2025, 1, 1, tzinfo=timezone.utc)
    rows = []
    price = 100.0
    for i in range(days):
        price += 1.5 if i % 2 == 0 else 0.5
        rows.append(
            {
                "timestamp": (base + timedelta(days=i)).isoformat(),
                "open": price - 0.3,
                "high": price + 0.8,
                "low": price - 0.8,
                "close": price,
                "volume": 100_000 + i * 500,
            }
        )
    return pd.DataFrame(rows)


def test_orchestrator_executes_traceable_workflow_and_approves() -> None:
    """Verify full node trace execution and immediate approval on low-risk returns."""
    as_of = datetime(2025, 2, 15, tzinfo=timezone.utc)
    df = _make_uptrend_df(35)
    returns_df = pd.DataFrame({"SYNTH_A": [0.004, -0.002, 0.003, 0.001, -0.001] * 4})

    orchestrator = FinAgentOrchestrator()
    result = orchestrator.run_cycle(
        OrchestrationInput(
            as_of=as_of,
            symbols=["SYNTH_A"],
            sectors={"SYNTH_A": "Tech"},
            technical_inputs={
                "SYNTH_A": TechnicalAnalysisInput(
                    symbol="SYNTH_A",
                    as_of=as_of,
                    ohlcv_dataframe=df,
                )
            },
            asset_returns_df=returns_df,
        )
    )

    assert result.approved_for_execution is True
    assert result.revision_iterations == 0
    assert result.final_proposal.target_weights["SYNTH_A"] > 0.0
    node_names = [e.node_name for e in result.trace]
    assert "technical_node" in node_names
    assert "portfolio_manager_node" in node_names
    assert "risk_gate_node" in node_names


def test_orchestrator_triggers_revision_loop_when_var_limit_exceeded() -> None:
    """Verify Risk Gate REVISE routes back to Portfolio Manager to scale down weights."""
    as_of = datetime(2025, 2, 15, tzinfo=timezone.utc)
    df = _make_uptrend_df(35)
    # High-volatility return series: at 20% weight, 1-day loss is 0.20 * 0.12 = 2.4%
    # Set max_daily_var = 0.018 (1.8%) so initial 20% allocation triggers REVISE,
    # and scaled-down revision passes!
    returns_df = pd.DataFrame({"SYNTH_A": [-0.12, -0.10, 0.01, 0.01, 0.01] * 4})

    strict_gate = RiskManagerGate(
        limits=RiskLimits(max_daily_var=0.018, max_daily_cvar=0.030)
    )
    orchestrator = FinAgentOrchestrator(risk_gate=strict_gate)

    result = orchestrator.run_cycle(
        OrchestrationInput(
            as_of=as_of,
            symbols=["SYNTH_A"],
            sectors={"SYNTH_A": "Tech"},
            technical_inputs={
                "SYNTH_A": TechnicalAnalysisInput(
                    symbol="SYNTH_A",
                    as_of=as_of,
                    ohlcv_dataframe=df,
                )
            },
            asset_returns_df=returns_df,
            max_revisions=3,
        )
    )

    assert result.revision_iterations >= 1
    assert result.approved_for_execution is True
    assert result.final_proposal.target_weights["SYNTH_A"] < 0.20
    pm_steps = [e for e in result.trace if e.node_name == "portfolio_manager_node"]
    assert len(pm_steps) == result.revision_iterations + 1
