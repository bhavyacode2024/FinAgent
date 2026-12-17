# Chapter 6: Implementation: Portfolio Synthesis, Risk Gate, and Engine

## 6.1 Portfolio Manager Agent (`finagent/agents/portfolio_manager.py`)

The **Portfolio Manager (PM)** agent acts as the central synthesis engine of FinAgent. While specialist analyst agents operate in domain isolation, the Portfolio Manager reconciles their differing time horizons, directional biases, and confidence levels into an actionable, coherent target portfolio allocation $w_t$.

### 6.1.1 Cross-Agent Mathematical Synthesis
Let $\mathcal{A} = \{\text{Fundamental}, \text{Technical}, \text{Sentiment}, \text{Macro}\}$ denote the set of four specialist agents. For each asset $i \in \{1, \dots, N\}$ in the investment universe, agent $a \in \mathcal{A}$ outputs a signal $s_{i,a} \in [-1.0, 1.0]$ and a confidence score $c_{i,a} \in [0.0, 1.0]$.

The Portfolio Manager computes two quantitative cross-agent metrics:

1. **Weighted Asset Conviction Score ($C_i$):**
$$C_i = \frac{\sum_{a \in \mathcal{A}} c_{i,a} \cdot s_{i,a}}{\sum_{a \in \mathcal{A}} c_{i,a}} \in [-1.0, 1.0]$$
The conviction score reflects the confidence-weighted average sentiment across all analysts.

2. **Cross-Agent Disagreement Index ($D_i$):**
$$D_i = \sqrt{\frac{1}{|\mathcal{A}|} \sum_{a \in \mathcal{A}} (s_{i,a} - \bar{s}_i)^2}, \quad \bar{s}_i = \frac{1}{|\mathcal{A}|} \sum_{a \in \mathcal{A}} s_{i,a}$$
The disagreement index measures the dispersion of opinion among analysts. High disagreement indicates conflicting signals (e.g., strong fundamental valuation accompanied by severe technical momentum breakdown), prompting the PM to scale back capital allocation.

### 6.1.2 Target Weight Formulation
Target asset weights $w_t^{\text{proposed}}$ are computed subject to structural portfolio constraints:
$$\sum_{i=1}^N |w_i| \le 1.0 - w_{\text{cash\_min}}, \quad w_i \ge 0 \quad (\text{long-only}), \quad w_i \le w_{\text{max\_pos}}$$
where $w_{\text{cash\_min}}$ defaults to $0.05$ ($5\%$ minimum cash buffer) and $w_{\text{max\_pos}}$ defaults to $0.20$ ($20\%$ single-asset limit).

The raw proposed weight for asset $i$ is formulated as:
$$\tilde{w}_i = \max\left(0, \; C_i \cdot (1 - \lambda_{\text{disagree}} D_i)\right)$$
If $\sum \tilde{w}_i > (1 - w_{\text{cash\_min}})$, the weights are normalized proportionally:
$$w_i = (1 - w_{\text{cash\_min}}) \cdot \frac{\tilde{w}_i}{\sum_{j=1}^N \tilde{w}_j}$$

### 6.1.3 Prompt Structure and LLM Debate Synthesis
The Portfolio Manager invokes the LLM using a structured prompt containing all specialist reports, metrics, and disagreement indices. The LLM produces a comprehensive debate summary explaining how conflicting views were resolved, outputting a structured `PortfolioManagerProposal`. If the LLM is unconfigured or unavailable, the deterministic heuristic described above generates compliant weights directly.

---

## 6.2 The Deterministic Risk Gate (`finagent/risk/gate.py`)

A fundamental innovation of FinAgent is the **Deterministic Risk Gate**. In conventional generative AI trading frameworks, the LLM has ultimate authority over order generation. If the model hallucinates or fails to respect prompt-based risk instructions, reckless orders are dispatched to the market.

FinAgent eliminates this vulnerability: **the Portfolio Manager's proposed weights $w_t^{\text{proposed}}$ are treated as untrusted proposals**. The Risk Gate is implemented in pure, deterministic Python with zero LLM override authority.

Figure 6.1 illustrates the closed-loop architecture and decision flow of the Risk Gate.

![Figure 6.1: Closed-loop architecture and decision flow of the Deterministic Risk Gate, detailing VaR/CVaR bounds, violation diagnostics, and proportional weight rescaling feedback.](figures/fig_riskgate.png){width=90%}

### 6.2.1 Mathematical Formulation of Risk Bounds
The Risk Gate evaluates proposed weights $w$ against historical asset return covariance $\Sigma \in \mathbb{R}^{N \times N}$ and expected returns $\mu \in \mathbb{R}^N$:

1. **Portfolio Volatility ($\sigma_p$):**
$$\sigma_p = \sqrt{w^T \Sigma w}$$
2. **Parametric Value at Risk ($VaR_{0.95}$):**
$$VaR_{0.95} = - (\mu_p \Delta t + z_{0.95} \sigma_p \sqrt{\Delta t})$$
For daily returns ($\Delta t = 1, \mu_p \approx 0, z_{0.95} = -1.64485$):
$$VaR_{0.95} = 1.64485 \cdot \sigma_p$$
3. **Parametric Conditional Value at Risk ($CVaR_{0.95}$):**
$$CVaR_{0.95} = \mu_p + \sigma_p \frac{\phi(z_{0.95})}{0.05} \approx 2.0627 \cdot \sigma_p$$
4. **Current Portfolio Drawdown ($DD_t$):**
$$DD_t = \frac{\max_{s \le t} NAV_s - NAV_t}{\max_{s \le t} NAV_s}$$
5. **Concentration Constraints:**
$$\max_{i} w_i \le \text{MAX\_POSITION\_WEIGHT} \quad (0.20)$$
$$w_{\text{cash}} = 1.0 - \sum_{i=1}^N w_i \ge \text{MIN\_CASH\_WEIGHT} \quad (0.05)$$

### 6.2.2 Proportional Rescaling Formula
If any risk metric breaches its configured ceiling, the Risk Gate sets `decision = "REVISE"` and computes an analytical rescaling factor $\gamma$:

$$\gamma = \text{clip}\left( \min\left( 0.70, \; 0.90 \frac{VaR_{\text{limit}}}{VaR_p}, \; 0.90 \frac{CVaR_{\text{limit}}}{CVaR_p}, \; 0.85 \frac{DD_{\text{limit}}}{DD_t} \right), \; 0.10, \; 0.85 \right)$$

The rescaling factor $\gamma \in [0.10, 0.85]$ provides actionable mathematical feedback. In the subsequent revision cycle, the Portfolio Manager scales active equity exposures by $\gamma$, transferring the released capital directly into risk-free cash.

### 6.2.3 Iterative Revision Loop and Cash Fallback
The orchestrator permits up to three revision iterations (`max_revisions = 3`). If after three debate rounds the proposed portfolio still violates risk boundaries, the orchestrator invokes `risk_fallback_cash`:
$$w_{\text{cash}} = 1.0, \quad w_i = 0 \quad \forall i$$
This fail-safe guarantees that capital is never exposed to unconstrained market risk.

---

## 6.3 Simulated Paper-Trading Execution Engine (`finagent/portfolio/engine.py`)

Approved target weights are dispatched to the simulated paper-trading engine. Operating completely isolated from live brokerage APIs, the engine manages a virtual fund initialized with \$1,000,000.00 virtual capital.

### 6.3.1 Order Generation and Delta Shares Accounting
Let $V_t$ represent total portfolio net asset value at time $t$, $P_{i,t}$ represent the current market price of asset $i$, and $h_{i,t}$ represent current share holdings. The target dollar value for asset $i$ is:
$$V_{i,t}^{\text{target}} = w_{i,t}^{\text{approved}} \cdot V_t$$
The required delta share quantity $\Delta h_{i,t}$ is computed as:
$$\Delta h_{i,t} = \frac{V_{i,t}^{\text{target}} - h_{i,t} \cdot P_{i,t}}{P_{i,t}}$$
If $\Delta h_{i,t} > 0$, a `BUY` order is issued; if $\Delta h_{i,t} < 0$, a `SELL` order is issued.

### 6.3.2 Execution Friction Modeling: Slippage and Commissions
Real-world market trading is never frictionless. FinAgent incorporates realistic execution friction models configured via `Settings`:

1. **Bid-Ask Slippage Model ($\text{SLIPPAGE\_BPS} = 5$ bps):**
Execution price deviates unfavorably from the mid-market price:
$$P_{i,t}^{\text{exec}} = P_{i,t} \cdot \left( 1 + \text{sign}(\Delta h_{i,t}) \cdot \frac{\text{SLIPPAGE\_BPS}}{10,000} \right)$$
2. **Transaction Commission Model ($\text{TRANSACTION\_FEE\_BPS} = 10$ bps):**
Brokerage fees are deducted proportionally on the executed dollar value:
$$\text{Fee}_{i,t} = |\Delta h_{i,t}| \cdot P_{i,t}^{\text{exec}} \cdot \frac{\text{TRANSACTION\_FEE\_BPS}}{10,000}$$

### 6.3.3 Virtual Ledger Cash Reconciliation
The portfolio cash balance $C_t$ is updated following order execution:
$$C_{t+1} = C_t - \sum_{i=1}^N \left( \Delta h_{i,t} \cdot P_{i,t}^{\text{exec}} + \text{Fee}_{i,t} \right)$$
Updated holdings and cash balances are recorded in an auditable transaction ledger.

---

## 6.4 Multi-Period Walk-Forward Backtester (`finagent/portfolio/backtester.py`)

To evaluate strategy performance across multiple historical or synthetic time horizons, FinAgent implements `WalkForwardBacktester`.

The backtester advances the portfolio across discrete rebalancing intervals:
1. Filters information strictly available at step timestamp $t_k$;
2. Executes the full orchestrator cycle (specialist agents, PM synthesis, risk gate);
3. Executes approved rebalancing orders in the paper-trading engine;
4. Marks holdings to market at step $t_{k+1}$ closing prices;
5. Computes standardized performance metrics:
   - **Total Net Return:** $\frac{V_T - V_0}{V_0}$
   - **Sharpe Ratio:** $\frac{\bar{R}_p - R_f}{\sigma_p} \cdot \sqrt{252}$
   - **Maximum Drawdown ($MaxDD$);**
   - **Portfolio Turnover:** $\frac{1}{2} \sum_{i} |\Delta w_{i,t}|$;
   - **Cumulative Transaction Friction:** $\sum (\text{Fees} + \text{Slippage})$.

### Baseline Benchmark Models
The backtester executes two classical baseline strategies across identical price trajectories:
- **Buy-and-Hold Portfolio:** Capital allocated equally across the asset universe at $t_0$ and held without subsequent rebalancing.
- **Equal-Weight Rebalanced Portfolio:** Capital rebalanced to equal asset weights ($\frac{1 - w_{\text{cash}}}{N}$) at every time step.

---

## 6.5 Agent Component Ablation Framework

To rigorously evaluate the individual marginal utility of each specialist agent, FinAgent provides an automated **Ablation Lab** (`run_ablation_study` in `finagent/portfolio/backtester.py`).

The ablation engine executes the identical walk-forward backtest while systematically disabling individual components:
- `no_fundamental`: Fundamental agent signal forced to $0.0$;
- `no_technical`: Technical agent signal forced to $0.0$;
- `no_sentiment`: Sentiment agent signal forced to $0.0$;
- `no_macro`: Macro agent regime overlay disabled;
- `no_risk_gate`: Risk gate bypasses all checks, approving PM weights unconditionally.

By comparing equity curves, drawdowns, and turnovers across ablated configurations, researchers can empirically isolate each agent's contribution to portfolio returns and risk reduction.

---

## 6.6 Streamlit Glassy Dashboard V2 Architecture

The user interface of FinAgent is built using Streamlit 1.65, Plotly 7.1, and custom CSS styling, termed **"Glassy Dashboard V2"**.

### 6.6.1 Visual Aesthetics and Design System
The dashboard employs modern glassmorphism principles:
- **Frosted Translucent Cards:** Backdrops styled with `backdrop-filter: blur(12px)` and subtle semi-transparent borders (`rgba(255, 255, 255, 0.15)`);
- **Color Palette:** Professional emerald teal accents (`#10b981`), deep midnight charcoal backgrounds (`#0f172a`), crisp white typography (`#f8fafc`), and muted slate subtitles;
- **Typography:** Rendered using the clean, modern *Plus Jakarta Sans* typeface;
- **Accessibility:** CSS animations include `@media (prefers-reduced-motion: reduce)` media queries to ensure smooth rendering on all hardware.

### 6.6.2 Six Interactive Workspace Tabs
The dashboard organizes complex financial data into six structured tabs:

1. **Tab 1: Portfolio & Risk Gate:** Real-time Net Asset Value, daily return badges, Cash vs. Equity donut breakdown, historical NAV equity curves, and Risk Gate telemetry (VaR, CVaR, Drawdown gauges with color-coded warning thresholds).
2. **Tab 2: Agent Debate & Disagreements:** Cross-agent signal alignment matrices, conviction scores, Disagreement Index gauges, and expandable synthesis debate transcripts.
3. **Tab 3: Specialist Agent Reports:** Detailed diagnostic cards for Fundamental, Technical, Sentiment, and Macro analysts, displaying raw indicators, FinBERT polarity charts, and filing citation excerpts.
4. **Tab 4: Order Blotter & Graph Trace:** Executed order ledger (action, shares, price, commission, slippage), cash reconciliation logs, and interactive state machine graph trace diagrams.
5. **Tab 5: Walk-Forward & Ablation Lab:** Multi-step backtest simulation controls, comparative benchmark charts (FinAgent vs. Buy-and-Hold vs. Equal-Weight), and ablation bar charts.
6. **Tab 6: My Investment vs Live Price:** Interactive position comparison and What-If scenario simulator allowing users to input personalized stock holdings and simulate instant liquidation outcomes against live market prices.

### 6.6.3 Global Sidebar and Plain-English Executive Summary
The sidebar provides persistent controls:
- **Data Source Toggle:** Switch between *Offline Synthetic Demo* and *Live Yahoo Finance*;
- **Ticker Universe Selector:** Custom stock symbols (e.g., `AAPL, MSFT, NVDA`);
- **Currency Toggle:** Instant conversion between USD (\$) and INR (₹) using live FX rates;
- **Risk & Friction Sliders:** Interactive adjustment of VaR limits, position limits, slippage BPS, and commission fees.

At the header of the dashboard, a generated **Plain-English Executive Summary** translates quantitative metrics into accessible prose for non-technical stakeholders.

---

## 6.7 FastAPI REST Service Layer (`finagent/api/`)

In addition to the interactive dashboard, FinAgent exposes a high-performance RESTful microservice API implemented in FastAPI, enabling programmatic integration with external systems.

**Listing 6.1: FastAPI Route Definitions (`finagent/api/routes/portfolio.py`)**
```python
from fastapi import APIRouter, Depends, HTTPException
from finagent.agents.orchestrator import FinAgentOrchestrator
from finagent.portfolio.models import PortfolioStateResponse

router = APIRouter(prefix="/portfolio", tags=["portfolio"])

@router.get("/state", response_model=PortfolioStateResponse)
async def get_portfolio_state(orchestrator: FinAgentOrchestrator = Depends()):
    """Return the current virtual portfolio state, holdings, and risk metrics."""
    return orchestrator.get_current_state()

@router.post("/refresh", response_model=PortfolioStateResponse)
async def refresh_portfolio_cycle(orchestrator: FinAgentOrchestrator = Depends()):
    """Trigger an end-to-end multi-agent research and rebalancing cycle."""
    return orchestrator.run_cycle()
```

The FastAPI service provides:
- **`GET /health`:** Health check endpoint verifying database connectivity, LLM provider availability, and memory usage;
- **`GET /portfolio/state`:** Returns complete JSON portfolio state, current holdings, cash reserves, and active risk metrics;
- **`POST /portfolio/refresh`:** Triggers an on-demand multi-agent research and paper-trading cycle;
- **Interactive Swagger Documentation:** Auto-generated interactive API explorer available at `/docs`.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```
