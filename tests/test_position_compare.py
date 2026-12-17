"""Offline tests for position comparison (TEST FIXTURE prices, not real quotes)."""

from datetime import date

import pandas as pd
import pytest

from finagent.data.providers.base import EmptyMarketDataError, MarketDataProvider
from finagent.portfolio.position_compare import compare_position, fetch_latest_price


class _FixtureProvider(MarketDataProvider):
    """TEST FIXTURE provider with fabricated closes."""

    @property
    def provider_name(self) -> str:
        return "test_fixture"

    def fetch_ohlcv(self, symbol, start_date, end_date):
        ts = pd.to_datetime(["2024-01-02", "2024-01-03"], utc=True)
        return pd.DataFrame({"timestamp": ts, "close": [100.0, 120.0]})


class _EmptyProvider(_FixtureProvider):
    def fetch_ohlcv(self, symbol, start_date, end_date):
        raise EmptyMarketDataError("empty")


def test_pnl_and_blended_cost_exact() -> None:
    r = compare_position("abc", shares=10, avg_cost=100, current_price=120, new_investment=1200)
    assert r.symbol == "ABC"
    assert r.cost_basis == 1000
    assert r.market_value == 1200
    assert r.unrealized_pnl == 200
    assert r.unrealized_return == pytest.approx(0.2)
    assert r.price_vs_cost == pytest.approx(0.2)
    assert r.new_shares == pytest.approx(10)
    assert r.blended_avg_cost == pytest.approx(110)
    assert r.breakeven_move == pytest.approx(110 / 120 - 1)
    assert r.total_value_after == pytest.approx(2400)


def test_new_position_only() -> None:
    r = compare_position("X", 0, 0, 50, new_investment=500)
    assert r.new_shares == pytest.approx(10)
    assert r.blended_avg_cost == pytest.approx(50)
    assert r.unrealized_return == 0


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(shares=1, avg_cost=1, current_price=0),
        dict(shares=-1, avg_cost=1, current_price=1),
        dict(shares=1, avg_cost=0, current_price=1),
        dict(shares=0, avg_cost=0, current_price=1),
    ],
)
def test_invalid_inputs_raise(kwargs) -> None:
    with pytest.raises(ValueError):
        compare_position("X", **kwargs)


def test_fetch_latest_price_uses_last_close() -> None:
    p = fetch_latest_price(_FixtureProvider(), "abc", today=date(2024, 1, 5))
    assert p.price == 120.0
    assert p.as_of == date(2024, 1, 3)
    assert p.source == "test_fixture"


def test_fetch_latest_price_propagates_provider_error() -> None:
    with pytest.raises(EmptyMarketDataError):
        fetch_latest_price(_EmptyProvider(), "abc")


def test_index_name_is_mapped_to_yahoo_symbol() -> None:
    from finagent.portfolio.position_compare import normalize_symbol

    assert normalize_symbol(" dow  jones ") == "^DJI"
    assert normalize_symbol("aapl") == "AAPL"
    assert normalize_symbol("DOW") == "DOW"
    assert fetch_latest_price(_FixtureProvider(), "Dow Jones", today=date(2024, 1, 5)).symbol == "^DJI"


def test_is_indian_ticker() -> None:
    from finagent.portfolio.position_compare import is_indian_ticker

    assert is_indian_ticker("RELIANCE.NS") is True
    assert is_indian_ticker("tcs.bo") is True
    assert is_indian_ticker("^NSEI") is True
    assert is_indian_ticker("Nifty 50") is True
    assert is_indian_ticker("Sensex") is True
    assert is_indian_ticker("AAPL") is False
    assert is_indian_ticker("^DJI") is False


def test_currency_conversion() -> None:
    from finagent.portfolio.position_compare import convert_currency

    # USD to INR
    assert convert_currency(100.0, "USD", "INR", usd_to_inr_rate=84.0) == pytest.approx(8400.0)
    assert convert_currency(100.0, "$", "₹", usd_to_inr_rate=84.0) == pytest.approx(8400.0)

    # INR to USD
    assert convert_currency(8400.0, "INR", "USD", usd_to_inr_rate=84.0) == pytest.approx(100.0)
    assert convert_currency(8400.0, "₹", "$", usd_to_inr_rate=84.0) == pytest.approx(100.0)

    # Identity
    assert convert_currency(50.0, "USD", "USD") == pytest.approx(50.0)
    assert convert_currency(50.0, "INR", "INR") == pytest.approx(50.0)

    # Invalid rate
    with pytest.raises(ValueError):
        convert_currency(100.0, "INR", "USD", usd_to_inr_rate=0.0)


def test_simulate_what_if_exit() -> None:
    from finagent.portfolio.position_compare import simulate_what_if_exit

    # 10 shares @ $100 ($1000) + $1200 @ $120 (10 shares) => 20 shares, $2200 invested
    comp = compare_position("ABC", shares=10, avg_cost=100, current_price=120, new_investment=1200)
    wif = simulate_what_if_exit(comp, target_price=150.0)
    assert wif.total_shares == pytest.approx(20.0)
    assert wif.total_invested == pytest.approx(2200.0)
    assert wif.projected_value == pytest.approx(3000.0)
    assert wif.projected_pnl == pytest.approx(800.0)
    assert wif.projected_return_pct == pytest.approx(800.0 / 2200.0)
    assert wif.price_change_from_current_pct == pytest.approx(0.25)

    with pytest.raises(ValueError):
        simulate_what_if_exit(comp, target_price=0.0)
