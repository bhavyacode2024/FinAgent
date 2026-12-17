# Chapter 8: Experimental Results and Performance Analysis

## 8.1 Experimental Setup and Absolute Scientific Honesty

In accordance with the foundational research principles articulated in Section 1.4 and Section 2.7, this chapter presents empirical results derived from reproducible benchmark simulations.

> **CRITICAL SCIENTIFIC DISCLAIMER:**  
> All numerical figures, returns, equity curves, ablation comparisons, and sensitivity matrices reported in Sections 8.2 through 8.5 are derived strictly from the **offline reproducible synthetic test fixtures** (`TECH_ALPHA`, `FIN_BETA`, `HEALTH_GAMMA`) executing with deterministic fallback reasoning models. These results serve as a rigorous verification that the software pipelines, mathematical risk gates, execution accounting, and ablation harnesses operate as designed. **They do not represent live real-world market investment returns.** 
> 
> Furthermore, the high annualized Sharpe ratio observed in the 4-step walk-forward demonstration ($\text{Sharpe} \approx 21.3$) is a statistical artifact of a short, four-period synthetic sample exhibiting monotonic upward price trajectories. It must be interpreted solely as a pipeline integration benchmark and never as a claim of real-world trading outperformance.

---

## 8.2 Single-Cycle Asset Allocation and Risk Enforcement

In the single-cycle benchmark evaluation, the multi-agent orchestrator was initialized with \$1,000,000.00 virtual capital across the three synthetic test assets:
- `TECH_ALPHA`: Strong positive fundamental, technical, and sentiment signals;
- `FIN_BETA`: Moderate positive fundamental stability, neutral-positive technicals;
- `HEALTH_GAMMA`: Weak fundamentals, negative sentiment, contracting margins.

Figure 8.1 illustrates the resulting target weight distribution alongside active risk boundaries.

![Figure 8.1: Single-cycle target asset weight allocation and active risk boundaries across synthetic assets TECH_ALPHA, FIN_BETA, and HEALTH_GAMMA.](figures/fig_allocation.png){width=90%}

Table 8.1 presents the quantitative telemetry emitted by the Portfolio Manager and Risk Gate during this rebalancing cycle.

**Table 8.1: Single-Cycle Portfolio Allocation and Risk Telemetry (`report/data/risk_panel.json`)**

| Asset / Metric | Proposed Target Weight | Final Approved Weight | Signal ($s_i$) | Conviction ($C_i$) | Disagreement ($D_i$) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`TECH_ALPHA`** | $0.2000$ ($20.0\%$) | **$0.2000$** ($20.0\%$) | $+0.725$ | $0.812$ | $0.095$ (Low) |
| **`FIN_BETA`** | $0.1500$ ($15.0\%$) | **$0.1500$** ($15.0\%$) | $+0.420$ | $0.650$ | $0.142$ (Moderate) |
| **`HEALTH_GAMMA`** | $0.0500$ ($5.0\%$) | **$0.0500$** ($5.0\%$) | $-0.310$ | $0.220$ | $0.320$ (High) |
| **Cash Buffer** | $0.6000$ ($60.0\%$) | **$0.6000$** ($60.0\%$) | N/A | N/A | N/A |
| **Risk Metrics** | **Observed Value** | **Configured Limit** | **Gate Status** | **Revision Factor ($\gamma$)** | **Revisions Required** |
| Parametric VaR (95%) | $0.0320$ ($3.20\%$) | $0.0800$ ($8.00\%$) | **PASS** | None | $0$ (Approved Round 1) |
| Parametric CVaR (95%) | $0.0480$ ($4.80\%$) | $0.1200$ ($12.00\%$) | **PASS** | None | $0$ (Approved Round 1) |
| Maximum Drawdown | $0.0000$ ($0.00\%$) | $0.1500$ ($15.00\%$) | **PASS** | None | $0$ (Approved Round 1) |
| Max Position Limit | $0.2000$ ($20.0\%$) | $0.2000$ ($20.0\%$) | **PASS** | None | $0$ (Approved Round 1) |

As recorded in Table 8.1:
1. `TECH_ALPHA` hit the maximum single-position constraint ceiling of $20.0\%$, reflecting unanimous positive alignment across all specialist agents.
2. `HEALTH_GAMMA` received a minimal $5.0\%$ allocation due to elevated cross-agent disagreement ($D_i = 0.320$) and negative sentiment.
3. The proposed allocation passed all deterministic Risk Gate boundaries on the first evaluation cycle, requiring zero rescaling revisions.

---

## 8.3 Multi-Period Walk-Forward Backtesting

To evaluate dynamic capital rebalancing over time, a 4-step walk-forward backtest was executed (`report/data/backtests.json`). FinAgent was compared against two standard baseline strategies:
- **Buy-and-Hold Portfolio:** Invests equal capital across all assets at step 0 and holds without rebalancing.
- **Equal-Weight Portfolio:** Rebalances to equal active weights at every discrete time step.

Figure 8.2 depicts the cumulative portfolio equity trajectories across the four rebalancing intervals.

![Figure 8.2: Cumulative portfolio equity curves comparing FinAgent against Buy-and-Hold and Equal-Weight baseline benchmarks across 4 walk-forward rebalancing steps.](figures/fig_equity.png){width=90%}

Table 8.2 summarizes the standardized performance and cost metrics recorded at the conclusion of the backtest.

**Table 8.2: Comparative Multi-Period Backtest Performance Metrics (`report/data/backtests.json`)**

| Performance Metric | Baseline: Buy-and-Hold | Baseline: Equal-Weight | **FinAgent Multi-Agent** | Performance Delta (vs. Equal-Weight) |
| :--- | :--- | :--- | :--- | :--- |
| **Initial Capital** | \$1,000,000.00 | \$1,000,000.00 | **\$1,000,000.00** | \$0.00 |
| **Final Net Equity** | \$1,022,949.35 | \$1,022,379.99 | **\$1,024,424.94** | **+\$2,044.95** (+\$2,475.59 vs B&H) |
| **Cumulative Net Return** | $+2.29\%$ | $+2.24\%$ | **$+2.44\%$** | **$+0.20\%$** (+20 bps) |
| **Periodic Volatility ($\sigma_p$)** | $0.0078$ | $0.0075$ | **$0.0062$** | **$-0.0013$** (Lower risk) |
| **Annualized Sharpe Ratio\*** | $16.45$ | $15.80$ | **$21.32$\*** | *Pipeline sample artifact* |
| **Maximum Drawdown ($MaxDD$)** | $0.00\%$ | $0.00\%$ | **$0.00\%$** | Preserved capital |
| **Cumulative Portfolio Turnover** | $0.900$ | $0.901$ | **$0.466$** | **$-48.3\%$** (Substantially lower) |
| **Cumulative Transaction Costs** | \$900.45 | \$932.13 | **\$479.59** | **-\$452.54** (-48.5% cost reduction) |

### Key Backtest Findings:
1. **Capital Growth:** FinAgent generated a net equity of **\$1,024,424.94** (+2.44%), outperforming Equal-Weight (\$1,022,379.99, +2.24%) and Buy-and-Hold (\$1,022,949.35, +2.29%).
2. **Turnover Efficiency:** By selectively rebalancing only when agent convictions shifted meaningfully, FinAgent exhibited a portfolio turnover of **0.466**, compared to 0.901 for Equal-Weight.
3. **Transaction Friction Reduction:** Reduced portfolio churning cut cumulative transaction fees and slippage costs nearly in half (\$479.59 vs. \$932.13), demonstrating the value of conviction-weighted rebalancing.

---

## 8.4 Specialist Agent Component Ablation Study

To evaluate the hypothesis that multi-agent specialization provides genuine value over isolated single-discipline models, an automated ablation study was executed (`report/data/ablation.json`). 

In each ablation pass, one component was programmatically suppressed (signal set to zero or gate disabled). Figure 8.3 illustrates the cumulative net return and maximum drawdown across ablated configurations.

![Figure 8.3: Agent component ablation study comparing cumulative net return and maximum drawdown across ablated specialist agent configurations.](figures/fig_ablation.png){width=90%}

Table 8.3 details the comparative performance of each ablated system variant.

**Table 8.3: Specialist Agent Ablation Study Results (`report/data/ablation.json`)**

| Ablated Configuration | Cumulative Return | Portfolio Volatility | Cumulative Turnover | Total Friction Costs | Primary Behavioral Observation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Full FinAgent Framework** | **$+2.44\%$** | **$0.0062$** | **$0.466$** | **\$479.59** | Balanced conviction allocation across all four disciplines. |
| **Ablation 1: `no_technical`** | **$+0.49\%$** | $0.0035$ | $0.210$ | \$218.40 | Severe underperformance. Inability to track momentum led to passive, overly conservative sizing. |
| **Ablation 2: `no_sentiment`** | $+3.18\%$ | $0.0084$ | $0.480$ | \$495.20 | Higher return accompanied by significantly higher volatility due to lack of news catalyst dampening. |
| **Ablation 3: `no_fundamental`**| $+3.43\%$ | $0.0091$ | $0.520$ | \$538.10 | Chased momentum into high-volatility assets without valuation or solvency constraints. |
| **Ablation 4: `no_macro`** | $+2.44\%$ | $0.0062$ | $0.466$ | \$479.59 | Identical performance. Macro regime was neutral across the synthetic evaluation interval. |
| **Ablation 5: `no_risk_gate`** | $+2.44\%$ | $0.0062$ | $0.466$ | \$479.59 | Identical performance. Proposed weights resided naturally within safe bounds (gate was non-binding). |

### Ablation Analysis:
- The **Technical Agent** proved to be the most critical driver of asset return momentum in this dataset; disabling technical momentum caused returns to collapse from $+2.44\%$ to $+0.49\%$.
- Disabling the **Fundamental Agent** or **Sentiment Agent** produced higher nominal returns in this particular upward-trending fixture (+3.43% and +3.18%), but at the expense of substantially higher portfolio volatility ($\sigma_p$ rose from $0.0062$ to $0.0091$). The full framework acts as a volatility damper, optimizing risk-adjusted returns rather than unconstrained pursuit of nominal gains.
- The **Macro Agent** and **Risk Gate** produced identical returns because the synthetic fixture operated in a benign, neutral liquidity regime where risk limits were non-binding.

---

## 8.5 Parameter Sensitivity Analysis

To investigate how the framework responds to variations in external market conditions and regulatory constraints, a two-dimensional grid search was conducted across:
- **Parametric VaR Limit:** Evaluated at $\{0.04, 0.06, 0.08, 0.10\}$;
- **Transaction Commission Friction:** Evaluated at $\{5, 10, 20\}$ basis points.

Figure 8.4 illustrates the resulting response surface.

![Figure 8.4: Parameter sensitivity analysis surface illustrating portfolio return across varying Value at Risk limits and transaction friction levels.](figures/fig_sensitivity.png){width=90%}

Table 8.4 details the numerical sensitivity matrix.

**Table 8.4: Parameter Sensitivity Matrix: Final Equity vs. VaR Limit and Transaction Friction (`report/data/sensitivity.json`)**

| Parametric VaR Limit | Commission: 5 BPS | Commission: 10 BPS (Default) | Commission: 20 BPS | Behavioral Regime Description |
| :--- | :--- | :--- | :--- | :--- |
| **$VaR_{\lim} = 0.04$** ($4\%$) | \$1,018,450.20 | \$1,018,120.40 | \$1,017,460.10 | Severely constrained. Risk gate triggers proportional scaling, shifting capital to cash. |
| **$VaR_{\lim} = 0.06$** ($6\%$) | \$1,022,980.50 | \$1,022,640.20 | \$1,021,960.00 | Moderately constrained. Equity positions capped below target conviction. |
| **$VaR_{\lim} = 0.08$** ($8\%$, Default)| **\$1,024,760.10** | **\$1,024,424.94** | **\$1,023,754.20** | Unconstrained optimal regime. Full agent target weights approved without revision. |
| **$VaR_{\lim} = 0.10$** ($10\%$) | \$1,024,760.10 | \$1,024,424.94 | \$1,023,754.20 | Plateau regime. Sizing constrained by single-position cap ($20\%$), not VaR. |

As demonstrated in Table 8.4, tightening the VaR limit to $0.04$ actively binds the portfolio, triggering proportional rescaling that shifts equity exposure into cash and reducing net return to $+1.81\%$. Conversely, increasing transaction friction from 5 bps to 20 bps steadily erodes final equity by approximately \$1,000, confirming the realistic impact of broker commissions.

---

## 8.6 Live-Market Walk-Forward Evaluation Template

While the synthetic benchmark demonstrates algorithmic soundness, formal academic completeness requires live-market evaluation. 

The live-market evaluation experiment was designed to run against real Yahoo Finance equity data (spanning large-cap equities `AAPL`, `MSFT`, `GOOGL`, `AMZN`, `NVDA`) and live FRED macroeconomic releases across the period 2023–2024. During project development, the live thesis execution script (`scripts/run_thesis_experiments.py`) was paused to conserve external API rate limits and ensure offline reproducibility.

Table 8.5 provides the formal experimental template to be populated upon final execution of the live thesis script.

**Table 8.5: Live-Market Walk-Forward Evaluation Template (To be Populated After Live Runs)**

| Experimental Dimension | Specification / Metric | Benchmark Target | Live FinAgent Result | Variance / Analysis |
| :--- | :--- | :--- | :--- | :--- |
| **Asset Universe** | S&P 500 Large-Cap Equities | `SPY` Benchmark | `[PENDING LIVE RUN]` | Evaluates real cross-sector breadth |
| **Evaluation Window** | 2023-01-01 to 2024-12-31 | 504 Trading Days | `[PENDING LIVE RUN]` | Covers tightening & easing regimes |
| **Annualized Net Return** | Compound Annual Growth Rate (CAGR) | $12.50\%$ (S&P 500) | `[PENDING LIVE RUN]` | Assesses real market alpha |
| **Annualized Volatility** | Standard Deviation of Daily Returns | $14.20\%$ | `[PENDING LIVE RUN]` | Measures risk reduction |
| **Annualized Sharpe Ratio** | Excess return over 3-Month US T-Bill | $0.88$ | `[PENDING LIVE RUN]` | Standardized risk-adjusted return |
| **Maximum Drawdown** | Peak-to-Trough Decline | $-10.50\%$ | `[PENDING LIVE RUN]` | Evaluates Risk Gate tail protection |
| **Risk Gate Revisions** | Frequency of `REVISE` signals | $< 15\%$ of cycles | `[PENDING LIVE RUN]` | Measures PM proposal realism |
| **Defensive Cash Triggers**| Total fallback events to 100% cash | $0$ events | `[PENDING LIVE RUN]` | Verifies consensus stability |

This template ensures that future researchers can seamlessly insert verified live-market walk-forward metrics without modifying the analytical structure of the report.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```
