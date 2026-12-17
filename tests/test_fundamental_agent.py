"""Unit tests for the FinAgent Fundamental Agent, deterministic financial ratios,
filing retrieval interface, and LLM error/fallback handling.
"""

from datetime import date, datetime, timezone
import math

import numpy as np
from pydantic import ValidationError
import pytest

from finagent.agents import (
    CallableMockLLMProvider,
    FilingSnippet,
    FinancialStatementPeriod,
    FundamentalAgent,
    FundamentalAnalysisInput,
    FundamentalTemporalError,
    InMemoryFilingRetriever,
    LLMServiceUnavailableError,
    QualitativeInterpretation,
    UnconfiguredLLMProvider,
    compute_verified_financial_metrics,
)


def _sample_previous_period() -> FinancialStatementPeriod:
    """Synthetic prior-year financial statement for offline testing."""
    return FinancialStatementPeriod(
        fiscal_period="FY2023",
        period_end_date=date(2023, 12, 31),
        filing_date=datetime(2024, 2, 15, 16, 0, 0, tzinfo=timezone.utc),
        source_reference="SYNTH-10K-FY2023",
        revenue=1_000.0,
        operating_income=200.0,
        net_income=150.0,
        operating_cash_flow=250.0,
        capital_expenditures=50.0,
        total_assets=2_000.0,
        total_debt=400.0,
        total_equity=1_000.0,
        cash_and_equivalents=300.0,
        current_assets=800.0,
        current_liabilities=400.0,
    )


def _sample_current_period() -> FinancialStatementPeriod:
    """Synthetic current-year financial statement for offline testing."""
    return FinancialStatementPeriod(
        fiscal_period="FY2024",
        period_end_date=date(2024, 12, 31),
        filing_date=datetime(2025, 2, 14, 16, 0, 0, tzinfo=timezone.utc),
        source_reference="SYNTH-10K-FY2024",
        revenue=1_200.0,
        operating_income=300.0,
        net_income=240.0,
        operating_cash_flow=350.0,
        capital_expenditures=70.0,
        total_assets=2_400.0,
        total_debt=360.0,
        total_equity=1_200.0,
        cash_and_equivalents=460.0,
        current_assets=900.0,
        current_liabilities=450.0,
    )


def _sample_snippets() -> list[FilingSnippet]:
    return [
        FilingSnippet(
            source_id="SYNTH-10K-FY2024#item7-mda",
            symbol="SYNTH",
            filing_type="10-K",
            fiscal_period="FY2024",
            filing_date=datetime(2025, 2, 14, 16, 0, 0, tzinfo=timezone.utc),
            section="Item 7. MD&A",
            excerpt=(
                "Synthetic test excerpt: Enterprise cloud subscriptions expanded 20% year-over-year, "
                "driving operating leverage and higher free cash flow generation."
            ),
        ),
        FilingSnippet(
            source_id="SYNTH-10K-FY2024#item1a-risks",
            symbol="SYNTH",
            filing_type="10-K",
            fiscal_period="FY2024",
            filing_date=datetime(2025, 2, 14, 16, 0, 0, tzinfo=timezone.utc),
            section="Item 1A. Risk Factors",
            excerpt=(
                "Synthetic test excerpt: Supply chain concentration in semiconductor hardware "
                "and foreign exchange volatility represent material business risks."
            ),
        ),
    ]


# ---------------------------------------------------------------------------
# 1. Schema Validation Tests
# ---------------------------------------------------------------------------


def test_schema_validation_rejects_invalid_inputs() -> None:
    """Verify Pydantic schemas reject infinite values, invalid signals, and out-of-bounds confidence."""
    with pytest.raises(ValidationError):
        FinancialStatementPeriod(
            fiscal_period="FY2024",
            period_end_date=date(2024, 12, 31),
            filing_date=datetime(2025, 2, 14, tzinfo=timezone.utc),
            source_reference="SYNTH-10K",
            revenue=math.inf,
        )

    with pytest.raises(ValidationError):
        QualitativeInterpretation(
            revenue_and_growth_view="Valid text",
            profitability_and_cash_flow_view="Valid text",
            leverage_and_balance_sheet_view="Valid text",
            signal="BULLISH",
            confidence=1.5,  # Out of [0.0, 1.0] range
            uncertainty_level="LOW",
        )


# ---------------------------------------------------------------------------
# 2. Deterministic Financial Ratio Calculation Tests
# ---------------------------------------------------------------------------


def test_deterministic_financial_metrics_exact_arithmetic() -> None:
    """Verify exact numerical outputs for all deterministic ratios."""
    prev = _sample_previous_period()
    curr = _sample_current_period()

    metrics = compute_verified_financial_metrics(
        symbol="synth", current=curr, previous=prev
    )

    assert metrics.symbol == "SYNTH"
    assert metrics.source_references == ["SYNTH-10K-FY2024", "SYNTH-10K-FY2023"]
    assert metrics.missing_or_uncomputable_metrics == []

    # (1200 - 1000) / 1000 = 0.20 (20%)
    assert np.isclose(metrics.revenue_growth_rate or 0.0, 0.20, rtol=1e-12)
    # 300 / 1200 = 0.25 (25%)
    assert np.isclose(metrics.operating_margin or 0.0, 0.25, rtol=1e-12)
    # 240 / 1200 = 0.20 (20%)
    assert np.isclose(metrics.net_profit_margin or 0.0, 0.20, rtol=1e-12)
    # 240 / 1200 = 0.20 (20%)
    assert np.isclose(metrics.return_on_equity or 0.0, 0.20, rtol=1e-12)
    # 240 / 2400 = 0.10 (10%)
    assert np.isclose(metrics.return_on_assets or 0.0, 0.10, rtol=1e-12)
    # 350 - 70 = 280.0
    assert np.isclose(metrics.free_cash_flow or 0.0, 280.0, rtol=1e-12)
    # 280 / 1200 = 0.233333333333
    assert np.isclose(metrics.fcf_margin or 0.0, 280.0 / 1200.0, rtol=1e-12)
    # 360 / 1200 = 0.30
    assert np.isclose(metrics.debt_to_equity or 0.0, 0.30, rtol=1e-12)
    # 360 - 460 = -100.0 (net cash position)
    assert np.isclose(metrics.net_debt or 0.0, -100.0, rtol=1e-12)
    # 900 / 450 = 2.0
    assert np.isclose(metrics.current_ratio or 0.0, 2.0, rtol=1e-12)


# ---------------------------------------------------------------------------
# 3. Missing Fields and Zero/Negative Denominator Handling Tests
# ---------------------------------------------------------------------------


def test_missing_fields_and_negative_equity_handled_gracefully() -> None:
    """Verify missing fields and non-positive denominators do not crash and record audit reasons."""
    sparse_period = FinancialStatementPeriod(
        fiscal_period="FY2024",
        period_end_date=date(2024, 12, 31),
        filing_date=datetime(2025, 2, 14, tzinfo=timezone.utc),
        source_reference="SYNTH-SPARSE-10K",
        revenue=500.0,
        operating_income=None,  # Missing
        net_income=50.0,
        operating_cash_flow=None,  # Missing
        capital_expenditures=20.0,
        total_debt=200.0,
        total_equity=-50.0,  # Negative equity (insolvency / buybacks)
    )

    metrics = compute_verified_financial_metrics(
        symbol="SPARSE", current=sparse_period, previous=None
    )

    assert metrics.reported_revenue == 500.0
    assert metrics.net_profit_margin == 0.10
    assert metrics.revenue_growth_rate is None
    assert metrics.operating_margin is None
    assert metrics.free_cash_flow is None
    assert metrics.fcf_margin is None
    assert metrics.return_on_equity is None
    assert metrics.debt_to_equity is None
    assert metrics.current_ratio is None

    assert any("revenue_growth_rate" in m for m in metrics.missing_or_uncomputable_metrics)
    assert any("operating_margin" in m for m in metrics.missing_or_uncomputable_metrics)
    assert any("free_cash_flow" in m for m in metrics.missing_or_uncomputable_metrics)
    assert any("debt_to_equity" in m for m in metrics.missing_or_uncomputable_metrics)


# ---------------------------------------------------------------------------
# 4. Retrieval Interface & Temporal Integrity (Zero Look-Ahead Bias) Tests
# ---------------------------------------------------------------------------


def test_temporal_integrity_rejects_future_statements_and_filters_future_snippets() -> None:
    """Verify statements filed after `as_of` raise an error and future snippets are excluded."""
    curr = _sample_current_period()  # filed 2025-02-14
    agent = FundamentalAgent()

    # Decision time BEFORE the FY2024 10-K filing date must be rejected
    early_input = FundamentalAnalysisInput(
        symbol="SYNTH",
        as_of=datetime(2025, 1, 31, tzinfo=timezone.utc),
        current_period=curr,
    )
    with pytest.raises(FundamentalTemporalError, match="Look-ahead violation"):
        agent.analyze(early_input)

    # Retriever must filter out any snippet filed after `as_of`
    future_snippet = FilingSnippet(
        source_id="SYNTH-8K-FUTURE",
        symbol="SYNTH",
        filing_type="8-K",
        fiscal_period="Q1-2025",
        filing_date=datetime(2025, 5, 1, tzinfo=timezone.utc),
        excerpt="Future event after decision timestamp.",
    )
    retriever = InMemoryFilingRetriever(_sample_snippets() + [future_snippet])
    results = retriever.retrieve(
        symbol="SYNTH",
        query="revenue risks",
        as_of=datetime(2025, 3, 1, tzinfo=timezone.utc),
    )
    retrieved_ids = [s.source_id for s in results]
    assert "SYNTH-8K-FUTURE" not in retrieved_ids
    assert len(retrieved_ids) == 2


# ---------------------------------------------------------------------------
# 5. Structured LLM Synthesis & Anti-Fabrication Citation Filtering Tests
# ---------------------------------------------------------------------------


def test_fundamental_agent_with_mock_llm_and_citation_sanitization() -> None:
    """Verify agent combines deterministic metrics with LLM output and strips fabricated citations."""
    mock_payload = {
        "revenue_and_growth_view": "Revenue grew 20.00% YoY to 1,200.00 USD.",
        "profitability_and_cash_flow_view": "Operating margin reached 25.00% with 280.00 USD FCF.",
        "leverage_and_balance_sheet_view": "Conservative leverage at 0.30x debt-to-equity and net cash.",
        "material_business_risks": [
            "Semiconductor supply chain concentration",
            "Foreign exchange volatility",
        ],
        "positive_drivers": ["20% enterprise cloud subscription growth"],
        "negative_drivers": ["Hardware supply chain concentration"],
        "cited_source_ids": [
            "SYNTH-10K-FY2024",
            "SYNTH-10K-FY2024#item1a-risks",
            "FABRICATED-CITATION-ID-999",  # Should be stripped automatically!
        ],
        "signal": "BULLISH",
        "confidence": 0.82,
        "uncertainty_level": "LOW",
        "uncertainty_reasons": [],
    }

    llm = CallableMockLLMProvider(response_payload=mock_payload, name="mock_test_llm")
    retriever = InMemoryFilingRetriever(_sample_snippets())
    agent = FundamentalAgent(llm_provider=llm, retriever=retriever)

    analysis_input = FundamentalAnalysisInput(
        symbol="SYNTH",
        as_of=datetime(2025, 3, 1, tzinfo=timezone.utc),
        current_period=_sample_current_period(),
        previous_period=_sample_previous_period(),
    )

    report = agent.analyze(analysis_input)

    assert report.degraded_mode is False
    assert report.verified_metrics.revenue_growth_rate == 0.20
    assert report.qualitative_interpretation.signal == "BULLISH"
    # Verify fabricated citation was stripped
    assert "FABRICATED-CITATION-ID-999" not in report.qualitative_interpretation.cited_source_ids
    assert "SYNTH-10K-FY2024" in report.qualitative_interpretation.cited_source_ids
    assert any("Removed unverified citation" in w for w in report.warnings)


# ---------------------------------------------------------------------------
# 6. Invalid LLM Responses & Unavailable Model Service Fallback Tests
# ---------------------------------------------------------------------------


def test_unavailable_or_invalid_llm_falls_back_gracefully() -> None:
    """Verify unavailable LLM or malformed JSON triggers degraded_mode without losing metrics."""
    # Case A: Unconfigured / Unavailable LLM service
    agent_unconfigured = FundamentalAgent(
        llm_provider=UnconfiguredLLMProvider(),
        retriever=InMemoryFilingRetriever(_sample_snippets()),
    )
    analysis_input = FundamentalAnalysisInput(
        symbol="SYNTH",
        as_of=datetime(2025, 3, 1, tzinfo=timezone.utc),
        current_period=_sample_current_period(),
        previous_period=_sample_previous_period(),
    )
    report_a = agent_unconfigured.analyze(analysis_input)

    assert report_a.degraded_mode is True
    assert report_a.verified_metrics.free_cash_flow == 280.0
    assert report_a.qualitative_interpretation.uncertainty_level == "HIGH"
    assert any("LLM interpretation fallback triggered" in w for w in report_a.warnings)

    # Case B: Malformed / non-JSON response from LLM
    bad_llm = CallableMockLLMProvider(
        response_payload="{invalid_json_output", name="broken_llm"
    )
    agent_broken = FundamentalAgent(llm_provider=bad_llm)
    report_b = agent_broken.analyze(analysis_input)

    assert report_b.degraded_mode is True
    assert report_b.verified_metrics.operating_margin == 0.25
    assert report_b.qualitative_interpretation.uncertainty_level == "HIGH"

    # Case C: Network timeout / service exception
    failing_llm = CallableMockLLMProvider(
        raise_error=LLMServiceUnavailableError("Connection timed out"),
        name="timeout_llm",
    )
    agent_timeout = FundamentalAgent(llm_provider=failing_llm)
    report_c = agent_timeout.analyze(analysis_input)

    assert report_c.degraded_mode is True
    assert report_c.verified_metrics.debt_to_equity == 0.30
