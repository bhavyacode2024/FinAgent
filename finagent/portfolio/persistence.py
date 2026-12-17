"""MongoDB and In-Memory Persistence for Decisions, Orders, and Portfolio State (Step 11)."""

from abc import ABC, abstractmethod
from typing import Any, Optional

from finagent.agents.orchestrator import OrchestrationResult
from finagent.core.config import Settings, get_settings
from finagent.portfolio.engine import PortfolioSnapshot, SimulatedOrder


class PersistenceError(Exception):
    """Base exception for persistence layer errors."""


class PersistenceUnavailableError(PersistenceError):
    """Raised when MongoDB client or server is unreachable."""


class PortfolioStateStore(ABC):
    """Abstract repository interface for storing decisions, orders, and snapshots."""

    @abstractmethod
    def save_decision(self, result: OrchestrationResult) -> str:
        """Persist a full multi-agent orchestration decision cycle."""

    @abstractmethod
    def get_decision(self, decision_id: str) -> Optional[dict[str, Any]]:
        """Retrieve a stored decision cycle by `decision_id`."""

    @abstractmethod
    def list_decisions(self, limit: int = 50) -> list[dict[str, Any]]:
        """List stored decisions in reverse chronological order."""

    @abstractmethod
    def save_orders(self, orders: list[SimulatedOrder]) -> int:
        """Persist simulated paper-trading orders."""

    @abstractmethod
    def list_orders(
        self, symbol: Optional[str] = None, limit: int = 100
    ) -> list[SimulatedOrder]:
        """List stored orders, optionally filtered by symbol."""

    @abstractmethod
    def save_snapshot(self, snapshot: PortfolioSnapshot) -> None:
        """Persist a portfolio valuation snapshot."""

    @abstractmethod
    def get_latest_snapshot(self) -> Optional[PortfolioSnapshot]:
        """Return the most recent portfolio valuation snapshot."""

    @abstractmethod
    def list_snapshots(self, limit: int = 100) -> list[PortfolioSnapshot]:
        """List stored portfolio snapshots in chronological order."""


class InMemoryPortfolioStore(PortfolioStateStore):
    """In-memory repository implementation for offline execution and unit testing."""

    def __init__(self) -> None:
        self._decisions: dict[str, dict[str, Any]] = {}
        self._orders: list[SimulatedOrder] = []
        self._snapshots: list[PortfolioSnapshot] = []

    def save_decision(self, result: OrchestrationResult) -> str:
        doc = result.model_dump(mode="json")
        self._decisions[result.decision_id] = doc
        return result.decision_id

    def get_decision(self, decision_id: str) -> Optional[dict[str, Any]]:
        return self._decisions.get(decision_id)

    def list_decisions(self, limit: int = 50) -> list[dict[str, Any]]:
        items = list(self._decisions.values())
        items.sort(key=lambda d: d.get("as_of_timestamp", ""), reverse=True)
        return items[:limit]

    def save_orders(self, orders: list[SimulatedOrder]) -> int:
        self._orders.extend(orders)
        return len(orders)

    def list_orders(
        self, symbol: Optional[str] = None, limit: int = 100
    ) -> list[SimulatedOrder]:
        items = self._orders
        if symbol:
            target = symbol.strip().upper()
            items = [o for o in items if o.symbol == target]
        return items[-limit:]

    def save_snapshot(self, snapshot: PortfolioSnapshot) -> None:
        self._snapshots.append(snapshot)

    def get_latest_snapshot(self) -> Optional[PortfolioSnapshot]:
        if not self._snapshots:
            return None
        return self._snapshots[-1]

    def list_snapshots(self, limit: int = 100) -> list[PortfolioSnapshot]:
        return self._snapshots[-limit:]


class MongoPortfolioStore(PortfolioStateStore):
    """MongoDB-backed persistence for FinAgent decisions, orders, and portfolio state."""

    def __init__(
        self,
        uri: Optional[str] = None,
        database_name: Optional[str] = None,
        mongo_db: Optional[Any] = None,
        settings: Optional[Settings] = None,
    ) -> None:
        cfg = settings or get_settings()
        self.uri = uri or cfg.MONGODB_URI
        self.database_name = database_name or cfg.MONGODB_DATABASE
        self._db = mongo_db

    def _get_db(self) -> Any:
        if self._db is not None:
            return self._db
        try:
            import pymongo

            client = pymongo.MongoClient(self.uri, serverSelectionTimeoutMS=3000)
            self._db = client[self.database_name]
            return self._db
        except Exception as exc:
            raise PersistenceUnavailableError(
                f"MongoDB connection unavailable ({self.uri} / {self.database_name}): {exc}"
            ) from exc

    def save_decision(self, result: OrchestrationResult) -> str:
        db = self._get_db()
        doc = result.model_dump(mode="json")
        doc["_id"] = result.decision_id
        db["decisions"].replace_one({"_id": result.decision_id}, doc, upsert=True)
        return result.decision_id

    def get_decision(self, decision_id: str) -> Optional[dict[str, Any]]:
        db = self._get_db()
        doc = db["decisions"].find_one({"_id": decision_id})
        if doc is not None:
            doc = dict(doc)
            doc.pop("_id", None)
        return doc

    def list_decisions(self, limit: int = 50) -> list[dict[str, Any]]:
        db = self._get_db()
        cursor = db["decisions"].find().sort("as_of_timestamp", -1).limit(limit)
        results: list[dict[str, Any]] = []
        for doc in cursor:
            clean = dict(doc)
            clean.pop("_id", None)
            results.append(clean)
        return results

    def save_orders(self, orders: list[SimulatedOrder]) -> int:
        if not orders:
            return 0
        db = self._get_db()
        docs = []
        for o in orders:
            d = o.model_dump(mode="json")
            d["_id"] = o.order_id
            docs.append(d)
        db["orders"].insert_many(docs)
        return len(docs)

    def list_orders(
        self, symbol: Optional[str] = None, limit: int = 100
    ) -> list[SimulatedOrder]:
        db = self._get_db()
        query = {"symbol": symbol.strip().upper()} if symbol else {}
        cursor = db["orders"].find(query).sort("timestamp", 1).limit(limit)
        orders: list[SimulatedOrder] = []
        for doc in cursor:
            clean = dict(doc)
            clean.pop("_id", None)
            orders.append(SimulatedOrder.model_validate(clean))
        return orders

    def save_snapshot(self, snapshot: PortfolioSnapshot) -> None:
        db = self._get_db()
        doc = snapshot.model_dump(mode="json")
        db["portfolio_snapshots"].insert_one(doc)

    def get_latest_snapshot(self) -> Optional[PortfolioSnapshot]:
        db = self._get_db()
        doc = db["portfolio_snapshots"].find_one(sort=[("timestamp", -1)])
        if doc is None:
            return None
        clean = dict(doc)
        clean.pop("_id", None)
        return PortfolioSnapshot.model_validate(clean)

    def list_snapshots(self, limit: int = 100) -> list[PortfolioSnapshot]:
        db = self._get_db()
        cursor = db["portfolio_snapshots"].find().sort("timestamp", 1).limit(limit)
        snapshots: list[PortfolioSnapshot] = []
        for doc in cursor:
            clean = dict(doc)
            clean.pop("_id", None)
            snapshots.append(PortfolioSnapshot.model_validate(clean))
        return snapshots


def create_portfolio_store(
    settings: Optional[Settings] = None,
    ping_timeout_ms: int = 1000,
) -> PortfolioStateStore:
    """Instantiate the configured `PortfolioStateStore` (`memory`, `mongodb`, or `auto`).

    In `'auto'` mode, probes MongoDB if `pymongo` is installed; falls back cleanly
    to `InMemoryPortfolioStore` when MongoDB is unavailable or unconfigured.
    """
    cfg = settings or get_settings()
    backend = getattr(cfg, "PORTFOLIO_STORE_BACKEND", "auto").strip().lower()

    if backend == "memory":
        return InMemoryPortfolioStore()

    if backend == "mongodb":
        store = MongoPortfolioStore(settings=cfg)
        db = store._get_db()
        db.client.admin.command("ping")
        return store

    # 'auto' mode: try MongoDB with a short server selection timeout, else memory
    try:
        import pymongo

        client = pymongo.MongoClient(
            cfg.MONGODB_URI, serverSelectionTimeoutMS=ping_timeout_ms
        )
        client.admin.command("ping")
        return MongoPortfolioStore(
            uri=cfg.MONGODB_URI,
            database_name=cfg.MONGODB_DATABASE,
            mongo_db=client[cfg.MONGODB_DATABASE],
            settings=cfg,
        )
    except Exception:
        return InMemoryPortfolioStore()
