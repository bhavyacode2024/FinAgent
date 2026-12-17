# Chapter 3: System Requirements and Software Development Life Cycle

## 3.1 Requirements Engineering Methodology

The specification of requirements for **FinAgent** followed an adapted IEEE 830 standard for software requirements engineering, tailored to the demands of academic research systems that bridge artificial intelligence and quantitative financial engineering. 

Because FinAgent operates at the intersection of non-deterministic generative models (LLMs) and deterministic mathematical algorithms (portfolio optimization and risk modeling), traditional software requirements gathering was augmented with **domain-specific constraint analysis**:

1. **Deterministic Invariant Identification:** Identification of absolute algorithmic invariants that can never be compromised by probabilistic model outputs (e.g., portfolio weights must sum to at most $1.0$, cash allocations must never breach minimum liquidity thresholds, historical simulations must never observe future timestamps).
2. **Failure-Mode and Graceful Degradation Modeling:** Definition of explicit fallback states when external public APIs (such as SEC EDGAR rate limits, FRED network timeouts, or cloud LLM rate-limit / quota exhaustion) encounter faults.
3. **Reproducibility Contracts:** Specification of offline test fixture requirements ensuring that any academic examiner or peer researcher can execute the complete end-to-end framework without active internet connectivity or paid commercial API tokens.

Requirements were gathered across three stakeholder perspectives: quantitative finance researchers requiring rigorous statistical tooling, academic supervisors evaluating architectural integrity, and software engineers maintaining modular code quality.

---

## 3.2 Comprehensive Functional Requirements

The functional requirements of FinAgent define the specific behaviors, transformations, computations, and workflows the system must execute. Requirements are prioritized using the industry-standard **MoSCoW** convention:
- **Must Have (M):** Mission-critical core capability without which the system cannot function.
- **Should Have (S):** High-priority feature essential for practical research and auditing.
- **Could Have (C):** Desirable capability implemented if resources permit.
- **Won't Have (W):** Explicitly out of scope for the current system release.

Tables 3.1 through 3.4 detail the twenty-eight functional requirements spanning data ingestion, specialist agent analysis, portfolio management, deterministic risk enforcement, execution simulation, and interactive interfaces.

**Table 3.1: Functional Requirements — Data Ingestion Layer**

| Requirement ID | Requirement Title | Detailed Specification | MoSCoW | Verification Method |
| :--- | :--- | :--- | :--- | :--- |
| **FR-01** | Multi-Source Ingestion | The system shall ingest daily/weekly equity price series (OHLCV) from Yahoo Finance, corporate SEC EDGAR filings (10-K, 10-Q), macroeconomic data from FRED, and timestamped financial news dispatches. | Must | Unit Test & Mock Ingestion |
| **FR-02** | Temporal Filtration | The system shall enforce an immutable availability timestamp $t_{\text{avail}}$ on every ingested record, rejecting any data point where $t_{\text{avail}} > t_{\text{decision}}$. | Must | Temporal Isolation Tests |
| **FR-03** | Ingestion Caching | The system shall provide an in-memory and disk-based caching layer for external API requests with configurable Time-To-Live (default: 300 seconds) to prevent redundant network requests. | Should | Cache Hit Verification |
| **FR-04** | Parallel Fetching | The system shall execute multi-ticker live data retrieval concurrently using thread-pool workers to maintain total dashboard refresh latency under 5.0 seconds. | Should | Concurrency Benchmark |
| **FR-05** | Offline Fixture Fallback | The system shall provide comprehensive, self-contained offline synthetic datasets (`TECH_ALPHA`, `FIN_BETA`, `HEALTH_GAMMA`) enabling full pipeline execution without external network access. | Must | Offline Pytest Suite |

**Table 3.2: Functional Requirements — Specialist Analyst Agents**

| Requirement ID | Requirement Title | Detailed Specification | MoSCoW | Verification Method |
| :--- | :--- | :--- | :--- | :--- |
| **FR-06** | Fundamental Ratio Engine | The Fundamental Agent shall compute audited quantitative ratios (operating margin, free cash flow conversion, debt-to-equity, revenue growth) using deterministic Python mathematics. | Must | Mathematical Unit Tests |
| **FR-07** | Filing RAG Citations | The Fundamental Agent shall index regulatory filing text chunks and cite specific filing sections to ground its qualitative business summary in verified disclosures. | Should | Citation Schema Check |
| **FR-08** | Technical Indicator Suite | The Technical Agent shall compute SMA, EMA, RSI (14-period), MACD (12, 26, 9), and 20-day realized volatility using pure vector math without LLM intervention. | Must | Numerical Unit Tests |
| **FR-09** | Technical Regime Analysis | The Technical Agent shall prompt an LLM to evaluate indicator confluence, outputting a structured signal ($\in [-1.0, 1.0]$), confidence ($\in [0.0, 1.0]$), and textual reasoning. | Must | Pydantic Schema Validation |
| **FR-10** | FinBERT Sentiment Polarity | The Sentiment Agent shall score news headlines using domain-adapted financial sentiment classification (`ProsusAI/finbert` or deterministic mock), producing positive, negative, and neutral probabilities. | Must | Classifier Tests |
| **FR-11** | Macro Regime Contextualization | The Macro Agent shall calculate periodic rates of change across Federal Funds rates, CPI, GDP, and unemployment, summarizing liquidity regimes via structured LLM synthesis. | Must | Macro Pipeline Tests |

**Table 3.3: Functional Requirements — Portfolio Synthesis and Deterministic Risk Gate**

| Requirement ID | Requirement Title | Detailed Specification | MoSCoW | Verification Method |
| :--- | :--- | :--- | :--- | :--- |
| **FR-12** | Cross-Agent Synthesis | The Portfolio Manager agent shall synthesize reports from all four specialist agents, compute inter-agent conviction and directional disagreement, and formulate target weights $w_t$. | Must | Orchestrator Cycle Tests |
| **FR-13** | Portfolio Weight Bounds | The Portfolio Manager shall ensure $\sum_{i=1}^N |w_i| \le 1.0$ and maintain cash allocation $w_{\text{cash}} \ge \text{MIN\_CASH\_WEIGHT}$ ($0.05$ default). | Must | Invariant Assertion Tests |
| **FR-14** | Parametric VaR Enforcement | The Risk Gate shall compute $95\%$ parametric Value at Risk. If $VaR > \text{VAR\_LIMIT}$ ($0.08$ default), the gate shall issue a `REVISE` decision. | Must | Risk Gate Unit Tests |
| **FR-15** | Parametric CVaR Enforcement | The Risk Gate shall compute $95\%$ Conditional Value at Risk (Expected Shortfall). If $CVaR > \text{CVAR\_LIMIT}$ ($0.12$ default), the gate shall issue a `REVISE` decision. | Must | Risk Gate Unit Tests |
| **FR-16** | Drawdown Boundary Check | The Risk Gate shall evaluate cumulative portfolio peak-to-trough drawdown against $\text{MAX\_DRAWDOWN\_LIMIT}$ ($0.15$ default), issuing `REVISE` upon breach. | Must | Drawdown Math Tests |
| **FR-17** | Single-Asset Concentration | The Risk Gate shall verify that no individual equity position exceeds $\text{MAX\_POSITION\_WEIGHT}$ ($0.20$ default). | Must | Boundary Tests |
| **FR-18** | Proportional Rescaling Feedback | Upon constraint breach, the Risk Gate shall compute an analytical rescaling factor $\gamma \in [0.10, 0.85]$ and return structured diagnostic feedback to the Portfolio Manager. | Must | Rescaling Formula Tests |
| **FR-19** | Iterative Revision Loop | The orchestrator shall coordinate up to 3 iterative debate and revision cycles between the Portfolio Manager and Risk Gate to resolve violations dynamically. | Must | State Machine Tests |
| **FR-20** | Defensive Cash Fallback | If the Portfolio Manager fails to produce an approved allocation within 3 revision cycles, the system shall automatically allocate 100% of capital to cash. | Must | Fallback Loop Tests |

**Table 3.4: Functional Requirements — Paper Trading, UI, and Service Endpoints**

| Requirement ID | Requirement Title | Detailed Specification | MoSCoW | Verification Method |
| :--- | :--- | :--- | :--- | :--- |
| **FR-21** | Simulated Order Generation | The execution engine shall generate rebalancing orders by computing delta shares between current portfolio holdings and approved target weights. | Must | Accounting Ledger Tests |
| **FR-22** | Friction Modeling | The engine shall deduct realistic transaction fees ($\text{FEE\_BPS} = 10$ bps) and simulate price impact slippage ($\text{SLIPPAGE\_BPS} = 5$ bps) on every executed order. | Must | Financial Math Tests |
| **FR-23** | Multi-Period Backtesting | The system shall provide a multi-period walk-forward backtester that advances portfolio states across time steps, computing equity curves and Sharpe ratios. | Must | Backtester Engine Tests |
| **FR-24** | Agent Ablation Lab | The system shall support programmatic disabling of individual agents (e.g., No-Macro, No-Risk-Gate) to empirically measure each component's performance contribution. | Should | Ablation Suite Tests |
| **FR-25** | Interactive Web Dashboard | The system shall provide a multi-tab Streamlit dashboard displaying portfolio equity, risk metrics, debate logs, agent reports, and sensitivity parameters. | Must | AppTest Headless Suite |
| **FR-26** | What-If Position Scenario Analysis | The dashboard shall feature an interactive position comparison tool calculating real-time PnL and simulated exit values against live market prices. | Should | Widget State Tests |
| **FR-27** | RESTful Service API | The system shall expose FastAPI endpoints (`/health`, `/portfolio/state`, `/portfolio/refresh`) providing structured JSON access to system state and triggering rebalancing. | Should | FastAPI TestClient Tests |
| **FR-28** | Multi-Currency Conversion | The dashboard shall provide real-time toggle between USD and INR base currency reporting using configurable foreign exchange conversion rates. | Could | UI Formatting Tests |

---

## 3.3 Non-Functional Requirements

Non-functional requirements specify architectural qualities, operational constraints, and performance guarantees:

- **NFR-01 (Deterministic Arithmetic Guarantee):** All quantitative calculations (indicators, ratios, risk metrics, portfolio weights, order shares) must be computed by deterministic Python code. Mathematical operations must produce identical outputs given identical inputs across all operating systems.
- **NFR-02 (Zero Look-Ahead Bias):** In historical backtesting and walk-forward modes, no module shall access data whose availability timestamp is strictly greater than the simulated evaluation timestamp ($t_{\text{avail}} > t_{\text{sim}}$).
- **NFR-03 (Offline Testability and Zero External Token Dependency):** The full automated test suite (all 98 unit and integration tests) must execute and pass completely offline in under 30 seconds without requiring external API keys, commercial LLM credits, or internet connectivity.
- **NFR-04 (LLM Provider Agnosticism and Graceful Degradation):** The LLM subsystem must operate behind an abstract interface (`LLMProvider`). If an external LLM API returns an HTTP 404, rate limit (429), or is unconfigured, the system must gracefully fall back to deterministic rule-based analysis (`degraded_mode = True`) without crashing the application.
- **NFR-05 (Structured Output Schema Integrity):** All LLM generations must conform to strict Pydantic schemas. Unparseable, truncated, or malformed JSON responses must be automatically trapped, cleaned (e.g., stripping markdown code fences or unwrapping single-key envelopes), or routed to fallback defaults.
- **NFR-06 (Execution Latency Bounds):** In offline synthetic mode, a complete 4-step walk-forward backtest cycle must execute in under 3.0 seconds. In live mode with network I/O, total execution latency per cycle must remain under 15.0 seconds.
- **NFR-07 (Confidentiality and Secrets Isolation):** Environment variables, API keys, and database connection strings must be loaded exclusively through Pydantic `Settings`. No API key or sensitive secret may ever be hardcoded in source repositories or emitted in log files.
- **NFR-08 (Auditable Ledger and Traceability):** Every executed order, risk gate evaluation, agent reasoning trace, and portfolio state transition must be recorded in structured JSON or in-memory persistence models for post-trade forensic auditing.

---

## 3.4 System Actors and UML Use Case Modeling

The operational interactions of FinAgent are structured around three human actors and four external system actors:

1. **Quantitative Researcher (Human Actor):** Interacts with the Streamlit dashboard or REST API to configure portfolio universes, adjust risk limits (VaR, CVaR, Drawdown), execute multi-period walk-forward backtests, and conduct agent ablation experiments.
2. **Risk & Compliance Officer (Human Actor):** Inspects the Risk Gate audit log, verifies constraint adherence, examines inter-agent debate transcripts, and reviews defensive cash fallbacks.
3. **Academic Student / Peer Examiner (Human Actor):** Clones the open-source repository, runs the automated offline pytest suite, reviews architectural contracts, and inspects reproducible benchmark data.
4. **SEC EDGAR System (External Actor):** Regulatory disclosure server providing 10-K and 10-Q corporate filings in HTML/XBRL formats.
5. **FRED Database (External Actor):** St. Louis Federal Reserve API providing macroeconomic economic time series.
6. **Market Price Provider (External Actor):** Yahoo Finance API providing real-time and historical equity OHLCV bar data.
7. **LLM Provider (External Actor):** Google Gemini API, OpenAI-compatible endpoints, or local Ollama instances serving inference requests.

![Figure 3.1: UML Use Case Diagram illustrating primary actors and system interactions across research, risk analysis, and simulation.](figures/fig_usecase.png){width=90%}

Figure 3.1 depicts the core use cases supported by FinAgent. Eight primary use cases define the operational workflow:

- **UC-01 (Configure Investment Universe & Risk Parameters):** The user selects equity tickers, sets virtual initial capital, and defines maximum position weights and VaR thresholds.
- **UC-02 (Execute Multi-Agent Investment Cycle):** The system triggers parallel data ingestion, executes specialist agent analyses, synthesizes target weights, and routes through the Risk Gate.
- **UC-03 (Inspect Agent Debate & Disagreements):** The researcher examines the structured consensus scores, conviction levels, and specific arguments raised by conflicting agents.
- **UC-04 (Evaluate Deterministic Risk Gate Violations):** The system verifies proposed weights against VaR, CVaR, and drawdown boundaries, displaying exact violation details and revision scaling factors.
- **UC-05 (Execute Simulated Paper Trading):** The execution engine calculates delta share quantities, computes commission and slippage costs, and updates portfolio cash balances.
- **UC-06 (Run Walk-Forward Backtester):** The researcher executes multi-step historical backtests, comparing FinAgent against Buy-and-Hold and Equal-Weight benchmarks.
- **UC-07 (Execute Component Ablation Study):** The researcher systematically toggles individual agents off to quantify each specialist's incremental impact on portfolio performance.
- **UC-08 (Conduct Position What-If Analysis):** The user inputs personal investment quantities to simulate real-time exit values and compare current holdings against live market prices.

---

## 3.5 Feasibility Analysis

Before engineering development commenced, a comprehensive feasibility study was conducted across four critical dimensions:

### 3.5.1 Technical Feasibility
The platform leverages **Python 3.12**, modern vectorized mathematics (`numpy 2.5`, `pandas 3.0`), strict type validation (`pydantic 2.14`), asynchronous web frameworks (`fastapi 0.143`), and interactive data visualization (`streamlit 1.65`, `plotly 7.1`). The primary technical challenge—integrating non-deterministic generative LLMs with deterministic financial mathematics—was mitigated through clean software design: abstracting LLM calls behind formal Pydantic data contracts and isolating all arithmetic operations within pure Python functions. Local mock providers and fallback mechanisms eliminate operational reliance on external server availability.

### 3.5.2 Operational Feasibility
The system is engineered to run seamlessly on commodity student hardware (e.g., standard MacBook or Linux laptops with 8 GB RAM) without requiring specialized GPU clusters. While GPU acceleration can enhance local FinBERT sentiment inference, the inclusion of `DeterministicTestFinBERTModel` and in-memory vector stores guarantees complete operational viability on any standard development machine.

### 3.5.3 Economic Feasibility
Traditional quantitative finance platforms incur immense recurring expenses: Bloomberg Terminal subscriptions cost upwards of \$25,000 annually per seat, and institutional quantitative SDKs (such as Goldman Sachs `gs-quant`) require commercial banking agreements. FinAgent achieves **zero marginal operational cost** by relying exclusively on free, public-domain data sources (SEC EDGAR, FRED, open market feeds) and supporting free-tier or open-weights LLMs.

### 3.5.4 Legal and Ethical Feasibility
FinAgent is developed strictly as an academic research and educational simulation platform. The system operates entirely with virtual paper-trading capital (\$1,000,000 virtual balance) and does not route orders to live financial markets. It adheres strictly to SEBI (Securities and Exchange Board of India) and US SEC regulations governing non-advisory, academic algorithmic research.

---

## 3.6 Software Development Life Cycle (SDLC) Methodology

To balance academic research flexibility with rigorous software engineering standards, the project evaluated three candidate SDLC methodologies:

1. **Traditional Waterfall Model:** Highly structured but excessively rigid; ill-suited for research projects where LLM capabilities and prompt behaviors require empirical experimentation.
2. **Pure Agile Scrum:** Highly iterative but often lacks the architectural rigor and formal mathematical specification required in financial engineering.
3. **Iterative-Incremental Architecture-Centric SDLC:** Combines upfront architectural rigor (strict contracts, mathematical boundaries) with iterative, milestone-driven development cycles.

The team adopted the **Iterative-Incremental Architecture-Centric model**, depicted in Figure 3.2.

![Figure 3.2: Iterative-Incremental SDLC process model adopted for FinAgent across design, implementation, verification, and hardening.](figures/fig_sdlc.png){width=90%}

Each engineering iteration progressed through four distinct phases:
- **Phase A (Specification & Mathematical Invariants):** Define data schemas, mathematical equations, and Pydantic validation contracts.
- **Phase B (Modular Implementation):** Implement isolated deterministic functions and agent interfaces in adherence to the single-responsibility principle.
- **Phase C (Automated Test Verification):** Write offline unit and integration tests asserting numerical accuracy, boundary conditions, and schema compliance.
- **Phase D (Integration & Hardening):** Integrate the module into the stateful orchestrator, conduct end-to-end trace validation, and document defects.

---

## 3.7 Milestone Roadmap and Project Timeline

Development of FinAgent was executed across seven structured milestones over the academic semester, as illustrated in Figure 3.3.

![Figure 3.3: Project development timeline across seven engineering milestones from core foundation to final documentation.](figures/fig_timeline.png){width=90%}

**Table 3.5: FinAgent Engineering Milestones and Deliverables**

| Milestone | Phase Focus | Key Deliverables & Outcomes | Status |
| :--- | :--- | :--- | :--- |
| **M1** | Core Foundation & Config | Repository scaffolding, Pydantic `Settings` configuration, structured console/file logging, test harness setup. | Completed |
| **M2** | Deterministic Quant & Risk Math | RSI, MACD, SMA/EMA, realized volatility, Parametric VaR, CVaR, Drawdown, and HHI mathematical functions with 100% test verification. | Completed |
| **M3** | Public Data Ingestion Layer | SEC EDGAR chunking, FRED series ingestion, Yahoo Finance market data clients, caching mechanisms, and synthetic offline fixtures (`TECH_ALPHA`, `FIN_BETA`). | Completed |
| **M4** | Specialist Agents & Orchestrator | Fundamental, Technical, Sentiment (FinBERT), and Macro agent implementations, LLM provider abstraction (Gemini, OpenAI, Mock), and state machine debate orchestrator. | Completed |
| **M5** | Paper Trading Engine & Backtest | Virtual portfolio accounting ledger, slippage and transaction fee modeling, multi-period walk-forward backtester, and agent ablation engine. | Completed |
| **M6** | Interactive Dashboard & REST API | Streamlit Glassy Dashboard V2 (6 interactive tabs, responsive CSS styling, Plotly charts), FastAPI operational endpoints (`/health`, `/portfolio/state`). | Completed |
| **M7** | System Hardening & Documentation | 98 passing unit/integration tests, defect resolution log, 20 high-resolution architectural figures, and publication-grade academic final report. | Completed |

---

## 3.8 Technology Stack Selection and Trade-off Analysis

The technologies comprising FinAgent were systematically evaluated against industry alternatives, as summarized in Table 3.6.

**Table 3.6: Technology Selection and Comparative Trade-off Analysis**

| Layer / Component | Chosen Technology | Evaluated Alternative | Decisive Justification for Chosen Technology |
| :--- | :--- | :--- | :--- |
| **Core Language** | **Python 3.12** | C++ / Rust | Rich ecosystem of quantitative finance and AI libraries (`pandas`, `numpy`, `torch`); rapid prototyping speed with sufficient execution throughput for daily/weekly rebalancing. |
| **Data Validation** | **Pydantic 2.14** | Marshmallow / Cerberus | Native Rust-backed validation performance, seamless integration with FastAPI and LLM structured JSON output extraction. |
| **API Framework** | **FastAPI 0.143** | Flask / Django | Asynchronous native ASGI support, automatic OpenAPI/Swagger documentation generation, direct Pydantic model serialization. |
| **User Interface** | **Streamlit 1.65** | React + Node.js | Pure Python state management eliminates frontend-backend serialization overhead, enabling rapid, native integration with Plotly charts. |
| **Visualization** | **Plotly 7.1** | Matplotlib / Seaborn | Interactive client-side charting (zoom, hover tooltips, dynamic legends) essential for financial portfolio and equity curve inspection. |
| **Data Ingestion** | **yfinance 1.7** | AlphaVantage / Polygon | Zero subscription fees, extensive historical coverage of global equities, no developer API key barrier for academic testing. |
| **Risk Modeling** | **Custom Pure Python** | `gs-quant` / RiskToolbox | Complete transparency, zero proprietary enterprise API keys required, lightweight footprint, fully customizable revision mathematics. |
| **Test Framework** | **pytest 9.1** | unittest | Advanced parameterization, fixture dependency injection, concise assertion syntax, native support for headless Streamlit AppTesting. |

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```
