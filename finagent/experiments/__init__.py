"""Research Experiments Package (Step 15): Walk-Forward, Ablation, and Sensitivity Studies."""

from finagent.experiments.exporter import (
    ThesisExperimentBundle,
    build_historical_backtest_steps,
    export_thesis_experiment_bundle,
    run_thesis_experiments,
)
from finagent.experiments.runner import (
    AblationStudyReport,
    AblationVariantResult,
    SensitivityAnalysisReport,
    SensitivityPoint,
    WalkForwardExperimentReport,
    WalkForwardFoldResult,
    WalkForwardWindow,
    generate_walk_forward_splits,
    run_ablation_study,
    run_sensitivity_analysis,
    run_walk_forward_experiment,
)

__all__ = [
    "AblationStudyReport",
    "AblationVariantResult",
    "SensitivityAnalysisReport",
    "SensitivityPoint",
    "ThesisExperimentBundle",
    "WalkForwardExperimentReport",
    "WalkForwardFoldResult",
    "WalkForwardWindow",
    "build_historical_backtest_steps",
    "export_thesis_experiment_bundle",
    "generate_walk_forward_splits",
    "run_ablation_study",
    "run_sensitivity_analysis",
    "run_thesis_experiments",
    "run_walk_forward_experiment",
]
