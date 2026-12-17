"""Dashboard Package (Step 12): View-models and interactive Streamlit application."""

from finagent.dashboard.app import (
    execute_dashboard_simulation,
    render_dashboard_markdown,
)
from finagent.dashboard.view_models import (
    AssetDebateRow,
    DashboardRiskPanel,
    DashboardViewModel,
    build_dashboard_view_model,
)

__all__ = [
    "AssetDebateRow",
    "DashboardRiskPanel",
    "DashboardViewModel",
    "build_dashboard_view_model",
    "execute_dashboard_simulation",
    "render_dashboard_markdown",
]
