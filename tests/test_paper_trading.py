"""Unit tests for Step 10: Paper Trading Engine."""

from datetime import datetime, timezone
import numpy as np

from finagent.portfolio.engine import PaperTradingEngine


def test_paper_trading_engine_orders_slippage_costs_and_pnl() -> None:
    """Verify BUY/SELL order accounting, slippage, transaction costs, and P&L."""
    engine = PaperTradingEngine(
        initial_capital=1_000_000.0,
        transaction_cost_bps=10.0,  # 0.10%
        slippage_bps=10.0,  # 0.10%
    )

    t1 = datetime(2025, 2, 10, tzinfo=timezone.utc)
    orders_1, snap_1 = engine.rebalance_to_weights(
        target_weights={"SYNTH_A": 0.20},
        prices={"SYNTH_A": 100.0},
        timestamp=t1,
        decision_id="dec-001",
    )

    assert len(orders_1) == 1
    buy_order = orders_1[0]
    assert buy_order.side == "BUY"
    assert np.isclose(buy_order.quantity, 2_000.0)
    assert np.isclose(buy_order.execution_price, 100.10)  # 100 * (1 + 0.001)
    assert np.isclose(buy_order.gross_notional, 200_200.0)
    assert np.isclose(buy_order.transaction_cost, 200.20)
    assert np.isclose(snap_1.cash, 1_000_000.0 - 200_200.0 - 200.20)

    # Price rises to 110.0 -> mark to market and close position (target weight = 0.0)
    t2 = datetime(2025, 2, 15, tzinfo=timezone.utc)
    orders_2, snap_2 = engine.rebalance_to_weights(
        target_weights={"SYNTH_A": 0.0},
        prices={"SYNTH_A": 110.0},
        timestamp=t2,
        decision_id="dec-002",
    )

    assert len(orders_2) == 1
    sell_order = orders_2[0]
    assert sell_order.side == "SELL"
    assert "SYNTH_A" not in snap_2.positions
    assert snap_2.total_equity > 1_000_000.0
    assert snap_2.realized_pnl > 19_000.0
    assert np.isclose(snap_2.total_equity, 1_000_000.0 + snap_2.realized_pnl, rtol=1e-9)
