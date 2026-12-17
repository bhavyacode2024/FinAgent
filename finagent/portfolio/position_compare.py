"""Compare a user's existing position with a company's latest market price.

All arithmetic is deterministic Python (no LLM). The "latest price" is the most
recent *completed daily close* returned by a `MarketDataProvider`; it is NOT a
real-time tick quote. Educational simulation only, not investment advice.
"""

from datetime import date, timedelta

import pandas as pd
from pydantic import BaseModel, Field

from finagent.data.providers.base import MarketDataProvider

# Common index names -> Yahoo Finance symbols (indices use a "^" prefix).
INDEX_ALIASES: dict[str, str] = {
    "DOW JONES": "^DJI",
    "DOW JONES INDUSTRIAL AVERAGE": "^DJI",
    "DJIA": "^DJI",
    "S&P 500": "^GSPC",
    "S&P500": "^GSPC",
    "SP500": "^GSPC",
    "NASDAQ": "^IXIC",
    "NASDAQ COMPOSITE": "^IXIC",
    "NIFTY 50": "^NSEI",
    "NIFTY": "^NSEI",
    "SENSEX": "^BSESN",
}


def normalize_symbol(raw: str) -> str:
    """Upper-case a ticker and map well-known index names to Yahoo symbols.

    Note: company names are NOT resolved (e.g. "Apple" is not "AAPL"); enter
    the exchange ticker. "DOW" is Dow Inc. (a company), not the index.
    """
    cleaned = " ".join(raw.strip().upper().split())
    return INDEX_ALIASES.get(cleaned, cleaned)


DEFAULT_USD_INR_RATE: float = 84.0


def is_indian_ticker(symbol: str) -> bool:
    """Return True if symbol is traded on NSE/BSE or is an Indian index (prices in INR)."""
    s = normalize_symbol(symbol).upper()
    return s.endswith(".NS") or s.endswith(".BO") or s in {"^NSEI", "^BSESN"}


def convert_currency(
    amount: float,
    from_currency: str,
    to_currency: str,
    usd_to_inr_rate: float = DEFAULT_USD_INR_RATE,
) -> float:
    """Convert an amount deterministically between USD ($) and INR (₹)."""
    from_c = from_currency.strip().upper()
    to_c = to_currency.strip().upper()
    if from_c == to_c or from_c in {"USD", "$"} and to_c in {"USD", "$"}:
        return amount
    if from_c in {"INR", "₹"} and to_c in {"INR", "₹"}:
        return amount
    if from_c in {"USD", "$"} and to_c in {"INR", "₹"}:
        return amount * usd_to_inr_rate
    if from_c in {"INR", "₹"} and to_c in {"USD", "$"}:
        if usd_to_inr_rate <= 0:
            raise ValueError("usd_to_inr_rate must be positive.")
        return amount / usd_to_inr_rate
    raise ValueError(f"Unsupported currency conversion: {from_currency} -> {to_currency}")


class LatestPrice(BaseModel):
    """Latest completed daily close with its source and observation date."""

    symbol: str
    price: float = Field(gt=0)
    as_of: date
    source: str


class PositionComparison(BaseModel):
    """Result of comparing an existing position with a current price.

    Formulas:
        cost_basis        = shares * avg_cost
        market_value      = shares * current_price
        unrealized_pnl    = market_value - cost_basis
        unrealized_return = unrealized_pnl / cost_basis
        price_vs_cost     = current_price / avg_cost - 1
    If `new_investment` > 0 (cash to add at current price, no fees):
        new_shares        = new_investment / current_price
        blended_avg_cost  = (cost_basis + new_investment) / (shares + new_shares)
        breakeven_move    = blended_avg_cost / current_price - 1
    """

    symbol: str
    current_price: float
    shares: float
    avg_cost: float
    cost_basis: float
    market_value: float
    unrealized_pnl: float
    unrealized_return: float
    price_vs_cost: float
    new_investment: float = 0.0
    new_shares: float = 0.0
    total_shares_after: float
    blended_avg_cost: float
    total_value_after: float
    breakeven_move: float


def compare_position(
    symbol: str,
    shares: float,
    avg_cost: float,
    current_price: float,
    new_investment: float = 0.0,
) -> PositionComparison:
    """Compute P&L of the current holding and the effect of adding more cash.

    Raises:
        ValueError: On non-positive price/avg_cost, negative shares/investment,
            or when there is neither an existing position nor a new investment.
    """
    if current_price <= 0:
        raise ValueError("current_price must be positive.")
    if shares < 0 or new_investment < 0:
        raise ValueError("shares and new_investment cannot be negative.")
    if shares > 0 and avg_cost <= 0:
        raise ValueError("avg_cost must be positive when shares > 0.")
    if shares == 0 and new_investment == 0:
        raise ValueError("Provide existing shares or a new investment amount.")

    cost_basis = shares * avg_cost
    market_value = shares * current_price
    pnl = market_value - cost_basis
    ret = pnl / cost_basis if cost_basis > 0 else 0.0
    vs_cost = current_price / avg_cost - 1 if shares > 0 else 0.0

    new_shares = new_investment / current_price
    total_shares = shares + new_shares
    blended = (cost_basis + new_investment) / total_shares
    return PositionComparison(
        symbol=symbol.strip().upper(),
        current_price=current_price,
        shares=shares,
        avg_cost=avg_cost,
        cost_basis=cost_basis,
        market_value=market_value,
        unrealized_pnl=pnl,
        unrealized_return=ret,
        price_vs_cost=vs_cost,
        new_investment=new_investment,
        new_shares=new_shares,
        total_shares_after=total_shares,
        blended_avg_cost=blended,
        total_value_after=total_shares * current_price,
        breakeven_move=blended / current_price - 1,
    )


def fetch_latest_price(
    provider: MarketDataProvider,
    symbol: str,
    today: date | None = None,
    lookback_days: int = 10,
) -> LatestPrice:
    """Return the latest completed daily close from a market-data provider.

    Raises provider errors (`MarketDataProviderError` and subclasses) unchanged.
    """
    symbol = normalize_symbol(symbol)
    end = today or date.today()
    df = provider.fetch_ohlcv(symbol, end - timedelta(days=lookback_days), end)
    df = df.dropna(subset=["close"]).sort_values("timestamp")
    last = df.iloc[-1]
    return LatestPrice(
        symbol=symbol.strip().upper(),
        price=float(last["close"]),
        as_of=pd.Timestamp(last["timestamp"]).date(),
        source=provider.provider_name,
    )


class WhatIfExitResult(BaseModel):
    """Projected P&L at a hypothetical future target price after any planned investment."""

    target_price: float = Field(gt=0)
    total_invested: float = Field(ge=0)
    total_shares: float = Field(ge=0)
    projected_value: float
    projected_pnl: float
    projected_return_pct: float
    price_change_from_current_pct: float


def simulate_what_if_exit(
    comparison: PositionComparison,
    target_price: float,
) -> WhatIfExitResult:
    """Deterministically project position value and return at `target_price`."""
    if target_price <= 0:
        raise ValueError("target_price must be positive.")

    total_invested = comparison.cost_basis + comparison.new_investment
    total_shares = comparison.total_shares_after
    projected_value = total_shares * target_price
    projected_pnl = projected_value - total_invested
    projected_return = (projected_pnl / total_invested) if total_invested > 0 else 0.0
    price_move = (target_price / comparison.current_price) - 1.0

    return WhatIfExitResult(
        target_price=target_price,
        total_invested=total_invested,
        total_shares=total_shares,
        projected_value=projected_value,
        projected_pnl=projected_pnl,
        projected_return_pct=projected_return,
        price_change_from_current_pct=price_move,
    )
