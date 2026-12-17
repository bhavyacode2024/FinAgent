"""Offline unit tests for historical backtest builder and thesis experiment exporter (Step 16)."""

from datetime import date, datetime, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from finagent.agents.llm import CallableMockLLMProvider
from finagent.agents.sentiment_model import DeterministicTestFinBERTModel, NewsArticleItem
from finagent.data.fred import MacroDataProvider, MacroObservation
from finagent.data.providers.base import MarketDataProvider
from finagent.data.service import MarketDataService
from finagent.experiments.exporter import (
    ThesisExperimentBundle,
    build_historical_backtest_steps,
    export_thesis_experiment_bundle,
    run_thesis_experiments,
)
from scripts import run_thesis_experiments as cli_script


class _FixtureHistoricalMarketProvider(MarketDataProvider):
    """TEST FIXTURE provider generating multi-month deterministic OHLCV series."""

    @property
    def provider_name(self) -> str:
        return "test_fixture_historical"

    def fetch_ohlcv(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> pd.DataFrame:
        dates = pd.date_range(start=start_date, end=end_date, freq="B", tz="UTC")
        sym = symbol.strip().upper()
        base = 100.0 if sym == "AAPL" else (180.0 if sym == "MSFT" else 140.0)
        n = len(dates)
        idx = np.arange(n, dtype=np.float64)
        closes = base + 0.35 * idx + 2.0 * np.sin(idx * 0.25)
        return pd.DataFrame(
            {
                "timestamp": dates,
                "symbol": sym,
                "open": closes - 0.4,
                "high": closes + 0.9,
                "low": closes - 0.9,
                "close": closes,
                "volume": np.full(n, 2_000_000.0),
            }
        )


class _FixtureHistoricalMacroProvider(MacroDataProvider):
    """TEST FIXTURE FRED-compatible provider for offline historical runs."""

    @property
    def provider_name(self) -> str:
        return "test_fixture_macro"

    def fetch_series_observations(
        self,
        series_id: str,
        start_date: date,
        end_date: date,
        as_of: datetime,
    ) -> list[MacroObservation]:
        base = {"FEDFUNDS": (5.25, 5.0), "CPIAUCSL": (310.0, 312.0), "GDPC1": (22400.0, 22650.0), "UNRATE": (3.8, 4.0)}
        v0, v1 = base.get(series_id, (100.0, 101.0))
        return [
            MacroObservation(
                series_id=series_id,
                observation_date=date(2024, 1, 1),
                available_at=datetime(2024, 1, 10, tzinfo=timezone.utc),
                value=v0,
                frequency="monthly",
                source=f"FIXTURE:{series_id}",
                is_test_fixture=True,
            ),
            MacroObservation(
                series_id=series_id,
                observation_date=date(2024, 6, 1),
                available_at=datetime(2024, 6, 10, tzinfo=timezone.utc),
                value=v1,
                frequency="monthly",
                source=f"FIXTURE:{series_id}",
                is_test_fixture=True,
            ),
        ]


def test_build_historical_backtest_steps_enforces_chronology_and_no_future_news() -> None:
    service = MarketDataService(provider=_FixtureHistoricalMarketProvider(), use_cache=False)
    articles = {
        "AAPL": [
            NewsArticleItem(
                article_id="early-aapl",
                symbol="AAPL",
                published_at=datetime(2024, 7, 1, 12, 0, tzinfo=timezone.utc),
                source="FixtureWire",
                headline="Apple expands services subscription growth",
                article_text="Services revenue expanded strongly.",
                is_test_fixture=True,
            ),
            NewsArticleItem(
                article_id="late-aapl",
                symbol="AAPL",
                published_at=datetime(2024, 11, 20, 12, 0, tzinfo=timezone.utc),
                source="FixtureWire",
                headline="Late Q4 article not visible in July",
                article_text="Later Q4 earnings announcement.",
                is_test_fixture=True,
            ),
        ]
    }

    steps = build_historical_backtest_steps(
        symbols=["AAPL", "MSFT"],
        start_date=date(2024, 7, 1),
        end_date=date(2024, 9, 30),
        rebalance_every_n_days=10,
        market_data_service=service,
        sentiment_articles_by_symbol=articles,
        macro_provider=_FixtureHistoricalMacroProvider(),
    )

    assert len(steps) >= 5
    timestamps = [s.orchestration_input.as_of for s in steps]
    assert timestamps == sorted(timestamps)

    # None of the steps up through Sept 30 may include the Nov 20 article;
    # Step 0 (2024-07-01 00:00 UTC) must also exclude the 12:00 UTC article.
    for step in steps:
        sent_in = step.orchestration_input.sentiment_inputs.get("AAPL")
        if step.orchestration_input.as_of >= datetime(2024, 7, 1, 12, 0, tzinfo=timezone.utc):
            assert sent_in is not None
            assert [a.article_id for a in sent_in.articles] == ["early-aapl"]
            assert "sentiment" in step.orchestration_input.enabled_agents
        else:
            assert sent_in is None
            assert "sentiment" not in step.orchestration_input.enabled_agents
        assert step.orchestration_input.macro_input is not None
        assert "macro" in step.orchestration_input.enabled_agents


def test_run_and_export_thesis_experiments_creates_all_artifacts(tmp_path: Path) -> None:
    service = MarketDataService(provider=_FixtureHistoricalMarketProvider(), use_cache=False)
    bundle = run_thesis_experiments(
        symbols=["AAPL", "MSFT"],
        start_date=date(2024, 7, 1),
        end_date=date(2024, 10, 15),
        rebalance_every_n_days=10,
        window_size=4,
        step_stride=2,
        initial_capital=500_000.0,
        market_data_service=service,
        llm_provider=CallableMockLLMProvider(name="mock_thesis_llm"),
        sentiment_model=DeterministicTestFinBERTModel(),
        macro_provider=_FixtureHistoricalMacroProvider(),
    )

    assert isinstance(bundle, ThesisExperimentBundle)
    assert bundle.llm_provider_used == "mock_thesis_llm"
    assert bundle.step_count >= 5
    assert bundle.walk_forward_report.total_folds >= 1
    assert "full_finagent" in bundle.ablation_report.variants
    assert len(bundle.sensitivity_report.points) == 12

    written = export_thesis_experiment_bundle(bundle, output_dir=tmp_path)
    assert set(written.keys()) == {
        "strategy_comparison_csv",
        "walk_forward_folds_csv",
        "ablation_study_csv",
        "sensitivity_grid_csv",
        "summary_report_md",
        "experiment_results_json",
    }
    for path in written.values():
        assert path.exists() and path.stat().st_size > 0

    strat_df = pd.read_csv(written["strategy_comparison_csv"])
    assert list(strat_df["strategy"]) == ["FinAgent", "Equal-Weight", "Buy-and-Hold"]

    ablation_df = pd.read_csv(written["ablation_study_csv"])
    assert "no_risk_gate" in set(ablation_df["variant_name"])

    sens_df = pd.read_csv(written["sensitivity_grid_csv"])
    assert len(sens_df) == 12

    md_text = written["summary_report_md"].read_text(encoding="utf-8")
    assert "## 1. Full-Window Strategy Comparison" in md_text
    assert "## 3. Agent Ablation Study Summary" in md_text

    parsed_json = json.loads(written["experiment_results_json"].read_text(encoding="utf-8"))
    assert parsed_json["symbols"] == ["AAPL", "MSFT"]
    assert parsed_json["step_count"] == bundle.step_count


def test_cli_run_thesis_experiments_smoke(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = MarketDataService(provider=_FixtureHistoricalMarketProvider(), use_cache=False)

    orig_run = cli_script.run_thesis_experiments

    def _patched_run(**kwargs):
        kwargs["market_data_service"] = service
        kwargs["llm_provider"] = CallableMockLLMProvider(name="cli_mock_llm")
        kwargs["sentiment_model"] = DeterministicTestFinBERTModel()
        return orig_run(**kwargs)

    monkeypatch.setattr(cli_script, "run_thesis_experiments", _patched_run)

    exit_code = cli_script.main(
        [
            "--symbols",
            "AAPL",
            "MSFT",
            "--start",
            "2024-07-01",
            "--end",
            "2024-09-30",
            "--rebalance-days",
            "10",
            "--window-size",
            "3",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert exit_code == 0
    assert (tmp_path / "summary_report.md").exists()
    assert (tmp_path / "strategy_comparison.csv").exists()
