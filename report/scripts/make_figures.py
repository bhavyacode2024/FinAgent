"""Generate all report figures (PNG, 200 dpi) into report/figures/.

Diagrams are drawn with matplotlib primitives. Data figures use ONLY the offline
synthetic-fixture results in report/data/ (labelled as synthetic in captions).
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FIG = ROOT / "report" / "figures"
DATA = ROOT / "report" / "data"
FIG.mkdir(parents=True, exist_ok=True)

EMERALD, TEAL, INK, AMBER, INDIGO, SLATE, RED = (
    "#059669", "#0d9488", "#18181b", "#d97706", "#4f46e5", "#64748b", "#dc2626",
)
PALE = {
    "green": "#d1fae5", "teal": "#ccfbf1", "amber": "#fef3c7", "indigo": "#e0e7ff",
    "slate": "#e2e8f0", "red": "#fee2e2", "white": "#ffffff", "ink": "#27272a",
}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})


def canvas(w=12, h=7):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, text, fc="white", ec=INK, fs=8.5, bold=False, tc=INK, lw=1.3, style="round,pad=0.4,rounding_size=1.2"):
    p = FancyBboxPatch((x, y), w, h, boxstyle=style, fc=fc, ec=ec, lw=lw)
    ax.add_patch(p)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs,
            fontweight="bold" if bold else "normal", color=tc, wrap=True)
    return (x, y, w, h)


def arrow(ax, p1, p2, text="", color=INK, ls="-", fs=7.5, rad=0.0, off=(0, 1.2)):
    a = FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=12, lw=1.3, color=color,
                        linestyle=ls, connectionstyle=f"arc3,rad={rad}")
    ax.add_patch(a)
    if text:
        ax.text((p1[0] + p2[0]) / 2 + off[0], (p1[1] + p2[1]) / 2 + off[1], text,
                ha="center", va="center", fontsize=fs, color=color,
                bbox=dict(fc="white", ec="none", pad=0.6, alpha=0.9))


def title(ax, text, y=None):
    ymax = ax.get_ylim()[1]
    ax.text(50, (y if y else ymax - 2), text, ha="center", va="center", fontsize=12, fontweight="bold", color=INK)


def save(fig, name):
    fig.savefig(FIG / name, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def mid(b, side):
    x, y, w, h = b
    return {"l": (x, y + h / 2), "r": (x + w, y + h / 2), "t": (x + w / 2, y + h), "b": (x + w / 2, y)}[side]


# ---------------------------------------------------------------- Fig: system architecture
def fig_architecture():
    fig, ax = canvas(12, 8.6)
    title(ax, "Figure: FinAgent Layered System Architecture")
    # layers
    layers = [
        (78, "Presentation Layer", PALE["indigo"], INDIGO),
        (60, "Orchestration Layer", PALE["green"], EMERALD),
        (40, "Deterministic Quantitative Layer", PALE["amber"], AMBER),
        (20, "Data & Persistence Layer", PALE["slate"], SLATE),
    ]
    for y, name, fc, ec in layers:
        box(ax, 3, y, 94, 16.5, "", fc=fc, ec=ec, lw=1.6)
        ax.text(5, y + 15, name, fontsize=9.5, fontweight="bold", color=ec, va="center")
    # presentation
    box(ax, 8, 80, 26, 9, "Streamlit Dashboard\n(Glassy UI V2, 6 tabs)", "white", INDIGO)
    box(ax, 38, 80, 26, 9, "FastAPI Service\n/health  /portfolio/*", "white", INDIGO)
    box(ax, 68, 80, 26, 9, "CLI: run_thesis_experiments.py\n(CSV / MD / JSON export)", "white", INDIGO)
    # orchestration
    ys = 62
    box(ax, 6, ys, 14, 9, "Fundamental\nAgent", "white", EMERALD)
    box(ax, 22, ys, 14, 9, "Technical\nAgent", "white", EMERALD)
    box(ax, 38, ys, 14, 9, "Sentiment\nAgent", "white", EMERALD)
    box(ax, 54, ys, 14, 9, "Macro\nAgent", "white", EMERALD)
    box(ax, 71, ys, 12, 9, "Portfolio\nManager", "white", EMERALD, bold=True)
    box(ax, 85, ys, 11, 9, "Risk Gate\n(no LLM)", PALE["red"], RED, bold=True)
    # quant
    box(ax, 6, 42, 20, 9, "Indicators: SMA/EMA/RSI/\nMACD/ROC/volatility", "white", AMBER)
    box(ax, 29, 42, 20, 9, "Ratios: growth, margins,\nROE, D/E, FCF", "white", AMBER)
    box(ax, 52, 42, 20, 9, "VaR / CVaR / MaxDD /\nHHI / limits", "white", AMBER)
    box(ax, 75, 42, 20, 9, "Paper engine, slippage,\ncosts, walk-forward", "white", AMBER)
    # data
    box(ax, 6, 22, 16, 9, "Yahoo Finance\n(OHLCV, quotes)", "white", SLATE)
    box(ax, 24, 22, 16, 9, "SEC EDGAR\n(10-K/10-Q/8-K)", "white", SLATE)
    box(ax, 42, 22, 16, 9, "FRED\n(macro series)", "white", SLATE)
    box(ax, 60, 22, 16, 9, "News headlines\n(timestamped)", "white", SLATE)
    box(ax, 78, 22, 17, 9, "MongoDB / in-memory\nstore, FAISS index", "white", SLATE)
    # arrows
    for x in (21, 51, 81):
        arrow(ax, (x, 80), (x, 71.5), "", INDIGO)
    arrow(ax, (50, 62), (50, 51.5), "reads verified numbers", AMBER)
    arrow(ax, (50, 42), (50, 31.5), "point-in-time data", SLATE)
    # LLM box
    box(ax, 30, 1.5, 40, 8, "LLM Provider Abstraction  (mock | OpenAI-compatible | Groq | Ollama | Gemini)", PALE["white"], TEAL, bold=False, fs=8)
    arrow(ax, (50, 9.5), (50, 19.5), "qualitative interpretation only", TEAL, ls="--")
    save(fig, "fig_architecture.png")


# ---------------------------------------------------------------- Fig: workflow
def fig_workflow():
    fig, ax = canvas(12, 8)
    title(ax, "Figure: Multi-Agent Decision Workflow (one decision cycle at time t)")
    inp = box(ax, 3, 66, 14, 9, "Inputs at time t\n(as_of, symbols,\nconstraints)", PALE["slate"], SLATE)
    f = box(ax, 24, 70, 15, 8, "fundamental_node", "white", EMERALD)
    t = box(ax, 24, 59, 15, 8, "technical_node", "white", EMERALD)
    s = box(ax, 24, 48, 15, 8, "sentiment_node", "white", EMERALD)
    m = box(ax, 24, 37, 15, 8, "macro_node", "white", EMERALD)
    bun = box(ax, 46, 53, 15, 12, "Build\nAssetResearchBundle\nper symbol", PALE["teal"], TEAL)
    pm = box(ax, 67, 53, 15, 12, "portfolio_manager_node\nsynthesis + constraints\n-> target weights w_t", PALE["green"], EMERALD, bold=True)
    rg = box(ax, 67, 30, 15, 12, "risk_gate_node\nVaR, CVaR, DD, limits\n(deterministic)", PALE["red"], RED, bold=True)
    ok = box(ax, 87, 33, 11, 7, "APPROVE", PALE["green"], EMERALD, bold=True)
    fb = box(ax, 45, 12, 22, 9, "risk_fallback_cash\n(100% cash if max\nrevisions exhausted)", PALE["amber"], AMBER)
    ex = box(ax, 85, 12, 13, 9, "Paper-trading\nengine executes\norders", PALE["indigo"], INDIGO)
    for b in (f, t, s, m):
        arrow(ax, mid(inp, "r"), mid(b, "l"), "", SLATE)
        arrow(ax, mid(b, "r"), mid(bun, "l"), "", EMERALD)
    arrow(ax, mid(bun, "r"), mid(pm, "l"), "bundles + macro", TEAL)
    arrow(ax, mid(pm, "b"), mid(rg, "t"), "proposal", EMERALD)
    arrow(ax, mid(rg, "r"), mid(ok, "l"), "no violations", EMERALD)
    arrow(ax, mid(ok, "b"), mid(ex, "t"), "", EMERALD)
    arrow(ax, (67, 33), (56, 21), "REVISE (revisions\nexhausted)", AMBER, off=(-5, 1))
    arrow(ax, mid(fb, "r"), mid(ex, "l"), "", AMBER)
    arrow(ax, (75, 53), (75, 53.1), "", EMERALD)
    arrow(ax, (82, 36), (82, 53), "REVISE: scale exposure by\nrecommended_revision_factor\n(revision loop <= max_revisions)", RED, rad=-0.35, off=(11, 0))
    ax.text(3, 5, "Each node appends a WorkflowTraceEvent (step_index, node_name, summary, details) to the audit trace.\n"
                  "Disabled nodes (ablation) are skipped; a disabled risk gate records 'risk_gate_bypassed'.",
            fontsize=8, color=SLATE, va="center")
    save(fig, "fig_workflow.png")


# ---------------------------------------------------------------- Fig: SDLC
def fig_sdlc():
    fig, ax = canvas(12, 6.2)
    title(ax, "Figure: SDLC Model Followed - Iterative-Incremental (Phase-wise Milestones)")
    phases = [
        ("1. Requirements\n& Feasibility", PALE["indigo"], INDIGO),
        ("2. System Design\n(architecture, schemas)", PALE["teal"], TEAL),
        ("3. Implementation\n(one module per milestone)", PALE["green"], EMERALD),
        ("4. Testing\n(offline pytest, AppTest)", PALE["amber"], AMBER),
        ("5. Integration &\nDeployment (UI/API)", PALE["slate"], SLATE),
        ("6. Evaluation &\nMaintenance", PALE["red"], RED),
    ]
    x = 3
    for i, (t_, fc, ec) in enumerate(phases):
        b = box(ax, x, 34, 14, 14, t_, fc, ec, bold=True, fs=8)
        if i:
            arrow(ax, (x - 2.2, 41), (x, 41), "", INK)
        x += 16
    # iteration loop
    arrow(ax, (91, 34), (10, 34), "", RED, ls="--", rad=0.25)
    ax.text(50, 20, "Feedback loop: test failures, UI defects and review comments feed the next increment", ha="center", color=RED, fontsize=9)
    ax.text(50, 12, "Milestones: Foundation -> Quant & Risk Math -> Data Ingestion -> Agents & Orchestrator -> Paper Trading & Backtester -> Dashboard",
            ha="center", fontsize=8.5, color=SLATE)
    ax.text(50, 54, "Verification gates at every increment: pytest exit code 0 | compileall | Streamlit AppTest", ha="center", fontsize=9, color=INK)
    save(fig, "fig_sdlc.png")


# ---------------------------------------------------------------- Fig: data flow (DFD level 0/1)
def fig_dfd():
    fig, ax = canvas(12, 7.5)
    title(ax, "Figure: Data Flow Diagram (Level 1)")
    ext = [("User /\nAnalyst", 3, 55), ("Yahoo\nFinance", 3, 36), ("SEC EDGAR", 3, 22), ("FRED API", 3, 8)]
    eb = {}
    for t_, x, y in ext:
        eb[t_] = box(ax, x, y, 13, 9, t_, PALE["slate"], SLATE, style="square,pad=0.3")
    p1 = box(ax, 26, 42, 17, 12, "P1\nData Ingestion &\nValidation", "white", AMBER, bold=True)
    p2 = box(ax, 50, 55, 17, 12, "P2\nSpecialist Agents\n(4 analysts)", "white", EMERALD, bold=True)
    p3 = box(ax, 50, 28, 17, 12, "P3\nPortfolio Manager\n+ Risk Gate", PALE["red"], RED, bold=True)
    p4 = box(ax, 74, 42, 17, 12, "P4\nPaper Trading &\nBacktesting", "white", INDIGO, bold=True)
    d1 = box(ax, 26, 12, 17, 9, "D1  Cache / Store\n(memory | MongoDB)", PALE["slate"], SLATE, style="square,pad=0.3")
    d2 = box(ax, 74, 12, 17, 9, "D2  Reports / Trace\n(CSV, MD, JSON)", PALE["slate"], SLATE, style="square,pad=0.3")
    arrow(ax, mid(eb["Yahoo\nFinance"], "r"), (26, 46), "OHLCV, quotes, news", AMBER)
    arrow(ax, mid(eb["SEC EDGAR"], "r"), (26, 44), "filings", AMBER, rad=-0.1)
    arrow(ax, mid(eb["FRED API"], "r"), (26, 43), "macro series", AMBER, rad=-0.15)
    arrow(ax, mid(p1, "r"), mid(p2, "l"), "timestamped records", AMBER)
    arrow(ax, mid(p2, "b"), mid(p3, "t"), "4 analyst reports", EMERALD)
    arrow(ax, mid(p3, "r"), (74, 46), "approved weights", RED)
    arrow(ax, mid(p4, "b"), mid(d2, "t"), "orders, metrics", INDIGO)
    arrow(ax, (34.5, 42), (34.5, 21), "cache", SLATE)
    arrow(ax, mid(p4, "t"), (16, 62), "dashboard / API views", INDIGO, rad=0.25, off=(0, 3))
    arrow(ax, (16, 60), (50, 60), "request: symbols, limits", INK, off=(0, 2))
    save(fig, "fig_dfd.png")


# ---------------------------------------------------------------- Fig: temporal integrity
def fig_temporal():
    fig, ax = canvas(12, 5.2)
    title(ax, "Figure: Temporal Integrity - Zero Look-Ahead Bias")
    ax.plot([5, 95], [25, 25], color=INK, lw=2)
    ax.annotate("", xy=(96, 25), xytext=(94, 25), arrowprops=dict(arrowstyle="-|>", color=INK))
    ax.text(97, 25, "time", va="center", fontsize=8)
    ax.axvline(60, ymin=0.12, ymax=0.78, color=RED, lw=2.2)
    ax.text(60, 52, "decision time t\n(as_of)", ha="center", color=RED, fontweight="bold", fontsize=9)
    ax.axvspan(5, 60, ymin=0.22, ymax=0.40, color=PALE["green"])
    ax.text(32, 29, "VISIBLE: D_t = records with available_at <= t", ha="center", color=EMERALD, fontweight="bold")
    ax.axvspan(60, 95, ymin=0.22, ymax=0.40, color=PALE["red"])
    ax.text(77, 29, "EXCLUDED (future)", ha="center", color=RED, fontweight="bold")
    for x, lab, c in [(15, "10-K filed", EMERALD), (30, "FRED release", EMERALD), (45, "news item", EMERALD), (55, "price bar", EMERALD), (72, "future news\n(dropped)", RED), (86, "future bar\n(dropped)", RED)]:
        ax.plot([x], [25], "o", color=c, ms=8)
        ax.text(x, 18, lab, ha="center", fontsize=8, color=c)
    ax.text(50, 6, "Every record carries an explicit availability timestamp; agents and the backtester filter on it before use.", ha="center", fontsize=8.5, color=SLATE)
    save(fig, "fig_temporal.png")


# ---------------------------------------------------------------- Fig: risk gate flowchart
def fig_riskgate():
    fig, ax = canvas(11, 8.4)
    title(ax, "Figure: Deterministic Risk Gate - Evaluation Flowchart")
    steps = [
        "Receive proposed weights w_t",
        "1. Position limit: w_i <= max_position_weight?",
        "2. Cash reserve: cash >= min_cash_weight?",
        "3. Sector limit: sum(sector) <= max_sector_weight?",
        "4. Build portfolio returns R_p = sum(w_i * r_i)",
        "5. VaR95 <= max_daily_var ?  CVaR95 <= max_daily_cvar ?",
        "6. MaxDD <= max_drawdown_limit ?",
    ]
    y = 83
    prev = None
    for i, s_ in enumerate(steps):
        b = box(ax, 5, y, 42, 7.5, s_, "white" if i else PALE["slate"], INK if i else SLATE, fs=8)
        if prev:
            arrow(ax, mid(prev, "b"), mid(b, "t"), "")
        prev = b
        y -= 11
    dec = box(ax, 5, y, 42, 8, "Any violation recorded?", PALE["amber"], AMBER, bold=True)
    arrow(ax, mid(prev, "b"), mid(dec, "t"), "")
    appr = box(ax, 56, y + 14, 36, 8, "APPROVE -> proceed to execution", PALE["green"], EMERALD, bold=True)
    rev = box(ax, 56, y - 6, 36, 14, "REVISE\nfactor = clip(min(0.70, 0.90*VaR_lim/VaR,\n0.90*CVaR_lim/CVaR, 0.85*DD_lim/DD), 0.10, 0.85)", PALE["red"], RED, fs=7.5)
    arrow(ax, mid(dec, "r"), mid(appr, "l"), "No", EMERALD, rad=-0.2)
    arrow(ax, mid(dec, "r"), mid(rev, "l"), "Yes", RED, rad=0.2)
    ex = box(ax, 56, y - 24, 36, 9, "PM re-allocates with scaled exposure\n(loop <= max_revisions, else 100% cash)", PALE["amber"], AMBER, fs=7.5)
    arrow(ax, mid(rev, "b"), mid(ex, "t"), "")
    ax.text(50, 2, "The gate is pure Python/NumPy. No LLM output can override a violation.", ha="center", fontsize=8.5, color=RED, fontweight="bold")
    save(fig, "fig_riskgate.png")


# ---------------------------------------------------------------- Fig: class diagram
def fig_classes():
    fig, ax = canvas(12, 8)
    title(ax, "Figure: Core Class / Component Diagram (simplified)")

    def cls(x, y, w, name, attrs, color=EMERALD):
        h = 8 + 3.4 * len(attrs)
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="square,pad=0.2", fc="white", ec=color, lw=1.4))
        ax.add_patch(FancyBboxPatch((x, y + h - 5), w, 5, boxstyle="square,pad=0.2", fc=color, ec=color))
        ax.text(x + w / 2, y + h - 2.5, name, ha="center", va="center", color="white", fontweight="bold", fontsize=8.5)
        for i, a_ in enumerate(attrs):
            ax.text(x + 1, y + h - 8.5 - 3.4 * i, a_, fontsize=7, va="center", color=INK)
        return (x, y, w, h)

    llm = cls(3, 62, 24, "<<abstract>> LLMProvider", ["+provider_name: str", "+generate_structured(sys,", "   user, response_model)"], TEAL)
    un = cls(3, 40, 24, "UnconfiguredLLMProvider", ["fallback (raises Unavailable)"], SLATE)
    oa = cls(30, 62, 26, "OpenAICompatibleLLMProvider", ["api_key, model, base_url", "timeout_seconds"], TEAL)
    gm = cls(30, 44, 26, "GeminiLLMProvider", ["DEFAULT_BASE_URL", "provider_name = gemini:<m>"], TEAL)
    orch = cls(60, 62, 36, "FinAgentOrchestrator", ["fundamental/technical/sentiment/macro agents", "portfolio_manager, risk_gate", "+run_cycle(OrchestrationInput)"], EMERALD)
    pm = cls(60, 40, 17, "PortfolioManagerAgent", ["+allocate(input)"], EMERALD)
    rg = cls(79, 40, 17, "RiskManagerGate", ["limits: RiskLimits", "+evaluate(proposal)"], RED)
    eng = cls(60, 18, 17, "PaperTradingEngine", ["+rebalance_to_weights()"], INDIGO)
    bt = cls(79, 18, 17, "WalkForwardBacktester", ["+run_orchestrated_strategy", "+run_*_benchmark"], INDIGO)
    ag = cls(3, 12, 53, "Specialist Agents (deterministic core + LLM)",
             ["FundamentalAgent.analyze()   TechnicalAgent.analyze()   SentimentAgent.analyze()   MacroAgent.analyze()"], EMERALD)
    arrow(ax, (27, 66), (30, 66), "", INK)
    arrow(ax, (15, 62), (15, 45), "implements", INK, ls="--")
    arrow(ax, (43, 62), (43, 52.5), "extends", INK, ls="--")
    arrow(ax, (60, 68), (56, 68), "", INK)
    arrow(ax, (68, 62), (68, 54), "uses", INK)
    arrow(ax, (88, 62), (88, 54), "uses", INK)
    arrow(ax, (68, 40), (68, 30), "weights", INK)
    arrow(ax, (79, 25), (77, 25), "", INK)
    save(fig, "fig_classes.png")


# ---------------------------------------------------------------- Fig: ER / data model
def fig_er():
    fig, ax = canvas(12, 7.5)
    title(ax, "Figure: Logical Data Model (Pydantic contracts / persistence entities)")

    def ent(x, y, w, name, fields, color):
        h = 8 + 3.3 * len(fields)
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="square,pad=0.2", fc="white", ec=color, lw=1.4))
        ax.add_patch(FancyBboxPatch((x, y + h - 5), w, 5, boxstyle="square,pad=0.2", fc=color, ec=color))
        ax.text(x + w / 2, y + h - 2.5, name, ha="center", va="center", color="white", fontweight="bold", fontsize=8.5)
        for i, f_ in enumerate(fields):
            ax.text(x + 1, y + h - 8.3 - 3.1 * i, f_, fontsize=7, va="center")
        return (x, y, w, h)

    d = ent(3, 45, 22, "DecisionRecord", ["PK decision_id", "as_of_timestamp", "symbols[]", "approved_for_execution", "revision_iterations"], EMERALD)
    o = ent(36, 52, 22, "SimulatedOrder", ["PK order_id", "FK decision_id", "symbol, side, quantity", "reference/execution_price", "transaction_cost, slippage", "resulting_cash"], INDIGO)
    s = ent(36, 18, 22, "PortfolioSnapshot", ["timestamp", "cash", "total_equity", "positions{symbol:Position}", "weights{symbol:float}"], INDIGO)
    r = ent(70, 52, 26, "RiskGateDecision", ["FK decision_id", "decision APPROVE|REVISE", "violations[]", "metrics: VaR, CVaR, MaxDD, HHI", "limits_used: RiskLimits"], RED)
    a = ent(70, 20, 26, "AssetSignalSynthesis", ["symbol, sector", "fundamental/technical/sentiment_signal", "composite_conviction [-1,1]", "disagreement_score", "supporting_sources[]"], EMERALD)
    k = ent(3, 12, 22, "MarketBar / MacroObservation", ["symbol/series_id", "timestamp / available_at", "OHLCV / value", "source"], SLATE)
    arrow(ax, (25, 56), (36, 60), "1..*", INK)
    arrow(ax, (25, 50), (70, 58), "1..1", INK, rad=-0.15)
    arrow(ax, (47, 52), (47, 38), "", INK)
    arrow(ax, (25, 46), (36, 30), "1..*", INK)
    arrow(ax, (70, 30), (58, 30), "", INK)
    arrow(ax, (14, 29), (14, 45), "feeds", INK, ls="--")
    save(fig, "fig_er.png")


# ---------------------------------------------------------------- Fig: sequence
def fig_sequence():
    fig, ax = canvas(12, 8)
    title(ax, "Figure: Sequence Diagram - One Dashboard Decision Cycle")
    actors = ["User", "Streamlit\nUI", "Orchestrator", "Analyst\nAgents", "LLM\nProvider", "Portfolio\nManager", "Risk\nGate", "Paper\nEngine"]
    xs = [6, 18, 31, 44, 57, 70, 82, 94]
    for x, a in zip(xs, actors):
        box(ax, x - 5, 80, 10, 7, a, PALE["slate"], SLATE, fs=7.5, bold=True)
        ax.plot([x, x], [6, 80], color=SLATE, lw=0.8, ls="--")
    msgs = [
        (0, 1, 74, "set limits / currency / agents"),
        (1, 2, 69, "run_cycle(OrchestrationInput)"),
        (2, 3, 64, "analyze(symbol) x 4"),
        (3, 4, 59, "interpret verified metrics"),
        (4, 3, 55, "structured JSON (or fallback)"),
        (3, 2, 51, "reports + evidence"),
        (2, 5, 46, "allocate(bundles, macro)"),
        (5, 6, 41, "proposal w_t"),
        (6, 5, 36, "APPROVE / REVISE(factor)"),
        (5, 2, 31, "final proposal"),
        (2, 7, 26, "rebalance_to_weights"),
        (7, 1, 21, "orders + snapshot"),
        (1, 0, 14, "render KPIs, charts, trace"),
    ]
    for a, b, y, t_ in msgs:
        arrow(ax, (xs[a], y), (xs[b], y), t_, INK if a < b else TEAL, ls="-" if a < b else "--", off=(0, 1.5), fs=7)
    save(fig, "fig_sequence.png")


# ---------------------------------------------------------------- Fig: deployment
def fig_deployment():
    fig, ax = canvas(12, 6.5)
    title(ax, "Figure: Deployment / Runtime View (local research workstation)")
    box(ax, 3, 15, 30, 62, "", PALE["indigo"], INDIGO, lw=1.6)
    ax.text(18, 74, "Client (Browser)", ha="center", fontweight="bold", color=INDIGO)
    box(ax, 7, 50, 22, 12, "Streamlit UI :8501\n(Glass V2 CSS, Plotly)", "white", INDIGO)
    box(ax, 7, 28, 22, 12, "Swagger UI :8000/docs", "white", INDIGO)
    box(ax, 38, 15, 33, 62, "", PALE["green"], EMERALD, lw=1.6)
    ax.text(54.5, 74, "Application Host (Python 3.12 venv)", ha="center", fontweight="bold", color=EMERALD)
    box(ax, 42, 52, 25, 11, "streamlit run app.py", "white", EMERALD)
    box(ax, 42, 36, 25, 11, "uvicorn finagent.api.main:app", "white", EMERALD)
    box(ax, 42, 20, 25, 11, "FinAgent core library\n(agents, risk, portfolio)", "white", EMERALD, bold=True)
    box(ax, 76, 15, 21, 62, "", PALE["slate"], SLATE, lw=1.6)
    ax.text(86.5, 74, "External Services", ha="center", fontweight="bold", color=SLATE)
    for i, t_ in enumerate(["Yahoo Finance", "SEC EDGAR", "FRED API", "Gemini / OpenAI /\nGroq / Ollama", "MongoDB (optional)"]):
        box(ax, 79, 60 - i * 11, 15, 8, t_, "white", SLATE, fs=7)
    arrow(ax, (29, 56), (42, 57), "HTTP", INDIGO)
    arrow(ax, (29, 34), (42, 41), "HTTP", INDIGO)
    arrow(ax, (67, 25), (79, 40), "HTTPS (public data)", SLATE)
    save(fig, "fig_deployment.png")


# ---------------------------------------------------------------- Fig: project timeline
def fig_timeline():
    fig, ax = plt.subplots(figsize=(12, 4.8))
    tasks = [
        ("Phase 1: Foundation (config, logging, API)", 0, 2, INDIGO),
        ("Phase 2: Quant & risk math", 2, 3, AMBER),
        ("Phase 3: Data ingestion (Yahoo, SEC, FRED)", 4, 3, SLATE),
        ("Phase 4: Agents & orchestrator", 6, 4, EMERALD),
        ("Phase 5: Paper trading & backtester", 9, 3, TEAL),
        ("Phase 6: Dashboard (Glass UI V2)", 11, 3, INDIGO),
        ("Phase 7: LLM providers (incl. Gemini)", 13, 2, RED),
        ("Phase 8: Experiments, testing & report", 14, 3, INK),
    ]
    for i, (n, s, d, c) in enumerate(tasks):
        ax.barh(len(tasks) - i, d, left=s, color=c, edgecolor="white", height=0.62)
        ax.text(s + 0.1, len(tasks) - i, n, va="center", color="white", fontsize=7.5, fontweight="bold")
    ax.set_yticks([])
    ax.set_xticks(range(0, 18, 2))
    ax.set_xticklabels([f"W{i + 1}" for i in range(0, 18, 2)])
    ax.set_xlabel("Indicative project timeline (relative weeks, overlapping increments)")
    ax.set_title("Figure: Indicative Project Schedule (Gantt-style)", fontweight="bold")
    ax.grid(axis="x", alpha=0.3)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    save(fig, "fig_timeline.png")


# ---------------------------------------------------------------- Fig: test pyramid
def fig_tests():
    fig, ax = canvas(10, 6)
    title(ax, "Figure: Testing Strategy (98 automated tests, all offline)")
    levels = [
        ("Streamlit AppTest\n(UI flows, widgets, currency sync)", 28, 52, 44, PALE["indigo"], INDIGO),
        ("Integration tests\n(orchestrator, providers wiring, API, exporter)", 18, 34, 64, PALE["green"], EMERALD),
        ("Unit tests: deterministic math\n(indicators, ratios, VaR/CVaR/DD, engine accounting)", 8, 16, 84, PALE["amber"], AMBER),
    ]
    for t_, x, y, w, fc, ec in levels:
        box(ax, x, y, w, 15, t_, fc, ec, bold=True, fs=8.5)
    ax.text(50, 6, "Principles: mocked HTTP/LLM/DB, no live keys, exact numeric assertions, no look-ahead fixtures", ha="center", fontsize=8.5, color=SLATE)
    save(fig, "fig_tests.png")


# ---------------------------------------------------------------- Fig: LLM abstraction
def fig_llm():
    fig, ax = canvas(11, 5.8)
    title(ax, "Figure: LLM Provider Abstraction and Graceful Degradation")
    ag = box(ax, 3, 36, 20, 14, "Agents\n(Fundamental, Technical,\nSentiment, Macro, PM)", PALE["green"], EMERALD, bold=True)
    fac = box(ax, 31, 36, 18, 14, "create_llm_provider\n(Settings.LLM_PROVIDER)", PALE["amber"], AMBER, bold=True)
    arrow(ax, mid(ag, "r"), mid(fac, "l"), "")
    provs = ["Unconfigured (fallback)", "OpenAI-compatible", "Groq", "Ollama (local)", "Gemini 2.5"]
    for i, p in enumerate(provs):
        b = box(ax, 62, 62 - i * 11.5, 30, 8, p, "white", TEAL, fs=8)
        arrow(ax, mid(fac, "r"), mid(b, "l"), "", TEAL)
    ax.text(30, 22, "On LLMError: agent uses a deterministic fallback summary,\nsets degraded_mode=True and logs a warning (pipeline never crashes).",
            fontsize=8, color=RED, va="center")
    save(fig, "fig_llm.png")


# ---------------------------------------------------------------- Data figures
def fig_equity():
    b = json.loads((DATA / "backtests.json").read_text())
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    names = {"finagent_backtest": ("FinAgent multi-agent", EMERALD), "equal_weight_backtest": ("Equal-weight benchmark", AMBER), "buy_and_hold_backtest": ("Buy-and-hold benchmark", INDIGO)}
    for k, (n, c) in names.items():
        xs = [e["timestamp"][:10] for e in b[k]["equity_curve"]]
        ys = [e["total_equity"] for e in b[k]["equity_curve"]]
        ax.plot(xs, ys, marker="o", color=c, label=n, lw=2)
    ax.set_ylabel("Portfolio equity (USD, virtual)")
    ax.set_title("Figure: Walk-forward equity curves - SYNTHETIC offline demo (4 weekly steps)", fontweight="bold", fontsize=10)
    ax.legend()
    ax.grid(alpha=0.3)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    save(fig, "fig_equity.png")


def fig_ablation():
    a = json.loads((DATA / "ablation.json").read_text())
    names = [k for k in a if k != "equal_weight_benchmark"]
    vals = [a[k]["metrics"]["cumulative_return"] * 100 for k in names]
    cols = [EMERALD if k == "full_finagent" else SLATE for k in names]
    fig, ax = plt.subplots(figsize=(9.5, 4.6))
    ax.bar(names, vals, color=cols)
    for i, v in enumerate(vals):
        ax.text(i, v + 0.05, f"{v:.2f}%", ha="center", fontsize=8)
    ax.set_ylabel("Cumulative return (%)")
    ax.set_title("Figure: Ablation study - SYNTHETIC offline demo", fontweight="bold", fontsize=10)
    plt.xticks(rotation=20)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    save(fig, "fig_ablation.png")


def fig_sensitivity():
    s = json.loads((DATA / "sensitivity.json").read_text())
    txs = sorted({p["transaction_cost_bps"] for p in s})
    caps = sorted({p["max_position_weight"] for p in s})
    grid = [[next(p["cumulative_return"] * 100 for p in s if p["transaction_cost_bps"] == t and p["max_position_weight"] == c) for t in txs] for c in caps]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    im = ax.imshow(grid, cmap="YlGn", aspect="auto")
    ax.set_xticks(range(len(txs)))
    ax.set_xticklabels([f"{t:g} bps" for t in txs])
    ax.set_yticks(range(len(caps)))
    ax.set_yticklabels([f"{c:.0%}" for c in caps])
    ax.set_xlabel("Transaction cost")
    ax.set_ylabel("Max position cap")
    for i in range(len(caps)):
        for j in range(len(txs)):
            ax.text(j, i, f"{grid[i][j]:.2f}%", ha="center", va="center", fontsize=8)
    ax.set_title("Figure: Sensitivity grid - cumulative return (SYNTHETIC demo)", fontweight="bold", fontsize=10)
    fig.colorbar(im, ax=ax)
    save(fig, "fig_sensitivity.png")


def fig_allocation():
    d = json.loads((DATA / "debate_rows.json").read_text())
    rp = json.loads((DATA / "risk_panel.json").read_text())
    labels = [r["symbol"] for r in d] + ["CASH_RESERVE"]
    vals = [r["target_weight"] for r in d] + [rp["cash_weight"]]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.6))
    a1.pie(vals, labels=labels, autopct="%1.1f%%", colors=[EMERALD, INDIGO, AMBER, SLATE], wedgeprops=dict(width=0.45, edgecolor="white"))
    a1.set_title("Target allocation incl. cash", fontweight="bold", fontsize=10)
    x = range(len(d))
    a2.bar([i - 0.2 for i in x], [r["composite_conviction"] for r in d], 0.4, label="Composite conviction", color=EMERALD)
    a2.bar([i + 0.2 for i in x], [r["disagreement_score"] for r in d], 0.4, label="Disagreement score", color=AMBER)
    a2.set_xticks(list(x))
    a2.set_xticklabels([r["symbol"] for r in d])
    a2.legend()
    a2.set_title("Conviction vs disagreement", fontweight="bold", fontsize=10)
    fig.suptitle("Figure: Offline demo decision cycle (SYNTHETIC fixtures)", fontweight="bold")
    for sp in ("top", "right"):
        a2.spines[sp].set_visible(False)
    save(fig, "fig_allocation.png")


def fig_risk_formulas():
    import numpy as np

    rng = np.random.default_rng(7)
    r = rng.normal(0.0004, 0.011, 2000)
    var = -np.percentile(r, 5)
    cvar = -r[r <= np.percentile(r, 5)].mean()
    fig, ax = plt.subplots(figsize=(9, 4.2))
    ax.hist(r * 100, bins=60, color=SLATE, alpha=0.8)
    ax.axvline(-var * 100, color=AMBER, lw=2, label=f"VaR 95% = {var*100:.2f}%")
    ax.axvline(-cvar * 100, color=RED, lw=2, label=f"CVaR 95% = {cvar*100:.2f}%")
    ax.set_xlabel("Daily return (%)")
    ax.set_ylabel("Frequency")
    ax.set_title("Figure: Illustration of VaR and CVaR (random numbers generated for illustration only, seed=7)", fontweight="bold", fontsize=9.5)
    ax.legend()
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    save(fig, "fig_var_illustration.png")


def fig_usecase():
    fig, ax = canvas(11, 6.6)
    title(ax, "Figure: Use-Case Diagram")
    box(ax, 28, 6, 46, 82, "", "white", INK, lw=1.4, style="square,pad=0.3")
    ax.text(51, 85, "FinAgent System", ha="center", fontweight="bold")
    ucs = ["Configure limits & agents", "Run decision cycle", "Inspect agent debate", "View risk gate verdict", "Compare my position vs price (What-If)", "Export thesis experiments", "Query API (/health, /portfolio)"]
    ubs = []
    for i, u in enumerate(ucs):
        b = box(ax, 33, 76 - i * 10.5, 36, 7, u, PALE["green"], EMERALD, fs=8, style="round,pad=0.3,rounding_size=3.5")
        ubs.append(b)
    for t_, y, tgt in [("Analyst /\nStudent", 62, [0, 1, 2, 3, 4, 5]), ("Developer /\nAPI client", 20, [6]), ("Evaluator /\nProfessor", 40, [2, 3, 5])]:
        a = box(ax, 3, y, 15, 9, t_, PALE["indigo"], INDIGO, fs=8, bold=True)
        for k in tgt:
            arrow(ax, mid(a, "r"), mid(ubs[k], "l"), "", SLATE)
    ext = box(ax, 84, 55, 14, 12, "Public data +\nLLM APIs\n(external)", PALE["slate"], SLATE, fs=8)
    arrow(ax, mid(ubs[1], "r"), mid(ext, "l"), "", SLATE, ls="--")
    save(fig, "fig_usecase.png")


def fig_repo():
    fig, ax = canvas(10, 6.5)
    title(ax, "Figure: Repository / Module Structure")
    mods = [
        ("core/", "config, logging", SLATE, 3, 72), ("api/", "FastAPI app + routes", INDIGO, 36, 72),
        ("agents/", "4 analysts, PM, orchestrator, LLM", EMERALD, 69, 72),
        ("data/", "providers, SEC, FRED, cache, validators", AMBER, 3, 48),
        ("risk/", "gate: VaR / CVaR / DD / limits", RED, 36, 48),
        ("portfolio/", "engine, backtester, persistence, position_compare", TEAL, 69, 48),
        ("experiments/", "walk-forward, ablation, sensitivity, exporter", INDIGO, 3, 24),
        ("dashboard/", "app, theme, live_feed, view_models", INDIGO, 36, 24),
        ("tests/ + scripts/", "98 pytest tests, thesis CLI", SLATE, 69, 24),
    ]
    for n, d, c, x, y in mods:
        box(ax, x, y, 28, 17, f"{n}\n{d}", "white", c, bold=False, fs=8.5)
    save(fig, "fig_repo.png")


if __name__ == "__main__":
    for fn in (fig_architecture, fig_workflow, fig_sdlc, fig_dfd, fig_temporal, fig_riskgate, fig_classes, fig_er,
               fig_sequence, fig_deployment, fig_timeline, fig_tests, fig_llm, fig_equity, fig_ablation,
               fig_sensitivity, fig_allocation, fig_risk_formulas, fig_usecase, fig_repo):
        fn()
        print("ok", fn.__name__)
