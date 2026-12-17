# AGENTS.md — FinAgent Architecture & Development Guide

## 1. Project Identity
**FinAgent: A Live Multi-Agent AI Framework for Public-Data-Driven Investment Research and Paper Trading**
- **Academic Context:** Final-Year B.Tech (AI & ML) Research Project, SRM University Delhi-NCR.
- **Core Objective:** Combine heterogeneous public financial data (market prices, SEC corporate filings, financial news, macroeconomic indicators) using a structured LangGraph multi-agent workflow, an independent deterministic risk gate, a simulated paper-trading engine, and walk-forward evaluation.

---

## 2. Permanent System Architecture

### 2.1 Core Design Principles
1. **Strict Separation of Reasoning and Arithmetic:**
   - **Deterministic Python Modules:** Compute all financial ratios, technical indicators (RSI, MACD, SMA/EMA, realized volatility), portfolio returns, Value at Risk (VaR), Conditional Value at Risk (CVaR), maximum drawdown, position sizing, and transaction costs.
   - **LLMs & FinBERT:** Used strictly for document interpretation, RAG evidence synthesis, sentiment classification, catalyst extraction, and structured multi-agent debate. LLMs must **never** be used to perform critical financial or risk arithmetic.
2. **Temporal Integrity (Zero Look-Ahead Bias):**
   - Every data record (price bar, filing chunk, news item, macroeconomic release) must carry an explicit availability timestamp $t$.
   - A decision at timestamp $t$ may only observe data $D_t$ publicly available at or before $t$.
3. **Public-Data Only & Virtual Capital:**
   - No proprietary hedge-fund books or live brokerage connections.
   - All orders execute against a simulated paper-trading engine initialized with virtual capital (default: `$1,000,000`).

### 2.2 Multi-Agent Roles
| Agent | Inputs | Deterministic Layer | AI / Reasoning Layer | Output |
| :--- | :--- | :--- | :--- | :--- |
| **Fundamental Agent** | SEC EDGAR filings (10-K, 10-Q, 8-K, XBRL) | Revenue growth, operating margin, FCF, leverage, valuation ratios | FAISS RAG over filing chunks; LLM identifies drivers with source citations | Structured report + evidence |
| **Technical Agent** | Historical OHLCV price & volume series | SMA/EMA, RSI, MACD, momentum, realized volatility | LLM interprets combined indicator regime | Indicator values + signal |
| **Sentiment Agent** | Timestamped financial news & headlines | Deduplication, timestamp filtering | FinBERT base sentiment score + LLM event/catalyst synthesis | Sentiment score + event context |
| **Macro Agent** | FRED macroeconomic series (rates, CPI, GDP, unemployment) | Frequency alignment, rate-of-change calculation | LLM summarizes macroeconomic regime context | Regime summary + risk context |
| **Portfolio Manager** | All 4 analyst reports + current portfolio state | Constraint bounds check (min cash, max weight, turnover) | Synthesizes conflicting agent signals into proposed target weights $w_t$ | Proposed target weights + rationale |
| **Risk Manager (Gate)** | Proposed weights $w_t$ + historical return matrix | VaR, CVaR, drawdown, concentration, position & sector limits | Deterministic gate (no LLM override) | `APPROVE` or `REVISE` with violation details |

### 2.3 Repository Structure
```text
finagent/
├── __init__.py
├── core/
│   ├── config.py          # Pydantic settings and environment configuration
│   └── logging.py         # Structured console and rotating file logging
├── api/
│   ├── main.py            # FastAPI application factory and lifespan
│   └── routes/
│       └── health.py      # System health and status endpoints
├── agents/                # Specialized analyst agents & LangGraph state machine
├── data/                  # SEC EDGAR, FRED, Market, and News ingestion & validation
├── portfolio/             # Virtual fund state, order simulation, slippage & cost model
└── risk/                  # Deterministic VaR, CVaR, drawdown, and limit checks
tests/                     # Pytest test suite mirroring finagent/ structure
```

---

## 3. Coding Rules & Standards

1. **Readability & Simplicity:**
   - Write clear, well-documented Python 3.12+ code with explicit type hints (`typing`, `pydantic`).
   - Keep functions small, modular, and understandable for a student/research team.
2. **Configuration & Secrets:**
   - Load all environment variables through `finagent.core.config.Settings`.
   - **Never** hardcode API keys, database URIs, or credentials in source files or tests.
   - Keep `.env.example` updated whenever new configuration fields are introduced.
3. **LLM Provider Abstraction:**
   - Isolate LLM calls behind a clean interface so the system can switch between cloud APIs and local models without changing financial or orchestration logic.
4. **No Invented Data or Endpoints:**
   - Do not fabricate financial metrics, backtest results, or external API URLs. Use verified public endpoints (SEC EDGAR, FRED, market data providers) or explicit test fixtures.

---

## 4. Testing Requirements

1. **Framework:** All tests are written using `pytest` inside the `tests/` directory.
2. **Deterministic Verification:**
   - Every quantitative function (indicators, VaR, CVaR, drawdown, order accounting) must have unit tests verifying exact numerical outputs against known inputs.
3. **Offline & Reproducible Tests:**
   - Automated tests must not depend on live external API keys, paid LLMs, or live market hours. Mock external HTTP/LLM/DB calls in unit tests.
4. **Verification Honesty:**
   - Never claim a test passed unless `pytest` was actually executed and exited with code `0`.

---

## 5. Token-Efficient Development Instructions

To keep AI-assisted development fast, accurate, and token-efficient across sessions:
1. **Incremental Delivery:** Implement one module or subsystem per milestone (e.g., Phase 1: Foundation -> Phase 2: Deterministic Quant & Risk Math -> Phase 3: Data Ingestion -> Phase 4: Agents & LangGraph -> Phase 5: Paper Trading & Backtester -> Phase 6: Dashboard).
2. **Targeted File Operations:** Read only the files relevant to the current task. Avoid scanning `venv/`, `.git/`, or raw data folders.
3. **Run Scoped Tests:** During feature development, run specific test files (`pytest tests/test_<module>.py -q`) before running the full test suite.
4. **Preserve Contracts:** Use Pydantic schemas as strict contracts between data pipelines, agents, the risk manager, and FastAPI endpoints.
