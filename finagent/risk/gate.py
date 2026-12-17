"""Deterministic Risk Manager Gate and VaR, CVaR, and Drawdown calculations (Step 8).

An LLM must never perform or override these calculations. The Risk Manager acts
as an independent deterministic gate returning `APPROVE` or `REVISE`.
"""

from datetime import datetime
from typing import Literal, Optional

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from finagent.agents.portfolio_manager import PortfolioAllocationProposal


class RiskLimits(BaseModel):
    """Hard deterministic risk limits enforced by the Risk Manager gate."""

    var_confidence_level: float = Field(default=0.95, gt=0.50, lt=1.0)
    max_position_weight: float = Field(default=0.20, gt=0.0, le=1.0)
    min_cash_weight: float = Field(default=0.05, ge=0.0, lt=1.0)
    max_sector_weight: float = Field(default=0.50, gt=0.0, le=1.0)
    max_daily_var: float = Field(
        default=0.03, gt=0.0, le=1.0, description="Max 1-day VaR loss fraction (e.g. 3%)"
    )
    max_daily_cvar: float = Field(
        default=0.045, gt=0.0, le=1.0, description="Max 1-day CVaR loss fraction (e.g. 4.5%)"
    )
    max_drawdown_limit: float = Field(
        default=0.15, gt=0.0, le=1.0, description="Max peak-to-trough drawdown fraction (e.g. 15%)"
    )


class PortfolioRiskMetrics(BaseModel):
    """Deterministically computed portfolio risk statistics."""

    confidence_level: float
    daily_var: float = Field(..., ge=0.0, description="1-day Value at Risk (positive loss fraction)")
    daily_cvar: float = Field(
        ..., ge=0.0, description="1-day Conditional Value at Risk (positive loss fraction)"
    )
    max_drawdown: float = Field(
        ..., ge=0.0, le=1.0, description="Peak-to-trough maximum drawdown (positive fraction)"
    )
    annualized_volatility: float = Field(..., ge=0.0)
    hhi_concentration: float = Field(
        ..., ge=0.0, le=1.0, description="Sum of squared asset weights sum(w_i^2)"
    )
    max_single_position_weight: float = Field(..., ge=0.0, le=1.0)
    cash_weight: float = Field(..., ge=0.0, le=1.0)


class RiskGateDecision(BaseModel):
    """Output of the independent Risk Manager gate."""

    agent_name: str = "risk_manager"
    as_of_timestamp: datetime
    decision: Literal["APPROVE", "REVISE"]
    metrics: PortfolioRiskMetrics
    limits_used: RiskLimits
    violations: list[str] = Field(default_factory=list)
    recommended_revision_factor: float = Field(
        default=1.0,
        gt=0.0,
        le=1.0,
        description="Multiplier <= 1.0 to scale down risk when decision == 'REVISE'",
    )


def calculate_portfolio_return_series(
    asset_returns_df: pd.DataFrame,
    target_weights: dict[str, float],
) -> pd.Series:
    """Compute historical daily portfolio returns R_{p,t} = sum_i w_i * r_{i,t}."""
    if asset_returns_df is None or asset_returns_df.empty:
        return pd.Series(dtype=np.float64)

    clean_df = asset_returns_df.dropna(how="all").fillna(0.0)
    if clean_df.empty:
        return pd.Series(dtype=np.float64)

    port_ret = pd.Series(0.0, index=clean_df.index, dtype=np.float64)
    for sym, weight in target_weights.items():
        if sym in clean_df.columns and weight != 0.0:
            port_ret = port_ret + (clean_df[sym].astype(np.float64) * float(weight))

    return port_ret


def calculate_historical_var(
    returns: pd.Series | np.ndarray,
    confidence_level: float = 0.95,
) -> float:
    """Calculate historical Value at Risk (VaR) as a positive loss fraction.

    At `confidence_level=0.95`, VaR is the 5th percentile loss:
        VaR = max(0.0, -percentile(returns, 5.0))
    """
    if not (0.50 < confidence_level < 1.0):
        raise ValueError("confidence_level must be in (0.50, 1.0).")

    arr = np.asarray(returns, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return 0.0

    alpha_pct = (1.0 - confidence_level) * 100.0
    quantile = float(np.percentile(arr, alpha_pct))
    return float(max(0.0, -quantile))


def calculate_historical_cvar(
    returns: pd.Series | np.ndarray,
    confidence_level: float = 0.95,
) -> float:
    """Calculate historical Conditional Value at Risk (CVaR / Expected Shortfall).

    CVaR is the expected loss conditional on the return being at or below the
    VaR threshold (always >= VaR).
    """
    if not (0.50 < confidence_level < 1.0):
        raise ValueError("confidence_level must be in (0.50, 1.0).")

    arr = np.asarray(returns, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return 0.0

    alpha_pct = (1.0 - confidence_level) * 100.0
    threshold = float(np.percentile(arr, alpha_pct))
    tail_losses = arr[arr <= threshold]
    if tail_losses.size == 0:
        return float(max(0.0, -threshold))
    return float(max(0.0, -np.mean(tail_losses)))


def calculate_max_drawdown(
    returns: pd.Series | np.ndarray,
) -> float:
    """Calculate maximum peak-to-trough drawdown from a periodic return series.

    Returns a non-negative fraction in [0.0, 1.0] (e.g., 0.12 for a -12% drawdown).
    """
    arr = np.asarray(returns, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return 0.0

    # Prepend 1.0 as initial wealth index before the first return
    wealth = np.concatenate(([1.0], np.cumprod(1.0 + arr)))
    running_peak = np.maximum.accumulate(wealth)
    drawdowns = (running_peak - wealth) / np.where(running_peak > 0, running_peak, 1.0)
    return float(np.clip(np.max(drawdowns), 0.0, 1.0))


def calculate_hhi_concentration(target_weights: dict[str, float]) -> float:
    """Calculate Herfindahl-Hirschman Index sum(w_i^2) across asset weights."""
    return float(sum(float(w) ** 2 for w in target_weights.values() if w > 0))


class RiskManagerGate:
    """Independent deterministic gate evaluating portfolio allocation proposals."""

    def __init__(self, limits: Optional[RiskLimits] = None) -> None:
        self.limits = limits or RiskLimits()

    def evaluate(
        self,
        proposal: PortfolioAllocationProposal,
        asset_returns_df: Optional[pd.DataFrame] = None,
        current_portfolio_drawdown: float = 0.0,
    ) -> RiskGateDecision:
        """Evaluate `proposal` against position, sector, cash, VaR, CVaR, and drawdown limits."""
        violations: list[str] = []
        weights = proposal.target_weights

        # 1. Single-position limit check
        max_pos = max(weights.values(), default=0.0)
        for sym, w in weights.items():
            if w < -1e-6:
                violations.append(f"Negative weight not permitted for {sym} ({w:.4f}).")
            if w > self.limits.max_position_weight + 1e-6:
                violations.append(
                    f"Position weight for {sym} ({w:.2%}) exceeds max_position_weight "
                    f"({self.limits.max_position_weight:.2%})."
                )

        # 2. Cash reserve limit check
        if proposal.cash_weight < self.limits.min_cash_weight - 1e-6:
            violations.append(
                f"Cash weight ({proposal.cash_weight:.2%}) is below min_cash_weight "
                f"({self.limits.min_cash_weight:.2%})."
            )

        # 3. Sector concentration check
        sector_totals: dict[str, float] = {}
        for sym, w in weights.items():
            sec = (
                proposal.asset_syntheses[sym].sector
                if sym in proposal.asset_syntheses
                else "UNCLASSIFIED"
            )
            sector_totals[sec] = sector_totals.get(sec, 0.0) + w

        for sec, sec_w in sector_totals.items():
            if sec_w > self.limits.max_sector_weight + 1e-6:
                violations.append(
                    f"Sector '{sec}' weight ({sec_w:.2%}) exceeds max_sector_weight "
                    f"({self.limits.max_sector_weight:.2%})."
                )

        # 4. Quantitative VaR, CVaR, volatility, and drawdown checks
        port_returns = (
            calculate_portfolio_return_series(asset_returns_df, weights)
            if asset_returns_df is not None
            else pd.Series(dtype=np.float64)
        )

        var_val = calculate_historical_var(
            port_returns, confidence_level=self.limits.var_confidence_level
        )
        cvar_val = calculate_historical_cvar(
            port_returns, confidence_level=self.limits.var_confidence_level
        )
        sim_dd = calculate_max_drawdown(port_returns)
        effective_dd = max(float(current_portfolio_drawdown), sim_dd)

        clean_ret = port_returns.dropna()
        ann_vol = (
            float(np.std(clean_ret.to_numpy(), ddof=1) * np.sqrt(252))
            if len(clean_ret) >= 2
            else 0.0
        )
        hhi = calculate_hhi_concentration(weights)

        if var_val > self.limits.max_daily_var + 1e-6:
            violations.append(
                f"1-day VaR ({var_val:.2%}) exceeds max_daily_var ({self.limits.max_daily_var:.2%})."
            )
        if cvar_val > self.limits.max_daily_cvar + 1e-6:
            violations.append(
                f"1-day CVaR ({cvar_val:.2%}) exceeds max_daily_cvar ({self.limits.max_daily_cvar:.2%})."
            )
        if effective_dd > self.limits.max_drawdown_limit + 1e-6:
            violations.append(
                f"Maximum drawdown ({effective_dd:.2%}) exceeds max_drawdown_limit "
                f"({self.limits.max_drawdown_limit:.2%})."
            )

        decision: Literal["APPROVE", "REVISE"] = "REVISE" if violations else "APPROVE"

        # Compute deterministic exposure reduction factor if revision is required
        rev_factor = 1.0
        if decision == "REVISE":
            ratios = [0.70]
            if var_val > self.limits.max_daily_var and var_val > 0:
                ratios.append((self.limits.max_daily_var / var_val) * 0.90)
            if cvar_val > self.limits.max_daily_cvar and cvar_val > 0:
                ratios.append((self.limits.max_daily_cvar / cvar_val) * 0.90)
            if effective_dd > self.limits.max_drawdown_limit and effective_dd > 0:
                ratios.append((self.limits.max_drawdown_limit / effective_dd) * 0.85)
            rev_factor = round(float(np.clip(min(ratios), 0.10, 0.85)), 4)

        metrics = PortfolioRiskMetrics(
            confidence_level=self.limits.var_confidence_level,
            daily_var=var_val,
            daily_cvar=cvar_val,
            max_drawdown=effective_dd,
            annualized_volatility=ann_vol,
            hhi_concentration=hhi,
            max_single_position_weight=max_pos,
            cash_weight=proposal.cash_weight,
        )

        return RiskGateDecision(
            as_of_timestamp=proposal.as_of_timestamp,
            decision=decision,
            metrics=metrics,
            limits_used=self.limits,
            violations=violations,
            recommended_revision_factor=rev_factor,
        )
