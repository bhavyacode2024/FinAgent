"""Offline unit tests for the dashboard visual theme helpers."""

import pytest

from finagent.dashboard.theme import (
    THEME_CSS,
    hero_html,
    kpi_card_html,
    style_figure,
    tone_for_number,
    tone_for_verdict,
)


def test_kpi_and_hero_html_escape_untrusted_text() -> None:
    card = kpi_card_html("<b>x</b>", "<script>1</script>", "a&b", "pos")
    assert "<script>" not in card and "&lt;script&gt;" in card
    assert "a&amp;b" in card and 'class="dlt pos"' in card

    hero = hero_html("T<i>", "sub", ["<bad>"])
    assert "<i>" not in hero and "&lt;bad&gt;" in hero


def test_tone_helpers() -> None:
    assert tone_for_number(0.01) == "pos"
    assert tone_for_number(-0.01) == "neg"
    assert tone_for_number(0.0) == "neutral"
    assert tone_for_verdict("APPROVE") == "pos"
    assert tone_for_verdict("revise") == "neg"
    assert tone_for_verdict("BYPASSED") == "neutral"


def test_style_figure_applies_transparent_dark_layout() -> None:
    go = pytest.importorskip("plotly.graph_objects")
    fig = style_figure(go.Figure(go.Scatter(x=[1, 2], y=[1, 2])), height=300)
    assert fig.layout.height == 300
    assert fig.layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert THEME_CSS.strip().startswith("<style>") and THEME_CSS.strip().endswith("</style>")


def test_ticker_tape_html_escaping_and_structure() -> None:
    from finagent.dashboard.theme import ticker_tape_html

    market_items = [
        {"symbol": "AAPL", "name": "Apple", "price": "$150.00", "change": "+1.2%", "tone": "pos"},
        {"symbol": "TSLA", "name": "<alert>", "price": "$200.00", "change": "-0.5%", "tone": "neg"},
    ]
    news_items = [
        {"tag": "BREAKING", "headline": "Fed rate cut expected <soon>"},
    ]

    html = ticker_tape_html(market_items, news_items, badge_label="TEST PULSE")
    assert "TEST PULSE" in html
    assert "fa-ticker-wrap" in html
    assert "fa-ticker-content" in html
    assert "AAPL" in html
    assert "&lt;alert&gt;" in html
    assert "&lt;soon&gt;" in html
    assert "<alert>" not in html
    assert "<soon>" not in html
    assert "▲ +1.2%" in html
    assert "▼ -0.5%" in html


def test_glassy_v2_bento_and_executive_helpers_escape_html() -> None:
    from finagent.dashboard.theme import (
        bento_balance_card_html,
        executive_brief_html,
        risk_limit_meter_html,
    )

    featured_card = kpi_card_html("Risk", "APPROVE", "0 rev", "pos", featured=True)
    assert "fa-kpi featured" in featured_card

    bal = bento_balance_card_html(
        equity_str="$1,000,000.00",
        currency_label="<USD>",
        return_delta="+2.1%",
        return_tone="pos",
        cash_str="$250,000",
        invested_str="$750,000",
        verdict="APPROVE",
    )
    assert "fa-balance-card" in bal
    assert "&lt;USD&gt;" in bal and "<USD>" not in bal
    assert "#047857" in bal

    neg_bal = bento_balance_card_html(
        equity_str="$950,000.00",
        currency_label="USD",
        return_delta="-5.0%",
        return_tone="neg",
        cash_str="$250,000",
        invested_str="$700,000",
        verdict="REVISE",
    )
    assert "dlt neg" in neg_bal
    assert "#b91c1c" in neg_bal
    assert "#047857" not in neg_bal

    meter = risk_limit_meter_html(
        var_pct=0.015,
        max_var_limit=0.025,
        var_dollar_str="$15,000",
        cash_weight=0.25,
        min_cash_weight=0.10,
    )
    assert "fa-progress-track" in meter
    assert "60% used" in meter

    brief = executive_brief_html(
        risk_status="APPROVE",
        revision_iterations=1,
        alloc_summary_str="AAPL (30%)",
        cash_balance_str="$250,000",
        cash_weight=0.25,
        rationale_summary="<script>bad</script>Balanced tilt",
        var_dollar_str="$15,000",
        var_pct=0.015,
    )
    assert "fa-exec-brief" in brief
    assert "<script>" not in brief and "&lt;script&gt;" in brief
