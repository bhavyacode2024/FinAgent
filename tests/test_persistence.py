"""Unit tests for Step 11: Persistence (InMemoryPortfolioStore and MongoPortfolioStore)."""

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock
import pandas as pd

from finagent.agents.orchestrator import FinAgentOrchestrator, OrchestrationInput
from finagent.agents.technical import TechnicalAnalysisInput
from finagent.portfolio.engine import PaperTradingEngine
from finagent.portfolio.persistence import (
    InMemoryPortfolioStore,
    MongoPortfolioStore,
)


def _create_sample_cycle_and_orders():
    as_of = datetime(2025, 2, 15, tzinfo=timezone.utc)
    base = datetime(2025, 1, 1, tzinfo=timezone.utc)
    df = pd.DataFrame(
        [
            {
                "timestamp": (base + timedelta(days=i)).isoformat(),
                "open": 100.0 + i,
                "high": 101.0 + i,
                "low": 99.0 + i,
                "close": 100.5 + i,
                "volume": 50_000,
            }
            for i in range(35)
        ]
    )
    orch = FinAgentOrchestrator()
    res = orch.run_cycle(
        OrchestrationInput(
            as_of=as_of,
            symbols=["SYNTH_A"],
            technical_inputs={
                "SYNTH_A": TechnicalAnalysisInput(
                    symbol="SYNTH_A", as_of=as_of, ohlcv_dataframe=df
                )
            },
        )
    )
    engine = PaperTradingEngine()
    orders, snap = engine.rebalance_to_weights(
        target_weights=res.final_proposal.target_weights,
        prices={"SYNTH_A": 134.5},
        timestamp=as_of,
        decision_id=res.decision_id,
    )
    return res, orders, snap


def test_in_memory_portfolio_store_roundtrip() -> None:
    """Verify InMemoryPortfolioStore saves and retrieves decisions, orders, and snapshots."""
    res, orders, snap = _create_sample_cycle_and_orders()
    store = InMemoryPortfolioStore()

    saved_id = store.save_decision(res)
    assert saved_id == res.decision_id
    loaded_dec = store.get_decision(saved_id)
    assert loaded_dec is not None
    assert loaded_dec["decision_id"] == res.decision_id

    count = store.save_orders(orders)
    assert count == len(orders)
    assert len(store.list_orders(symbol="SYNTH_A")) == len(orders)

    store.save_snapshot(snap)
    latest = store.get_latest_snapshot()
    assert latest is not None
    assert latest.total_equity == snap.total_equity


def test_mongo_portfolio_store_with_mock_database() -> None:
    """Verify MongoPortfolioStore maps documents to decisions, orders, and portfolio_snapshots."""
    res, orders, snap = _create_sample_cycle_and_orders()

    storage: dict[str, list[dict[str, Any]]] = {
        "decisions": [],
        "orders": [],
        "portfolio_snapshots": [],
    }

    mock_db = MagicMock()
    mock_db.__getitem__.side_effect = lambda name: _make_fake_collection(storage[name])

    mongo_store = MongoPortfolioStore(mongo_db=mock_db)
    mongo_store.save_decision(res)
    assert mongo_store.get_decision(res.decision_id) is not None

    mongo_store.save_orders(orders)
    assert len(mongo_store.list_orders("SYNTH_A")) == 1

    mongo_store.save_snapshot(snap)
    loaded_snap = mongo_store.get_latest_snapshot()
    assert loaded_snap is not None
    assert loaded_snap.total_equity == snap.total_equity


def _make_fake_collection(bucket: list[dict[str, Any]]) -> MagicMock:
    col = MagicMock()

    def _replace_one(flt: dict[str, Any], doc: dict[str, Any], upsert: bool = False) -> None:
        bucket[:] = [d for d in bucket if d.get("_id") != flt.get("_id")]
        bucket.append(dict(doc))

    def _find_one(flt: Any = None, sort: Any = None) -> Any:
        if isinstance(flt, dict) and "_id" in flt:
            for d in bucket:
                if d.get("_id") == flt["_id"]:
                    return dict(d)
            return None
        return dict(bucket[-1]) if bucket else None

    def _insert_many(docs: list[dict[str, Any]]) -> None:
        for d in docs:
            bucket.append(dict(d))

    def _insert_one(doc: dict[str, Any]) -> None:
        bucket.append(dict(doc))

    def _find(flt: Any = None) -> MagicMock:
        items = list(bucket)
        if isinstance(flt, dict) and "symbol" in flt:
            items = [d for d in items if d.get("symbol") == flt["symbol"]]
        cursor = MagicMock()
        cursor.sort.return_value.limit.return_value = items
        return cursor

    col.replace_one.side_effect = _replace_one
    col.find_one.side_effect = _find_one
    col.insert_many.side_effect = _insert_many
    col.insert_one.side_effect = _insert_one
    col.find.side_effect = _find
    return col
