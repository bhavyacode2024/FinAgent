"""Unit tests for Step 12: Dashboard View Models, Markdown Renderer, and Interactive Simulation."""

from datetime import datetime, timedelta, timezone
import pandas as pd

from finagent.agents.orchestrator import FinAgentOrchestrator, OrchestrationInput
from finagent.agents.technical import TechnicalAnalysisInput
from finagent.dashboard import (
    build_dashboard_view_model,
    execute_dashboard_simulation,
    render_dashboard_markdown,
)
from finagent.portfolio.engine import PaperTradingEngine


def test_dashboard_view_model_and_markdown_rendering() -> None:
    """Verify dashboard view-model construction and Markdown rendering."""
    base = datetime(2025, 1, 1, tzinfo=timezone.utc)
    df = pd.DataFrame(
        [
            {
                "timestamp": (base + timedelta(days=i)).isoformat(),
                "open": 100.0 + i,
                "high": 101.0 + i,
                "low": 99.0 + i,
                "close": 100.5 + i,
                "volume": 100_000,
            }
            for i in range(35)
        ]
    )
    as_of = datetime(2025, 2, 10, tzinfo=timezone.utc)
    orch = FinAgentOrchestrator()
    res = orch.run_cycle(
        OrchestrationInput(
            as_of=as_of,
            symbols=["SYNTH_A"],
            sectors={"SYNTH_A": "Tech"},
            technical_inputs={
                "SYNTH_A": TechnicalAnalysisInput(
                    symbol="SYNTH_A", as_of=as_of, ohlcv_dataframe=df
                )
            },
        )
    )

    engine = PaperTradingEngine(initial_capital=1_000_000.0)
    orders, snap = engine.rebalance_to_weights(
        target_weights=res.final_proposal.target_weights,
        prices={"SYNTH_A": 135.0},
        timestamp=as_of,
        decision_id=res.decision_id,
    )

    vm = build_dashboard_view_model(res, snapshot=snap, recent_orders=orders)
    assert vm.decision_id == res.decision_id
    assert len(vm.debate_rows) == 1
    assert vm.debate_rows[0].symbol == "SYNTH_A"
    assert vm.risk_panel.risk_gate_status == "APPROVE"
    assert len(vm.recent_orders) == 1
    assert vm.debate_rows[0].plain_english_takeaway

    md = render_dashboard_markdown(vm)
    assert "FinAgent Live Research & Paper-Trading Dashboard" in md
    assert "SYNTH_A" in md
    assert "APPROVE" in md


def test_execute_dashboard_simulation_end_to_end() -> None:
    """Verify the interactive 3-asset dashboard simulation, backtest, and ablation bundle."""
    sim = execute_dashboard_simulation(
        initial_capital=1_000_000.0,
        max_position_weight=0.35,
        transaction_cost_bps=10.0,
    )
    vm = sim["view_model"]
    assert len(vm.debate_rows) == 3
    symbols = [r.symbol for r in vm.debate_rows]
    assert symbols == ["TECH_ALPHA", "FIN_BETA", "HEALTH_GAMMA"]
    assert sim["finagent_backtest"].steps_evaluated == 4
    assert "full_finagent" in sim["ablation_report"].variants
    assert len(sim["sensitivity_report"].points) == 12


def test_dashboard_tabs_read_only_existing_report_fields() -> None:
    """Regression: Tab 2/3 once read nonexistent attributes (e.g. rationale.conflict_resolution_notes)."""
    from finagent.dashboard.app import (
        fundamental_metric_rows,
        sentiment_article_lines,
        technical_indicator_rows,
    )

    sim = execute_dashboard_simulation()
    res = sim["orchestration_result"]

    rationale = res.final_proposal.rationale
    assert rationale.allocation_summary
    assert rationale.debate_and_disagreement_summary
    assert rationale.macro_and_constraint_notes

    assert res.fundamental_reports and res.technical_reports and res.sentiment_reports
    for sym in res.symbols:
        f_rep = res.fundamental_reports[sym]
        qi = f_rep.qualitative_interpretation
        assert qi.signal and qi.uncertainty_level
        assert len(fundamental_metric_rows(f_rep)) == 7

        t_rep = res.technical_reports[sym]
        assert t_rep.verified_features.deterministic_signal
        assert t_rep.explanation.trend_summary
        assert len(technical_indicator_rows(t_rep)) == 7

        s_rep = res.sentiment_reports[sym]
        assert s_rep.aggregate_sentiment.analyzed_article_count >= 1
        assert s_rep.event_interpretation.event_and_catalyst_summary
        lines = sentiment_article_lines(s_rep)
        assert lines and all("TEST FIXTURE" in ln for ln in lines)

    m = res.macro_report
    assert m is not None
    for s in m.series_summaries.values():
        assert s.title and s.trend_direction


def test_build_dashboard_ticker_feed() -> None:
    from finagent.dashboard.app import build_dashboard_ticker_feed

    sim = execute_dashboard_simulation()

    # USD mode
    mkt_usd, news_usd = build_dashboard_ticker_feed(sim, is_inr=False, fx_rate=84.0)
    assert len(mkt_usd) >= 5
    symbols = [m["symbol"] for m in mkt_usd]
    assert "^GSPC" in symbols
    assert "^DJI" in symbols
    assert "^NSEI" in symbols
    assert any("$" in m["price"] for m in mkt_usd)
    assert len(news_usd) >= 2

    # INR mode
    mkt_inr, news_inr = build_dashboard_ticker_feed(sim, is_inr=True, fx_rate=84.0)
    assert any("₹" in m["price"] for m in mkt_inr)


def test_normalize_youtube_url_supports_live_streams() -> None:
    import streamlit.elements.media as st_media
    from finagent.dashboard.app import DEFAULT_BLOOMBERG_LIVE_URL, normalize_youtube_url

    # User's Bloomberg Live URL (/live/<id>?si=...)
    norm = normalize_youtube_url(DEFAULT_BLOOMBERG_LIVE_URL)
    assert norm == "https://www.youtube.com/watch?v=QB5BNdBFujE"
    # Verify Streamlit's internal YouTube embedder accepts the normalized URL
    assert st_media._reshape_youtube_url(norm) == "https://www.youtube.com/embed/QB5BNdBFujE"

    # Other common formats
    assert normalize_youtube_url("https://youtu.be/QB5BNdBFujE?si=abc") == (
        "https://www.youtube.com/watch?v=QB5BNdBFujE"
    )
    assert normalize_youtube_url("https://www.youtube.com/embed/QB5BNdBFujE") == (
        "https://www.youtube.com/watch?v=QB5BNdBFujE"
    )
    assert normalize_youtube_url("QB5BNdBFujE") == "https://www.youtube.com/watch?v=QB5BNdBFujE"
    assert normalize_youtube_url("") == "https://www.youtube.com/watch?v=QB5BNdBFujE"
