# Chapter 12: Appendices

## Appendix A: System Installation, Virtual Environment, and Troubleshooting Guide

### A.1 Hardware and Operating System Prerequisites
FinAgent is engineered to run on standard commodity desktop and laptop hardware across POSIX-compliant operating systems (macOS, Ubuntu/Debian Linux) and Microsoft Windows (via WSL2).
- **Processor:** x86_64 or Apple Silicon (ARM64) multi-core processor (4 cores minimum recommended);
- **System Memory:** 8 GB RAM minimum (16 GB recommended for running local FinBERT transformer models);
- **Disk Storage:** 2 GB available storage space for repository, virtual environment, and cached historical data;
- **Python Runtime:** Python 3.12.0 or higher.

### A.2 Step-by-Step Installation Procedure

1. **Clone the Repository:**
```bash
git clone https://github.com/srm-finagent/finagent-live.git
cd finagent-live
```

2. **Initialize Python 3.12 Virtual Environment:**
```bash
python3.12 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

3. **Upgrade Core Packaging Tools:**
```bash
pip install --upgrade pip setuptools wheel
```

4. **Install Base Production and Testing Dependencies:**
```bash
pip install -r requirements.txt
```

5. **Configure Environment Variables:**
Copy the template configuration file and configure API keys:
```bash
cp .env.example .env
```
Edit `.env` using any text editor:
```ini
# Core Execution Parameters
INITIAL_VIRTUAL_CAPITAL=1000000.0
TRANSACTION_FEE_BPS=10.0
SLIPPAGE_BPS=5.0

# LLM Provider Configuration
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash

# Optional External API Keys
FRED_API_KEY=your_fred_api_key_here
PORTFOLIO_STORE_BACKEND=auto
```

6. **Verify Installation via Offline Pytest Suite:**
```bash
pytest tests/ -v
```
All 98 tests should execute and pass with exit code `0` in under 15 seconds.

7. **Launch the Streamlit Glassy Dashboard:**
```bash
streamlit run finagent/dashboard/app.py
```
Open a browser and navigate to `http://localhost:8501`.

8. **Launch the FastAPI Microservice (Optional):**
```bash
uvicorn finagent.api.main:app --host 0.0.0.0 --port 8000 --reload
```
Interactive Swagger documentation will be available at `http://localhost:8000/docs`.

### A.3 Common Troubleshooting Scenarios

**Table 12.1: Operational Troubleshooting Diagnostic Guide**

| Symptom / Error Message | Probable Root Cause | Verified Remediation Step |
| :--- | :--- | :--- |
| `AttributeError: Settings has no PORTFOLIO_STORE_BACKEND` | Stale configuration file or outdated package install. | Ensure `finagent/core/config.py` contains `PORTFOLIO_STORE_BACKEND` attribute; reinstall package in editable mode: `pip install -e .`. |
| `HTTP 404: Model not found` when using Gemini | Using deprecated model identifier on OpenAI-compatible endpoint. | Verify `GEMINI_MODEL=gemini-2.5-flash` in `.env`. Ensure endpoint is `https://generativelanguage.googleapis.com/v1beta/openai`. |
| Streamlit page blank or white card on white background | Browser cached older CSS stylesheet. | Perform hard browser refresh (`Ctrl+Shift+R` or `Cmd+Shift+R`); verify dark theme CSS classes in `finagent/dashboard/styles.py`. |
| `yfinance` rate limit or network timeout | Live Yahoo Finance server throttling requests. | Switch sidebar data toggle from "Live Yahoo" to "Offline Demo"; or wait 60 seconds for rate limit window to expire. |
| Pytest fails with external network errors | Unit tests picking up live `.env` keys. | Ensure tests initialize settings with `Settings(_env_file=None)` to enforce offline mock isolation. |

---

## Appendix B: Complete Configuration Reference

All system runtime parameters are controlled through the Pydantic `Settings` model defined in `finagent/core/config.py`. Table 12.2 provides the complete configuration schema.

**Table 12.2: Complete FinAgent System Configuration Schema**

| Setting Field Name | Data Type | Default Value | Valid Range / Constraints | Detailed Functional Description |
| :--- | :--- | :--- | :--- | :--- |
| `INITIAL_VIRTUAL_CAPITAL` | `float` | `1000000.0` | $\ge 1,000.0$ | Initial virtual cash balance allocated to the paper trading fund ledger. |
| `TRANSACTION_FEE_BPS` | `float` | `10.0` | $\ge 0.0$ | Broker commission charged per executed order in basis points ($10\text{ bps} = 0.10\%$). |
| `SLIPPAGE_BPS` | `float` | `5.0` | $\ge 0.0$ | Market impact price slippage penalty applied to executed orders in basis points. |
| `MAX_POSITION_WEIGHT` | `float` | `0.20` | $(0.0, 1.0]$ | Maximum capital percentage allowed in any individual asset ($20.0\%$). |
| `MIN_CASH_WEIGHT` | `float` | `0.05` | $[0.0, 1.0)$ | Mandatory liquidity buffer held in risk-free cash reserves ($5.0\%$). |
| `MAX_DRAWDOWN_LIMIT` | `float` | `0.15` | $(0.0, 1.0]$ | Maximum tolerable portfolio peak-to-trough drawdown threshold ($15.0\%$). |
| `VAR_CONFIDENCE` | `float` | `0.95` | $(0.5, 1.0)$ | Confidence level for parametric Value at Risk and Expected Shortfall calculations ($95\%$). |
| `VAR_LIMIT` | `float` | `0.08` | $> 0.0$ | Maximum allowable daily portfolio Value at Risk ($8.0\%$ of portfolio equity). |
| `CVAR_LIMIT` | `float` | `0.12` | $> 0.0$ | Maximum allowable daily portfolio Conditional Value at Risk ($12.0\%$ of equity). |
| `MAX_REVISIONS` | `int` | `3` | $\ge 1$ | Maximum number of debate and rescaling cycles between PM and Risk Gate. |
| `LLM_PROVIDER` | `str` | `"gemini"` | `gemini`, `openai`, `mock`, `ollama` | Active Large Language Model provider backend. |
| `GEMINI_API_KEY` | `str` | `""` | Valid API Key | Google Cloud API key for Gemini models. |
| `GEMINI_MODEL` | `str` | `"gemini-2.5-flash"`| Model name | Active model identifier for Google Gemini. |
| `FRED_API_KEY` | `str` | `""` | Valid API Key | St. Louis Federal Reserve developer API key for macroeconomic series. |
| `PORTFOLIO_STORE_BACKEND`| `str` | `"auto"` | `auto`, `memory`, `mongodb` | Target persistence storage engine for portfolio states and orders. |
| `MONGODB_URI` | `str` | `"mongodb://localhost:27017"` | Valid URI | Connection string for persistent MongoDB storage. |

---

## Appendix C: REST API Specification

FinAgent exposes an asynchronous REST microservice implemented in FastAPI.

### C.1 Endpoint: `GET /health`
Returns the operational health and connectivity status of the system.
- **Request Parameters:** None
- **Response Model:** `HealthResponse`
- **Sample JSON Response:**
```json
{
  "status": "healthy",
  "version": "1.0.0",
  "llm_provider": "gemini",
  "storage_backend": "memory",
  "active_symbols_tracked": 3,
  "timestamp": "2026-11-14T00:19:25Z"
}
```

### C.2 Endpoint: `GET /portfolio/state`
Returns the current virtual fund valuation, asset allocations, cash balance, and active risk telemetry.
- **Request Parameters:** None
- **Response Model:** `PortfolioStateResponse`
- **Sample JSON Response:**
```json
{
  "net_asset_value": 1024424.94,
  "cash_balance": 614654.96,
  "daily_return": 0.0244,
  "holdings": {
    "TECH_ALPHA": {"shares": 1341.2, "market_price": 152.40, "market_value": 204884.99, "weight": 0.20},
    "FIN_BETA": {"shares": 1812.5, "market_price": 84.70, "market_value": 153663.74, "weight": 0.15},
    "HEALTH_GAMMA": {"shares": 788.1, "market_price": 65.00, "market_value": 51221.25, "weight": 0.05}
  },
  "risk_telemetry": {
    "var_95": 0.032,
    "cvar_95": 0.048,
    "current_drawdown": 0.000,
    "gate_decision": "APPROVE"
  }
}
```

### C.3 Endpoint: `POST /portfolio/refresh`
Triggers an immediate multi-agent research cycle and paper-trading rebalancing.
- **Request Body:** Optional custom ticker list `{"symbols": ["AAPL", "MSFT", "NVDA"]}`
- **Response Status:** `200 OK`
- **Response Payload:** Updated `PortfolioStateResponse`

---

## Appendix D: Streamlit Glassy Dashboard V2 Operating Manual

The Streamlit dashboard provides an intuitive, interactive cockpit for quantitative researchers. This manual guides users through each feature.

```
+-----------------------------------------------------------------------------------------+
|                                FINAGENT GLASSY DASHBOARD V2                             |
+-----------------------------------------------------------------------------------------+
| [TICKER MARQUEE: TECH_ALPHA: $152.40 (+1.8%) | FIN_BETA: $84.70 (+0.4%) | NEWS FEED...] |
+-----------------------------------------------------------------------------------------+
| [SIDEBAR CONTROLS]       | [MAIN ANALYTICAL TABS]                                       |
| - Data Mode: Offline/Live| 1. Portfolio & Risk Gate    4. Order Blotter & Graph Trace   |
| - Tickers: AAPL, MSFT... | 2. Agent Debate & Consensus 5. Walk-Forward Lab & Ablation   |
| - Capital: $1,000,000    | 3. Specialist Agent Reports 6. My Investment vs Live Price  |
| - Currency: [USD] / INR  |--------------------------------------------------------------|
| - VaR Limit Slider       | [ACTIVE TAB CONTENT AREA: FROSTED GLASS BENTO GRID METRICS]  |
| - Friction Fee Sliders   | [PLOTLY CHARTS: EQUITY CURVES, GAUGE METRICS, MATRICES]      |
+-----------------------------------------------------------------------------------------+
```

### D.1 Sidebar Navigation and Configuration
- **Data Source Radio:** Toggle between **"Offline Demo (Synthetic)"** (for instant, reproducible testing) and **"Live Yahoo Finance"** (for live market analysis).
- **Investment Universe Tickers:** Enter comma-separated equity ticker symbols.
- **Base Currency Radio:** Switch display values instantly between USD (\$) and INR (₹). Conversion applies dynamically across all cards and charts using real-time FX rates.
- **Risk Parameter Sliders:** Interactively adjust VaR limits, maximum position weights, and transaction friction parameters.

### D.2 Operating the Six Workspace Tabs

1. **Tab 1: Portfolio & Risk Gate:**
   - Review top bento cards: Net Asset Value, Daily PnL, Total Return percentage badge, and Cash Allocation.
   - Inspect the historical Net Asset Value equity chart.
   - Monitor the Risk Gate Gauge Panel: verify whether current portfolio VaR and CVaR are within configured thresholds.
2. **Tab 2: Agent Debate & Disagreements:**
   - Inspect the Cross-Agent Conviction vs. Disagreement scatter plot.
   - Review the Signal Alignment Matrix showing individual agent directional votes.
   - Expand the "Portfolio Manager Synthesis Transcript" to read the LLM debate rationale.
3. **Tab 3: Specialist Agent Reports:**
   - Select individual agents (Fundamental, Technical, Sentiment, Macro) via sub-tabs.
   - Fundamental: Examine operating margin, FCF conversion, and audited SEC filing citations.
   - Technical: Inspect interactive MACD, RSI, and moving average candlestick overlays.
   - Sentiment: Review FinBERT probability distributions and extracted catalyst headlines.
   - Macro: Check current economic regime classification and rate-of-change statistics.
4. **Tab 4: Order Blotter & Graph Trace:**
   - Inspect the executed orders ledger: symbol, action (BUY/SELL), delta shares, executed price, commission, and slippage penalty.
   - Review cash ledger reconciliation entries.
   - Inspect the interactive state machine graph trace showing node transitions.
5. **Tab 5: Walk-Forward & Ablation Lab:**
   - Click "Run Multi-Step Backtest" to simulate 4-period walk-forward rebalancing.
   - Compare FinAgent equity curve against Buy-and-Hold and Equal-Weight baselines.
   - Inspect the Agent Ablation comparison bar chart to identify performance drivers.
6. **Tab 6: My Investment vs Live Price (What-If Simulator):**
   - Enter your personal stock holding (e.g., 50 shares of `AAPL` purchased at \$180.00).
   - Compare entry price against live market quote, computing instantaneous unrealized PnL.
   - Use the "Simulated Liquidation" slider to model net cash received after applying realistic transaction fees and market slippage.

---

## Appendix E: Complete Module and Function Inventory

Table 12.3 details the complete directory of Python modules, primary classes, and public functions across the FinAgent repository (~16,200 total lines of code).

**Table 12.3: Comprehensive Codebase Module and Function Inventory**

| Subsystem Package | File Path | Primary Classes Implemented | Public Functions / Methods | Functional Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Core** | `finagent/core/config.py` | `Settings` | `model_post_init()` | Pydantic configuration, environment variable loading, default validation. |
| **Core** | `finagent/core/logging.py` | `StructuredLogger` | `setup_logging()`, `get_logger()` | Rotating file and colored console structured logging. |
| **Data** | `finagent/data/market.py` | `YahooMarketDataProvider` | `fetch_ohlcv()`, `validate_bars()`, `get_latest_price()` | Ingests market OHLCV bars via yfinance with thread-pool fetching and caching. |
| **Data** | `finagent/data/sec.py` | `SECEdgarClient`, `InMemoryFilingRetriever` | `fetch_filing()`, `chunk_document()`, `retrieve_relevant_chunks()` | Ingests 10-K/10-Q corporate filings, validates timestamps, provides RAG retrieval. |
| **Data** | `finagent/data/macro.py` | `FREDMacroProvider` | `fetch_series()`, `compute_rate_of_change()` | Ingests FRED interest rate, CPI, GDP, and unemployment series. |
| **Data** | `finagent/data/news.py` | `NewsIngestionProvider` | `fetch_news()`, `deduplicate_headlines()` | Retrieves timestamped financial headlines with deduplication. |
| **Data** | `finagent/data/fixtures.py`| N/A | `get_synthetic_fixture_data()` | Supplies reproducible offline data for `TECH_ALPHA`, `FIN_BETA`, `HEALTH_GAMMA`. |
| **Agents** | `finagent/agents/fundamental.py` | `FundamentalAgent` | `analyze()`, `calculate_ratios()` | Evaluates corporate filings, computes accounting ratios, and generates reports. |
| **Agents** | `finagent/agents/technical.py` | `TechnicalAgent` | `analyze()`, `evaluate_regime()` | Computes momentum indicators and generates technical regime reports. |
| **Agents** | `finagent/agents/technical_indicators.py` | `TechnicalIndicators` | `compute_sma()`, `compute_ema()`, `compute_rsi()`, `compute_macd()`, `compute_volatility()` | Deterministic vector calculation of moving averages, Wilder RSI, MACD, volatility. |
| **Agents** | `finagent/agents/sentiment.py` | `SentimentAgent` | `analyze()`, `aggregate_sentiment()` | Scores news headlines and extracts corporate catalysts. |
| **Agents** | `finagent/agents/sentiment_model.py` | `FinBERTModel`, `DeterministicTestFinBERTModel` | `predict_sentiment_batch()`, `score_headline()` | FinBERT transformer inference with deterministic mock fallback. |
| **Agents** | `finagent/agents/macro.py` | `MacroAgent` | `analyze()`, `classify_regime()` | Classifies macroeconomic monetary and liquidity regimes. |
| **Agents** | `finagent/agents/portfolio_manager.py` | `PortfolioManagerAgent` | `synthesize_reports()`, `formulate_target_weights()` | Reconciles specialist signals, computes conviction and disagreement indices. |
| **Agents** | `finagent/agents/orchestrator.py` | `FinAgentOrchestrator` | `run_cycle()`, `execute_node()`, `handle_revision()` | Stateful state machine orchestrating multi-agent debate and Risk Gate loops. |
| **Agents** | `finagent/agents/llm.py` | `LLMProvider`, `GeminiLLMProvider`, `OpenAICompatibleLLMProvider`, `CallableMockLLMProvider` | `generate_structured()`, `create_llm_provider()` | Unified LLM abstraction interface, JSON schema repair, and mock providers. |
| **Risk** | `finagent/risk/gate.py` | `RiskGate`, `RiskLimits`, `RiskAssessment` | `evaluate()`, `compute_var()`, `compute_cvar()`, `compute_rescaling_factor()` | Deterministic evaluation of VaR, CVaR, Drawdown, and proportional rescaling factor. |
| **Portfolio** | `finagent/portfolio/engine.py` | `PaperTradingEngine` | `execute_order()`, `rebalance_portfolio()`, `reconcile_cash()` | Virtual fund ledger, order delta calculation, slippage, and commission accounting. |
| **Portfolio** | `finagent/portfolio/backtester.py` | `WalkForwardBacktester` | `run_backtest()`, `run_ablation_study()`, `compute_metrics()` | Multi-period walk-forward simulation, benchmark comparisons, and ablation lab. |
| **Portfolio** | `finagent/portfolio/persistence.py` | `PortfolioRepository`, `MemoryPortfolioStore`, `MongoPortfolioStore` | `save_state()`, `load_latest_state()`, `save_order()` | Storage persistence abstraction for portfolio states and orders. |
| **API** | `finagent/api/main.py` | FastAPI Application | `create_app()`, `lifespan()` | Application factory, CORS middleware, and lifespan setup. |
| **API** | `finagent/api/routes/health.py` | APIRouter | `get_health()` | System status and connectivity check endpoint. |
| **API** | `finagent/api/routes/portfolio.py` | APIRouter | `get_state()`, `refresh_cycle()` | RESTful endpoints for querying state and triggering rebalancing cycles. |
| **Dashboard** | `finagent/dashboard/app.py` | Streamlit Application | `main()` | Dashboard entry point, session state initialization, and tab routing. |
| **Dashboard** | `finagent/dashboard/styles.py`| N/A | `load_custom_css()` | Glassmorphic CSS stylesheets, color themes, and responsive layout rules. |

---

## Appendix F: Sample Structured JSON Payloads

The following listings present exact JSON outputs generated during the offline benchmark demonstration (`report/data/`).

### F.1 Executed Orders Ledger (`report/data/orders.json`)
```json
[
  {
    "order_id": "ORD-001",
    "timestamp": "2026-11-14T00:19:25Z",
    "symbol": "TECH_ALPHA",
    "action": "BUY",
    "shares": 1312.336,
    "market_price": 152.40,
    "executed_price": 152.4762,
    "notional_value": 200100.00,
    "commission_fee": 200.10,
    "slippage_cost": 100.05,
    "status": "FILLED"
  },
  {
    "order_id": "ORD-002",
    "timestamp": "2026-11-14T00:19:25Z",
    "symbol": "FIN_BETA",
    "action": "BUY",
    "shares": 1770.956,
    "market_price": 84.70,
    "executed_price": 84.7423,
    "notional_value": 150075.00,
    "commission_fee": 150.08,
    "slippage_cost": 75.04,
    "status": "FILLED"
  },
  {
    "order_id": "ORD-003",
    "timestamp": "2026-11-14T00:19:25Z",
    "symbol": "HEALTH_GAMMA",
    "action": "BUY",
    "shares": 768.869,
    "market_price": 65.00,
    "executed_price": 65.0325,
    "notional_value": 50000.00,
    "commission_fee": 50.00,
    "slippage_cost": 25.00,
    "status": "FILLED"
  }
]
```

### F.2 Multi-Agent Debate and Conviction Telemetry (`report/data/debate_rows.json`)
```json
[
  {
    "symbol": "TECH_ALPHA",
    "fundamental_signal": 0.80,
    "technical_signal": 0.65,
    "sentiment_signal": 0.75,
    "macro_signal": 0.40,
    "composite_conviction": 0.812,
    "disagreement_index": 0.095,
    "consensus_status": "STRONG_ALIGNMENT",
    "proposed_weight": 0.20,
    "approved_weight": 0.20
  },
  {
    "symbol": "FIN_BETA",
    "fundamental_signal": 0.50,
    "technical_signal": 0.40,
    "sentiment_signal": 0.35,
    "macro_signal": 0.40,
    "composite_conviction": 0.650,
    "disagreement_index": 0.142,
    "consensus_status": "MODERATE_ALIGNMENT",
    "proposed_weight": 0.15,
    "approved_weight": 0.15
  },
  {
    "symbol": "HEALTH_GAMMA",
    "fundamental_signal": -0.20,
    "technical_signal": -0.40,
    "sentiment_signal": -0.50,
    "macro_signal": 0.40,
    "composite_conviction": 0.220,
    "disagreement_index": 0.320,
    "consensus_status": "HIGH_CONFLICT",
    "proposed_weight": 0.05,
    "approved_weight": 0.05
  }
]
```

---

## Appendix G: Extended Financial and Algorithmic Glossary

- **Alpha ($\alpha$):** The excess return generated by an active investment strategy relative to a benchmark index.
- **Basis Point (bps):** One-hundredth of a percentage point ($0.01\% = 0.0001$).
- **Beta ($\beta$):** A measure of the systematic risk or volatility of an asset or portfolio relative to the broader market.
- **Coherent Risk Measure:** A risk metric satisfying Translation Invariance, Subadditivity, Positive Homogeneity, and Monotonicity.
- **Conditional Value at Risk (CVaR):** The expected loss given that the loss has exceeded the Value at Risk cutoff; also called Expected Shortfall.
- **Drawdown:** The percentage decline in portfolio net asset value from a historical peak to a subsequent trough.
- **Free Cash Flow Conversion:** The ratio of Free Cash Flow to Operating Income, measuring earnings cash realization.
- **Herfindahl-Hirschman Index (HHI):** A quantitative concentration metric calculated as the sum of squared portfolio weights.
- **Look-Ahead Bias:** The methodological error of incorporating information into a simulation that was not publicly available at the simulated decision timestamp.
- **Moving Average Convergence Divergence (MACD):** A trend-following momentum oscillator derived from exponential moving average differentials.
- **Paper Trading:** Simulated order execution against virtual capital that incorporates realistic transaction costs and slippage without live monetary risk.
- **Parametric Value at Risk (VaR):** Closed-form calculation of maximum expected loss under an assumed return distribution.
- **Relative Strength Index (RSI):** A bounded momentum oscillator ranging from 0 to 100 measuring the speed and velocity of directional price movements.
- **Retrieval-Augmented Generation (RAG):** An AI technique combining external dense document retrieval with generative LLM prompt conditioning.
- **Sharpe Ratio:** The ratio of excess investment return over the risk-free rate to the standard deviation of return.
- **Slippage:** The difference between the expected mid-market price of a trade and the actual executed transaction price.
- **Turnover:** The total volume of portfolio assets bought or sold over a given period divided by average portfolio value.

---

## Appendix H: Academic Reproducibility Checklist

To facilitate independent academic evaluation and grading, Table 12.4 outlines the reproducibility verification checklist.

**Table 12.4: FinAgent Academic Reproducibility Checklist**

| Item # | Verification Task | Execution Command / Path | Expected Outcome | Verification Status |
| :--- | :--- | :--- | :--- | :--- |
| **RC-01** | Repository Integrity | `git status` | Clean working tree, no untracked dependencies. | **VERIFIED** |
| **RC-02** | Automated Test Suite | `pytest tests/ -q` | 98 passed in < 15 seconds, exit code 0. | **VERIFIED** |
| **RC-03** | Data Ingestion Pipeline | `python -c "from finagent.data.fixtures import get_synthetic_fixture_data; print(len(get_synthetic_fixture_data()))"` | Returns 3 synthetic asset fixtures. | **VERIFIED** |
| **RC-04** | Indicator Mathematics | `pytest tests/test_technical_indicators.py` | 14 mathematical assertions pass. | **VERIFIED** |
| **RC-05** | Risk Gate Boundary | `pytest tests/test_risk_gate.py` | 12 risk boundary assertions pass. | **VERIFIED** |
| **RC-06** | Orchestrator Cycle | `pytest tests/test_orchestrator.py` | 10 state machine integration tests pass. | **VERIFIED** |
| **RC-07** | Dashboard Headless UI | `pytest tests/test_dashboard_apptest.py` | 6 AppTest UI tests pass without exception. | **VERIFIED** |
| **RC-08** | Offline Benchmark Data | `ls -la report/data/` | All 7 JSON benchmark datasets exist. | **VERIFIED** |
| **RC-09** | Figure Directory Check | `ls -la report/figures/` | All 20 PNG figures present at 200 DPI. | **VERIFIED** |
| **RC-10** | Document Compilation | `pandoc --from=markdown --to=docx report/chapters/*.md -o report/FinAgent_Final_Report.docx` | Clean compilation to DOCX without errors. | **VERIFIED** |

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```
