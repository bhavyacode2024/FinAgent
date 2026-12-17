"""Run the deterministic OFFLINE synthetic-data simulation and dump results for the report.

All numbers produced here come from synthetic fixtures (TECH_ALPHA / FIN_BETA /
HEALTH_GAMMA) and the unconfigured (deterministic fallback) LLM provider. They are
NOT real market results and must be labelled as such in the report.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from finagent.dashboard.app import execute_dashboard_simulation  # noqa: E402

OUT = ROOT / "report" / "data"
OUT.mkdir(parents=True, exist_ok=True)


def dump(obj, name: str) -> None:
    (OUT / name).write_text(json.dumps(obj, indent=2, default=str))


sim = execute_dashboard_simulation()
vm = sim["view_model"]
rp = vm.risk_panel
snap = sim["portfolio_snapshot"]

dump(rp.model_dump(mode="json"), "risk_panel.json")
dump([r.model_dump(mode="json") for r in vm.debate_rows], "debate_rows.json")
dump([o.model_dump(mode="json") for o in sim["orders"]], "orders.json")
dump(
    {
        "cash": snap.cash,
        "total_equity": snap.total_equity,
        "weights": snap.weights,
        "positions": {k: v.model_dump(mode="json") for k, v in snap.positions.items()},
    },
    "snapshot.json",
)

backtests = {}
for key in ("finagent_backtest", "equal_weight_backtest", "buy_and_hold_backtest"):
    bt = sim[key]
    d = bt.model_dump(mode="json")
    snaps = d.pop("snapshots", None)
    d["equity_curve"] = [
        {"timestamp": str(s.timestamp), "total_equity": s.total_equity} for s in bt.snapshots
    ]
    backtests[key] = d
dump(backtests, "backtests.json")

abl = sim["ablation_report"]
dump(
    {
        name: {
            "enabled_agents": sorted(v.enabled_agents),
            "return_delta_vs_full": v.return_delta_vs_full,
            "metrics": v.metrics.model_dump(mode="json", exclude={"snapshots"}),
        }
        for name, v in abl.variants.items()
    },
    "ablation.json",
)
dump(
    [p.model_dump(mode="json") for p in sim["sensitivity_report"].points],
    "sensitivity.json",
)
print("Wrote offline results to", OUT)
