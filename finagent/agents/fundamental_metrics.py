"""Deterministic financial statement ratio and metric calculations.

All arithmetic in this module is executed strictly in Python. LLMs must never
compute or override these figures.
"""

from datetime import date, datetime, timezone
import math
from typing import Optional

from pydantic import BaseModel, Field, field_validator


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class FinancialStatementPeriod(BaseModel):
    """Reported financial statement figures for a single accounting period."""

    fiscal_period: str = Field(
        ..., min_length=1, description="Period label (e.g., 'FY2024', 'Q3-2024')"
    )
    period_end_date: date = Field(..., description="Accounting period end date")
    filing_date: datetime = Field(
        ...,
        description="UTC timestamp when the filing became publicly available",
    )
    source_reference: str = Field(
        ...,
        min_length=1,
        description="Citation ID for this statement (e.g., '0000320193-24-000106')",
    )
    currency: str = Field(default="USD", min_length=1)

    # Income Statement
    revenue: Optional[float] = None
    operating_income: Optional[float] = None
    net_income: Optional[float] = None

    # Cash Flow Statement (capital_expenditures magnitude treated as outflow)
    operating_cash_flow: Optional[float] = None
    capital_expenditures: Optional[float] = None

    # Balance Sheet
    total_assets: Optional[float] = None
    total_debt: Optional[float] = None
    total_equity: Optional[float] = None
    cash_and_equivalents: Optional[float] = None
    current_assets: Optional[float] = None
    current_liabilities: Optional[float] = None

    @field_validator("filing_date")
    @classmethod
    def normalize_filing_date(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @field_validator(
        "revenue",
        "operating_income",
        "net_income",
        "operating_cash_flow",
        "capital_expenditures",
        "total_assets",
        "total_debt",
        "total_equity",
        "cash_and_equivalents",
        "current_assets",
        "current_liabilities",
    )
    @classmethod
    def reject_nan_or_inf(cls, value: Optional[float]) -> Optional[float]:
        if value is None:
            return None
        if math.isnan(value):
            return None
        if math.isinf(value):
            raise ValueError("Financial statement figures cannot be infinite.")
        return float(value)


class VerifiedFinancialMetrics(BaseModel):
    """Deterministically verified financial figures and ratios.

    Strictly separated from qualitative LLM interpretations.
    """

    symbol: str
    currency: str = "USD"
    current_fiscal_period: str
    previous_fiscal_period: Optional[str] = None
    source_references: list[str]

    # Verified Reported Figures (Current Period)
    reported_revenue: Optional[float] = None
    reported_operating_income: Optional[float] = None
    reported_net_income: Optional[float] = None
    reported_operating_cash_flow: Optional[float] = None
    reported_capital_expenditures: Optional[float] = None
    reported_total_debt: Optional[float] = None
    reported_total_equity: Optional[float] = None
    reported_cash_and_equivalents: Optional[float] = None

    # Deterministically Calculated Ratios
    revenue_growth_rate: Optional[float] = Field(
        default=None, description="(Rev_t - Rev_{t-1}) / |Rev_{t-1}|"
    )
    operating_margin: Optional[float] = Field(
        default=None, description="Operating Income / Revenue"
    )
    net_profit_margin: Optional[float] = Field(
        default=None, description="Net Income / Revenue"
    )
    return_on_equity: Optional[float] = Field(
        default=None, description="Net Income / Total Equity (when Total Equity > 0)"
    )
    return_on_assets: Optional[float] = Field(
        default=None, description="Net Income / Total Assets (when Total Assets > 0)"
    )
    free_cash_flow: Optional[float] = Field(
        default=None, description="Operating Cash Flow - |Capital Expenditures|"
    )
    fcf_margin: Optional[float] = Field(
        default=None, description="Free Cash Flow / Revenue"
    )
    debt_to_equity: Optional[float] = Field(
        default=None, description="Total Debt / Total Equity (when Total Equity > 0)"
    )
    net_debt: Optional[float] = Field(
        default=None, description="Total Debt - Cash and Equivalents"
    )
    current_ratio: Optional[float] = Field(
        default=None,
        description="Current Assets / Current Liabilities (when Current Liabilities > 0)",
    )

    missing_or_uncomputable_metrics: list[str] = Field(
        default_factory=list,
        description="Audit list of metrics that could not be computed due to missing inputs",
    )


def compute_verified_financial_metrics(
    symbol: str,
    current: FinancialStatementPeriod,
    previous: Optional[FinancialStatementPeriod] = None,
) -> VerifiedFinancialMetrics:
    """Compute deterministic financial ratios from reported statement periods.

    Never fabricates missing numbers; any ratio with missing or invalid
    denominators is set to `None` and recorded in `missing_or_uncomputable_metrics`.
    """
    missing: list[str] = []
    sources = [current.source_reference]
    if previous is not None and previous.source_reference not in sources:
        sources.append(previous.source_reference)

    # 1. Revenue Growth Rate
    rev_growth: Optional[float] = None
    if previous is None:
        missing.append("revenue_growth_rate (no previous_period provided)")
    elif current.revenue is None or previous.revenue is None:
        missing.append("revenue_growth_rate (missing current or prior revenue)")
    elif previous.revenue <= 0:
        missing.append("revenue_growth_rate (non-positive prior revenue)")
    else:
        rev_growth = (current.revenue - previous.revenue) / abs(previous.revenue)

    # 2. Operating Margin & Net Profit Margin
    op_margin: Optional[float] = None
    if current.revenue is None or current.revenue <= 0:
        missing.append("operating_margin (missing or non-positive revenue)")
    elif current.operating_income is None:
        missing.append("operating_margin (missing operating_income)")
    else:
        op_margin = current.operating_income / current.revenue

    net_margin: Optional[float] = None
    if current.revenue is None or current.revenue <= 0:
        missing.append("net_profit_margin (missing or non-positive revenue)")
    elif current.net_income is None:
        missing.append("net_profit_margin (missing net_income)")
    else:
        net_margin = current.net_income / current.revenue

    # 3. Return on Equity (ROE) & Return on Assets (ROA)
    roe: Optional[float] = None
    if current.net_income is None:
        missing.append("return_on_equity (missing net_income)")
    elif current.total_equity is None or current.total_equity <= 0:
        missing.append("return_on_equity (missing or non-positive total_equity)")
    else:
        roe = current.net_income / current.total_equity

    roa: Optional[float] = None
    if current.net_income is None:
        missing.append("return_on_assets (missing net_income)")
    elif current.total_assets is None or current.total_assets <= 0:
        missing.append("return_on_assets (missing or non-positive total_assets)")
    else:
        roa = current.net_income / current.total_assets

    # 4. Free Cash Flow & FCF Margin
    fcf: Optional[float] = None
    if current.operating_cash_flow is None:
        missing.append("free_cash_flow (missing operating_cash_flow)")
    elif current.capital_expenditures is None:
        missing.append("free_cash_flow (missing capital_expenditures)")
    else:
        fcf = current.operating_cash_flow - abs(current.capital_expenditures)

    fcf_margin: Optional[float] = None
    if fcf is None:
        missing.append("fcf_margin (free_cash_flow uncomputable)")
    elif current.revenue is None or current.revenue <= 0:
        missing.append("fcf_margin (missing or non-positive revenue)")
    else:
        fcf_margin = fcf / current.revenue

    # 5. Leverage & Liquidity: Debt-to-Equity, Net Debt, Current Ratio
    dte: Optional[float] = None
    if current.total_debt is None:
        missing.append("debt_to_equity (missing total_debt)")
    elif current.total_equity is None or current.total_equity <= 0:
        missing.append("debt_to_equity (missing or non-positive total_equity)")
    else:
        dte = current.total_debt / current.total_equity

    net_debt: Optional[float] = None
    if current.total_debt is None or current.cash_and_equivalents is None:
        missing.append("net_debt (missing total_debt or cash_and_equivalents)")
    else:
        net_debt = current.total_debt - current.cash_and_equivalents

    curr_ratio: Optional[float] = None
    if current.current_assets is None or current.current_liabilities is None:
        missing.append("current_ratio (missing current_assets or current_liabilities)")
    elif current.current_liabilities <= 0:
        missing.append("current_ratio (non-positive current_liabilities)")
    else:
        curr_ratio = current.current_assets / current.current_liabilities

    return VerifiedFinancialMetrics(
        symbol=symbol.strip().upper(),
        currency=current.currency,
        current_fiscal_period=current.fiscal_period,
        previous_fiscal_period=previous.fiscal_period if previous else None,
        source_references=sources,
        reported_revenue=current.revenue,
        reported_operating_income=current.operating_income,
        reported_net_income=current.net_income,
        reported_operating_cash_flow=current.operating_cash_flow,
        reported_capital_expenditures=current.capital_expenditures,
        reported_total_debt=current.total_debt,
        reported_total_equity=current.total_equity,
        reported_cash_and_equivalents=current.cash_and_equivalents,
        revenue_growth_rate=rev_growth,
        operating_margin=op_margin,
        net_profit_margin=net_margin,
        return_on_equity=roe,
        return_on_assets=roa,
        free_cash_flow=fcf,
        fcf_margin=fcf_margin,
        debt_to_equity=dte,
        net_debt=net_debt,
        current_ratio=curr_ratio,
        missing_or_uncomputable_metrics=missing,
    )
