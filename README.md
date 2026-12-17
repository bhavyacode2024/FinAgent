# FinAgent: A Live Multi-Agent AI Framework for Investment Research and Paper Trading

**Final-Year B.Tech Project (Artificial Intelligence & Machine Learning)**  
**Team:** Bhavya Gupta, Ishaan Mehra, Ayush R. Kourav  
**Institution:** SRM University Delhi-NCR, Sonipat, India

---

## Overview

**FinAgent** is a public-data-driven multi-agent investment research and paper-trading framework. Rather than trusting a Large Language Model (LLM) with raw financial arithmetic, FinAgent enforces strict separation between **qualitative reasoning** and **deterministic quantitative finance**:

- **Specialized Research Agents:**
  - **Fundamental Agent:** Retrieval-Augmented Generation (RAG) over public SEC EDGAR filings combined with deterministic financial ratios.
  - **Technical Agent:** Python-computed price and volume indicators (SMA/EMA, RSI, MACD, volatility) paired with structured regime interpretation.
  - **Sentiment Agent:** Domain-specific financial sentiment scoring (`ProsusAI/finbert` when installed, or deterministic fallback) combined with timestamp-filtered financial news event synthesis.
  - **Macro Agent:** Macroeconomic regime context derived from St. Louis Fed (FRED) economic series (`FEDFUNDS`, `CPIAUCSL`, `GDPC1`, `UNRATE`).
- **Portfolio Manager:** Synthesizes structured analyst reports into proposed target portfolio weights under position, sector, and cash constraints.
- **Independent Risk Manager (Gate):** Deterministically evaluates proposed weights using Value at Risk (VaR), Conditional Value at Risk (CVaR), maximum drawdown, and concentration limits before approving or requesting revision.
- **Paper-Trading, Backtesting & Thesis Experiment Suite:** Simulates virtual capital (`$1,000,000` default) with transaction costs, slippage, walk-forward folds, agent ablation studies, parameter sensitivity grids, and CSV/Markdown/JSON experiment exports.
- **Interactive Streamlit Dashboard:** Supports both deterministic Offline Demo mode and Live Market Tickers (Yahoo Finance US & NSE/BSE `.NS`/`.BO` tickers), live USD/INR conversion, moving market & news ticker bar, position comparison / what-if simulator, and plain-English analyst summaries.

---

## Project Structure

```text
FinAgent-live-sem7/
├── AGENTS.md                  # Permanent architecture, coding rules & verification standards
├── README.md                  # Setup and execution instructions
├── requirements.txt           # Lightweight core, API, Yahoo market data & Streamlit dependencies
├── requirements-ml.txt        # Optional FinBERT (transformers/torch), FAISS & MongoDB dependencies
├── .env.example               # Placeholder environment variable configuration
├── run_dashboard.sh           # Helper script to launch the Streamlit dashboard
├── finagent/
│   ├── __init__.py
│   ├── core/                  # Pydantic Settings configuration & structured logging
│   ├── api/                   # FastAPI server (/health, /portfolio/state, /portfolio/refresh)
│   ├── agents/                # Fundamental, Technical, Sentiment, Macro, PM & Orchestrator
│   ├── data/                  # Yahoo Finance, SEC EDGAR & FRED ingestion + timestamp checks
│   ├── risk/                  # Deterministic VaR, CVaR, drawdown & Risk Manager Gate
│   ├── portfolio/             # Paper-trading engine, backtester, position compare & persistence
│   ├── experiments/           # Walk-forward, ablation, sensitivity & thesis CSV/MD/JSON exporter
│   └── dashboard/             # Interactive Streamlit UI & live public market-data adapters
├── scripts/
│   └── run_thesis_experiments.py  # CLI script for historical walk-forward & thesis table exports
└── tests/                     # Offline & reproducible pytest suite
```

---

## Getting Started

### 1. Prerequisites
- **Python 3.12+**
- **Git**

### 2. Create and Activate a Virtual Environment

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies

Core framework, FastAPI, Yahoo Finance adapter, and Streamlit dashboard:

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

Optional ML & database extras (for local Hugging Face FinBERT inference, FAISS vector index, or MongoDB persistence):

```bash
pip install -r requirements-ml.txt
```

### 4. Configure Environment Variables

```bash
cp .env.example .env
```

By default, FinAgent runs out-of-the-box in offline/deterministic mode (`LLM_PROVIDER=mock`, `PORTFOLIO_STORE_BACKEND=auto`). To connect live services, configure `.env`:

- **Cloud or Local LLM:** Set `LLM_PROVIDER` (`openai`, `groq`, `ollama`, or `openai_compatible`), `OPENAI_API_KEY`, `OPENAI_MODEL`, and optional `LLM_BASE_URL`.
- **FRED Macroeconomic Data:** Set `FRED_API_KEY`.
- **MongoDB Persistence:** Set `MONGODB_URI`, `MONGODB_DATABASE`, and `PORTFOLIO_STORE_BACKEND=auto` (or `mongodb`).

---

## Running FinAgent

### 1. Interactive Streamlit Dashboard (Recommended)

```bash
./run_dashboard.sh
# Or directly:
.venv/bin/streamlit run finagent/dashboard/app.py
```

Inside the sidebar, switch **Research Universe** between `Offline Demo (Synthetic)` and `Live Market Tickers (Yahoo Finance)` to analyze real US or Indian (`.NS` / `.BO`) stocks with USD/INR currency switching.

### 2. FastAPI Backend Service

```bash
.venv/bin/uvicorn finagent.api.main:app --reload --host 0.0.0.0 --port 8000
```

- **Health Endpoint:** `http://localhost:8000/health`
- **Portfolio Endpoints:** `GET /portfolio/state`, `POST /portfolio/refresh`
- **Swagger UI Docs:** `http://localhost:8000/docs`

### 3. Historical Backtest & Thesis Experiment Export CLI

Generate walk-forward cross-fold results, agent ablation tables, sensitivity grids, Markdown report (`summary_report.md`), and full JSON archive (`experiment_results.json`):

```bash
.venv/bin/python scripts/run_thesis_experiments.py \
  --symbols AAPL MSFT NVDA \
  --start 2024-06-01 \
  --end 2025-03-01 \
  --rebalance-days 5 \
  --window-size 6 \
  --output-dir reports/thesis_experiments
```

Optional flags: `--include-news` (Yahoo Finance headlines) and `--include-fred` (FRED macro data when `FRED_API_KEY` is configured).

---

## Running Tests

Execute the automated offline `pytest` suite from the repository root:

```bash
.venv/bin/pytest -q -rs
```
