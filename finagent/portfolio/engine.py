"""Simulated Paper-Trading Engine (Step 10).

Tracks virtual capital (default $1,000,000), holdings, cash, realized/unrealized
P&L, slippage, and transaction costs when executing target weight allocations.
"""

from datetime import datetime, timezone
from typing import Literal, Optional
import uuid

from pydantic import BaseModel, Field


class Position(BaseModel):
    """Single asset holding in the simulated paper portfolio."""

    symbol: str
    quantity: float = Field(..., ge=0.0)
    average_cost: float = Field(..., ge=0.0)
    market_price: float = Field(..., gt=0.0)
    market_value: float = Field(..., ge=0.0)
    unrealized_pnl: float


class SimulatedOrder(BaseModel):
    """Audit record of a simulated paper-trading order."""

    order_id: str
    decision_id: str
    timestamp: datetime
    symbol: str
    side: Literal["BUY", "SELL"]
    quantity: float = Field(..., gt=0.0)
    reference_price: float = Field(..., gt=0.0)
    execution_price: float = Field(..., gt=0.0)
    gross_notional: float = Field(..., gt=0.0)
    transaction_cost: float = Field(..., ge=0.0)
    slippage_cost: float = Field(..., ge=0.0)
    realized_pnl: float
    resulting_cash: float = Field(..., ge=0.0)


class PortfolioSnapshot(BaseModel):
    """Point-in-time valuation snapshot of the virtual paper fund."""

    timestamp: datetime
    initial_capital: float
    cash: float = Field(..., ge=0.0)
    positions: dict[str, Position]
    total_market_value: float = Field(..., ge=0.0)
    total_equity: float = Field(..., gt=0.0)
    realized_pnl: float
    unrealized_pnl: float
    total_pnl: float
    cumulative_return: float
    total_transaction_costs: float = Field(..., ge=0.0)
    weights: dict[str, float]


class PaperTradingEngine:
    """Deterministic paper-trading ledger and order simulator."""

    def __init__(
        self,
        initial_capital: float = 1_000_000.0,
        transaction_cost_bps: float = 10.0,
        slippage_bps: float = 5.0,
    ) -> None:
        if initial_capital <= 0:
            raise ValueError("initial_capital must be strictly positive (> 0).")
        if transaction_cost_bps < 0 or slippage_bps < 0:
            raise ValueError("Transaction cost and slippage bps must be >= 0.")

        self.initial_capital = float(initial_capital)
        self.cash = float(initial_capital)
        self.transaction_cost_rate = float(transaction_cost_bps) / 10_000.0
        self.slippage_rate = float(slippage_bps) / 10_000.0

        self.positions: dict[str, Position] = {}
        self.realized_pnl: float = 0.0
        self.total_transaction_costs: float = 0.0
        self.order_history: list[SimulatedOrder] = []
        self.snapshot_history: list[PortfolioSnapshot] = []

    def mark_to_market(
        self,
        prices: dict[str, float],
        timestamp: Optional[datetime] = None,
    ) -> PortfolioSnapshot:
        """Update all held positions with latest market prices and record a snapshot."""
        ts = timestamp or datetime.now(timezone.utc)
        for sym, pos in list(self.positions.items()):
            if sym in prices:
                px = float(prices[sym])
                if px <= 0:
                    raise ValueError(f"Market price for {sym} must be > 0 (got {px}).")
                mv = pos.quantity * px
                upnl = (px - pos.average_cost) * pos.quantity
                self.positions[sym] = Position(
                    symbol=sym,
                    quantity=pos.quantity,
                    average_cost=pos.average_cost,
                    market_price=px,
                    market_value=mv,
                    unrealized_pnl=upnl,
                )

        total_mv = sum(p.market_value for p in self.positions.values())
        total_eq = self.cash + total_mv
        unrealized = sum(p.unrealized_pnl for p in self.positions.values())
        total_pnl = self.realized_pnl + unrealized
        cum_ret = (total_eq / self.initial_capital) - 1.0
        weights = {
            sym: round(pos.market_value / total_eq, 6) if total_eq > 0 else 0.0
            for sym, pos in self.positions.items()
        }

        snapshot = PortfolioSnapshot(
            timestamp=ts,
            initial_capital=self.initial_capital,
            cash=round(self.cash, 6),
            positions={k: v.model_copy() for k, v in self.positions.items()},
            total_market_value=round(total_mv, 6),
            total_equity=round(total_eq, 6),
            realized_pnl=round(self.realized_pnl, 6),
            unrealized_pnl=round(unrealized, 6),
            total_pnl=round(total_pnl, 6),
            cumulative_return=round(cum_ret, 8),
            total_transaction_costs=round(self.total_transaction_costs, 6),
            weights=weights,
        )
        self.snapshot_history.append(snapshot)
        return snapshot

    def rebalance_to_weights(
        self,
        target_weights: dict[str, float],
        prices: dict[str, float],
        timestamp: datetime,
        decision_id: str = "manual",
    ) -> tuple[list[SimulatedOrder], PortfolioSnapshot]:
        """Execute simulated SELL and BUY orders to align portfolio with `target_weights`."""
        # 1. Mark current holdings to market at `prices`
        pre_snapshot = self.mark_to_market(prices=prices, timestamp=timestamp)
        # Remove the intermediate pre-trade snapshot so snapshot_history stores post-trade state
        self.snapshot_history.pop()

        total_equity = pre_snapshot.total_equity
        all_symbols = sorted(set(self.positions.keys()) | set(target_weights.keys()))

        deltas: dict[str, float] = {}
        for sym in all_symbols:
            w = float(target_weights.get(sym, 0.0))
            if w < 0:
                raise ValueError(f"Short weights not supported in paper engine ({sym}={w}).")
            if sym not in prices and (w > 0 or sym in self.positions):
                raise ValueError(f"Missing execution price for symbol '{sym}'.")
            target_val = total_equity * w
            current_val = self.positions[sym].market_value if sym in self.positions else 0.0
            deltas[sym] = target_val - current_val

        executed_orders: list[SimulatedOrder] = []

        # 2. Execute SELL orders first to free up cash
        for sym in all_symbols:
            delta_val = deltas[sym]
            if delta_val >= -1e-2 or sym not in self.positions:
                continue

            pos = self.positions[sym]
            ref_px = float(prices[sym])
            exec_px = ref_px * (1.0 - self.slippage_rate)
            sell_qty = min(pos.quantity, abs(delta_val) / ref_px)
            if sell_qty <= 1e-8:
                continue

            gross = sell_qty * exec_px
            slip_cost = sell_qty * (ref_px - exec_px)
            tx_cost = gross * self.transaction_cost_rate
            net_proceeds = gross - tx_cost
            realized = (exec_px - pos.average_cost) * sell_qty - tx_cost

            self.cash += net_proceeds
            self.realized_pnl += realized
            self.total_transaction_costs += tx_cost

            rem_qty = pos.quantity - sell_qty
            if rem_qty <= 1e-8:
                del self.positions[sym]
            else:
                self.positions[sym] = Position(
                    symbol=sym,
                    quantity=rem_qty,
                    average_cost=pos.average_cost,
                    market_price=ref_px,
                    market_value=rem_qty * ref_px,
                    unrealized_pnl=(ref_px - pos.average_cost) * rem_qty,
                )

            order = SimulatedOrder(
                order_id=f"ord-{uuid.uuid4().hex[:10]}",
                decision_id=decision_id,
                timestamp=timestamp,
                symbol=sym,
                side="SELL",
                quantity=sell_qty,
                reference_price=ref_px,
                execution_price=exec_px,
                gross_notional=gross,
                transaction_cost=tx_cost,
                slippage_cost=slip_cost,
                realized_pnl=realized,
                resulting_cash=self.cash,
            )
            self.order_history.append(order)
            executed_orders.append(order)

        # 3. Execute BUY orders second, bounded by available cash
        for sym in all_symbols:
            delta_val = deltas[sym]
            if delta_val <= 1e-2:
                continue

            ref_px = float(prices[sym])
            exec_px = ref_px * (1.0 + self.slippage_rate)
            # Total cash needed per share = exec_px * (1 + transaction_cost_rate)
            all_in_px = exec_px * (1.0 + self.transaction_cost_rate)
            max_affordable_qty = max(0.0, self.cash / all_in_px)
            desired_qty = delta_val / ref_px
            buy_qty = min(desired_qty, max_affordable_qty)
            if buy_qty <= 1e-8:
                continue

            gross = buy_qty * exec_px
            slip_cost = buy_qty * (exec_px - ref_px)
            tx_cost = gross * self.transaction_cost_rate
            total_outlay = gross + tx_cost

            self.cash = max(0.0, self.cash - total_outlay)
            self.realized_pnl -= tx_cost
            self.total_transaction_costs += tx_cost

            if sym in self.positions:
                old = self.positions[sym]
                new_qty = old.quantity + buy_qty
                new_avg = ((old.quantity * old.average_cost) + gross) / new_qty
            else:
                new_qty = buy_qty
                new_avg = exec_px

            self.positions[sym] = Position(
                symbol=sym,
                quantity=new_qty,
                average_cost=new_avg,
                market_price=ref_px,
                market_value=new_qty * ref_px,
                unrealized_pnl=(ref_px - new_avg) * new_qty,
            )

            order = SimulatedOrder(
                order_id=f"ord-{uuid.uuid4().hex[:10]}",
                decision_id=decision_id,
                timestamp=timestamp,
                symbol=sym,
                side="BUY",
                quantity=buy_qty,
                reference_price=ref_px,
                execution_price=exec_px,
                gross_notional=gross,
                transaction_cost=tx_cost,
                slippage_cost=slip_cost,
                realized_pnl=-tx_cost,
                resulting_cash=self.cash,
            )
            self.order_history.append(order)
            executed_orders.append(order)

        post_snapshot = self.mark_to_market(prices=prices, timestamp=timestamp)
        return executed_orders, post_snapshot
