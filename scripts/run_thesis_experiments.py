"""CLI script to run historical FinAgent experiments and export thesis tables.

Example:
    .venv/bin/python scripts/run_thesis_experiments.py \\
        --symbols AAPL MSFT NVDA \\
        --start 2024-06-01 \\
        --end 2025-03-01 \\
        --output-dir reports/thesis_experiments
"""

import argparse
from datetime import date, datetime, timezone
from pathlib import Path
import sys
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finagent.dashboard.live_feed import fetch_live_yahoo_news_articles  # noqa: E402
from finagent.experiments.exporter import (  # noqa: E402
    export_thesis_experiment_bundle,
    run_thesis_experiments,
)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run historical FinAgent walk-forward, ablation, and sensitivity experiments."
    )
    parser.add_argument(
        "--symbols",
        nargs="+",
        default=["AAPL", "MSFT", "NVDA"],
        help="Ticker symbols to evaluate (default: AAPL MSFT NVDA).",
    )
    parser.add_argument(
        "--start",
        default="2024-06-01",
        help="Evaluation start date in YYYY-MM-DD (default: 2024-06-01).",
    )
    parser.add_argument(
        "--end",
        default="2025-03-01",
        help="Evaluation end date in YYYY-MM-DD (default: 2025-03-01).",
    )
    parser.add_argument(
        "--rebalance-days",
        type=int,
        default=5,
        help="Trading bars between rebalance steps (default: 5).",
    )
    parser.add_argument(
        "--window-size",
        type=int,
        default=6,
        help="Steps per rolling walk-forward fold (default: 6).",
    )
    parser.add_argument(
        "--step-stride",
        type=int,
        default=2,
        help="Fold stride in rebalance steps (default: 2).",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=1_000_000.0,
        help="Initial virtual capital in USD (default: 1000000).",
    )
    parser.add_argument(
        "--tx-cost-bps",
        type=float,
        default=10.0,
        help="Transaction cost in basis points (default: 10.0).",
    )
    parser.add_argument(
        "--slippage-bps",
        type=float,
        default=5.0,
        help="Execution slippage in basis points (default: 5.0).",
    )
    parser.add_argument(
        "--include-news",
        action="store_true",
        help="Fetch Yahoo headlines for SentimentAgent (point-in-time filtered).",
    )
    parser.add_argument(
        "--include-fred",
        action="store_true",
        help="Fetch live FRED macroeconomic series using FRED_API_KEY from .env.",
    )
    parser.add_argument(
        "--output-dir",
        default="reports/thesis_experiments",
        help="Output folder for CSV, Markdown, and JSON artifacts.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    start_dt = date.fromisoformat(args.start)
    end_dt = date.fromisoformat(args.end)
    articles_by_sym = (
        fetch_live_yahoo_news_articles(
            args.symbols,
            as_of=datetime.combine(end_dt, datetime.min.time(), tzinfo=timezone.utc),
            max_per_symbol=5,
        )
        if args.include_news
        else None
    )

    bundle = run_thesis_experiments(
        symbols=args.symbols,
        start_date=start_dt,
        end_date=end_dt,
        rebalance_every_n_days=args.rebalance_days,
        window_size=args.window_size,
        step_stride=args.step_stride,
        initial_capital=args.capital,
        transaction_cost_bps=args.tx_cost_bps,
        slippage_bps=args.slippage_bps,
        sentiment_articles_by_symbol=articles_by_sym,
        include_live_macro=args.include_fred,
    )
    written = export_thesis_experiment_bundle(bundle, output_dir=args.output_dir)

    fa = bundle.finagent_metrics
    print(f"FinAgent experiments complete ({bundle.step_count} steps, {bundle.walk_forward_report.total_folds} folds)")
    print(
        f"FinAgent: Return={fa.cumulative_return * 100:.2f}%, "
        f"Sharpe={fa.sharpe_ratio:.2f}, MaxDD={fa.max_drawdown * 100:.2f}%"
    )
    for label, path in written.items():
        print(f" - {label}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
