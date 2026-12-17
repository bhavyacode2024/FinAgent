# Chapter 4: System Architecture and Detailed Design

## 4.1 Architectural Drivers and Design Goals

The design of **FinAgent** is shaped by fundamental architectural drivers that distinguish financial research systems from generic generative AI applications:

1. **Modularity and Decoupling:** Each domain agent (Fundamental, Technical, Sentiment, Macro) operates as an autonomous, self-contained unit adhering strictly to the Single Responsibility Principle. An alteration in macroeconomic data formatting or sentiment classification models must never ripple into the technical indicator engine or the risk gate.
2. **Defensive Verifiability:** Every output emitted by an agent—whether textual or numerical—must conform to a strictly typed, immutable Pydantic contract. Unstructured text is never passed directly to critical execution nodes.
3. **Resilience to External Degradation:** Public financial APIs and commercial LLM endpoints are inherently fragile: they experience rate limits, latency spikes, breaking schema modifications, and intermittent outages. The system architecture must guarantee operational continuity through local fallbacks and offline mock providers.
4. **Deterministic Auditability:** Every decision path—from individual indicator values to cross-agent debate logs and risk gate rejection rationale—must be deterministically recorded to enable post-execution auditing.

---

## 4.2 Layered System Architecture

FinAgent adopts a five-tier layered architecture, as illustrated in Figure 4.1.

![Figure 4.1: High-level layered architecture of FinAgent, detailing the separation between Data Ingestion, Multi-Agent Intelligence, Deterministic Risk Gate, Execution Engine, and Presentation Layers.](figures/fig_architecture.png){width=90%}

The five architectural layers function as follows:

1. **Public Data Ingestion and Validation Layer:** Interfaces with external public endpoints (SEC EDGAR, FRED, Yahoo Finance, web news feeds). Ingests raw XML, JSON, and CSV payloads, validates timestamps, strips look-ahead data, and hydrates normalized Pydantic data models.
2. **Specialist Multi-Agent Intelligence Layer:** Houses the four domain analyst agents. Each agent couples an internal deterministic mathematical calculator with a semantic LLM inference module operating behind a unified provider abstraction.
3. **Portfolio Synthesis & Deterministic Risk Gate Layer:** Houses the Portfolio Manager agent (synthesizing agent signals into proposed target weights $w_t$) and the independent, deterministic Risk Gate (evaluating parametric VaR, CVaR, drawdown limits, and single-position boundaries without LLM override).
4. **Simulated Paper Trading and Persistence Layer:** Executes approved target weights against a virtual capital ledger, simulating order execution, accounting for bid-ask slippage and transaction commissions, and persisting portfolio state to in-memory stores or MongoDB.
5. **Presentation and Service Layer:** Exposes the underlying system state via a multi-tab interactive web interface (Streamlit Glassy Dashboard V2) and RESTful microservice endpoints (FastAPI).

---

## 4.3 Repository Structure and Package Decomposition

The codebase of FinAgent (~16,200 lines of Python across production code, test suites, and operational scripts) is organized into a clean, modular directory structure depicted in Figure 4.2.

![Figure 4.2: Structured modular package and file organization of the FinAgent repository.](figures/fig_repo.png){width=90%}

The responsibilities of the primary repository packages are:

- **`finagent/core/`:** System-wide foundations, including Pydantic-based environment settings (`config.py`) and rotating structured console/file logging (`logging.py`).
- **`finagent/data/`:** Public data ingestion clients, rate-limit handlers, document chunking utilities, financial metrics, and synthetic offline datasets (`TECH_ALPHA`, `FIN_BETA`, `HEALTH_GAMMA`).
- **`finagent/agents/`:** Specialist analyst agents (`fundamental.py`, `technical.py`, `sentiment.py`, `macro.py`), the synthesizing portfolio manager (`portfolio_manager.py`), prompt templates, LLM provider abstractions (`llm.py`), and the state machine orchestrator (`orchestrator.py`).
- **`finagent/risk/`:** Pure Python deterministic risk management engine (`gate.py`), implementing closed-form parametric VaR, CVaR, historical drawdown, and proportional rescaling calculations.
- **`finagent/portfolio/`:** Virtual fund accounting, order generation blotter, slippage and fee friction models (`engine.py`), walk-forward backtesting harness (`backtester.py`), and persistence layers (`persistence.py`).
- **`finagent/api/`:** FastAPI service factory and REST route definitions (`main.py`, `routes/health.py`, `routes/portfolio.py`).
- **`finagent/dashboard/`:** Streamlit interactive interface (`app.py`, `views/`, `styles.py`), featuring glassmorphic UI components, Plotly visualization charts, and scenario analysis widgets.
- **`tests/`:** Comprehensive test suite mirroring the package structure, containing 98 automated unit and integration tests.

---

## 4.4 Data Flow Architecture

Information flow through FinAgent progresses from raw public data to validated trade execution orders. Figure 4.3 presents the Level-1 Data Flow Diagram (DFD).

![Figure 4.3: Level-1 Data Flow Diagram (DFD) illustrating external entities, core operational processes, and intermediate data stores.](figures/fig_dfd.png){width=90%}

The operational data flow follows four discrete processing stages:

- **Process 1.0 (Ingest & Filter Public Data):** Raw market data, filings, news headlines, and macro series are ingested from external public sources. Records are filtered against current evaluation timestamp $t_{\text{decision}}$, rejecting any data point where $t_{\text{avail}} > t_{\text{decision}}$. Validated data is cached in the Market & Macro Data Store.
- **Process 2.0 (Execute Specialist Agent Analysis):** The four specialist agents independently retrieve filtered data records. The Fundamental Agent computes accounting metrics; the Technical Agent computes price momentum indicators; the Sentiment Agent computes FinBERT polarity scores; and the Macro Agent computes economic change rates. Structured reports are emitted to the Analyst Reports Store.
- **Process 3.0 (Synthesize Target Portfolio & Enforce Risk Gate):** The Portfolio Manager aggregates the four specialist reports, computes consensus and disagreement scores, and formulates proposed target weights $w_t$. The Risk Gate intercepts $w_t$, computes parametric VaR, CVaR, and drawdowns. If constraints are satisfied, an `APPROVE` signal is emitted. If breached, a `REVISE` signal with a rescaling factor $\gamma$ triggers a feedback loop back to the PM. If unapproved after 3 attempts, a 100% cash fallback is triggered.
- **Process 4.0 (Simulate Paper Trading & Update Ledger):** Approved target weights are reconciled against current holdings. The execution engine computes delta shares, applies transaction commissions and slippage costs, updates the virtual cash ledger, and persists portfolio state for dashboard visualization and API consumption.

---

## 4.5 Stateful Orchestrator Workflow and Graph Topology

In the conceptual design phase, the orchestration of multi-agent debate was modeled as a directed acyclic graph (DAG) with cyclic feedback loops, aligning with LangGraph workflow principles. In the production implementation, **FinAgent implements a custom deterministic Python state machine** (`FinAgentOrchestrator` in `finagent/agents/orchestrator.py`). 

*Note on Implementation Architecture:* The external `langgraph` package is not included as an installed dependency; rather, the state machine implements an explicit, graph-structured node topology that guarantees identical deterministic execution while maintaining zero third-party graph dependency overhead and full compatibility with a future LangGraph migration.

Figure 4.4 delineates the state machine workflow and node transitions.

![Figure 4.4: State machine workflow of the FinAgent Orchestrator, detailing sequential node transitions, PM synthesis, and the closed-loop Risk Gate revision cycle.](figures/fig_workflow.png){width=90%}

The orchestrator executes across the following discrete nodes:

1. **`fundamental_node`:** Ingests SEC filings and financial statements, computes accounting ratios, performs dense RAG retrieval, and generates the `FundamentalReport`.
2. **`technical_node`:** Ingests OHLCV historical price bars, computes RSI, MACD, EMAs, and realized volatility, evaluates indicator regimes, and generates the `TechnicalReport`.
3. **`sentiment_node`:** Ingests timestamped headlines, executes FinBERT classification and LLM catalyst extraction, and generates the `SentimentReport`.
4. **`macro_node`:** Ingests FRED series, computes rate-of-change metrics, evaluates liquidity conditions, and generates the `MacroReport`.
5. **`portfolio_manager_node`:** Receives reports from all four specialist nodes, computes inter-agent conviction and directional disagreement, and formulates proposed target portfolio weights $w_t^{\text{proposed}}$ subject to $\sum |w_i| \le 1.0$ and $w_{\text{cash}} \ge \text{MIN\_CASH\_WEIGHT}$.
6. **`risk_gate_node`:** Evaluates $w_t^{\text{proposed}}$ against historical asset returns. If all risk constraints (VaR, CVaR, MaxDD, Single-Position Weight) pass, transitions to `risk_gate_approved`. If any constraint fails and `revision_count < MAX_REVISIONS` (default: 3), calculates rescaling factor $\gamma$, appends violation diagnostics, and loops back to `portfolio_manager_node`.
7. **`risk_fallback_cash`:** If `revision_count >= MAX_REVISIONS` without achieving compliance, the orchestrator aborts dangerous allocations and overrides portfolio weights to $100\%$ cash ($w_{\text{cash}} = 1.0, w_i = 0$).

---

## 4.6 Temporal Integrity and Zero Look-Ahead Filtration

A fatal flaw in many quantitative AI trading models is **look-ahead bias** (data snooping). If an agent predicting equity performance on January 1, 2024, observes an SEC 10-K filing that was not formally published to the SEC EDGAR system until February 15, 2024, the resulting evaluation is fatally compromised.

FinAgent enforces **strict temporal integrity** through a formal filtration architecture depicted in Figure 4.5.

![Figure 4.5: Temporal integrity and information filtration architecture, enforcing zero look-ahead bias across historical simulation steps.](figures/fig_temporal.png){width=90%}

Formally, let $T = \{t_1, t_2, \dots, t_K\}$ represent the sequence of rebalancing decision timestamps. For any decision timestamp $t_k$, the accessible information universe $\mathcal{F}_{t_k}$ is strictly bounded by:

$$\mathcal{F}_{t_k} = \left\{ D \in \mathcal{D}_{\text{all}} \mid t_{\text{availability}}(D) \le t_k \right\}$$

- **Market Price Series:** At simulation timestamp $t_k$, the technical agent can only observe closing price bars $P_s$ where $s \le t_k$. Future prices $P_{s > t_k}$ are masked.
- **SEC Corporate Filings:** The fundamental agent cannot index filings based on the fiscal period end date (e.g., Q4 ending December 31). It must index filings based strictly on the **SEC EDGAR acceptance timestamp** $t_{\text{accepted}}$.
- **Macroeconomic Indicators:** Macroeconomic series (GDP, Non-Farm Payrolls, CPI) are subject to significant reporting lags and revisions. The macro agent can only observe historical releases whose public release date $t_{\text{release}} \le t_k$.

Any attempt by an agent or data provider to query data where $t_{\text{avail}} > t_k$ triggers an immediate validation exception, guaranteeing clean, reproducible backtests.

---

## 4.7 Data Contracts and Relational Schemas

Inter-agent communication and state persistence are governed by strict Pydantic schemas. Figure 4.6 displays the Entity-Relationship and data contract structure.

![Figure 4.6: Entity-Relationship (ER) and Pydantic data contract diagram detailing schema relationships across signals, reports, risk assessments, and portfolio states.](figures/fig_er.png){width=90%}

Key Pydantic models defined in `finagent/agents/schemas.py`, `finagent/risk/gate.py`, and `finagent/portfolio/models.py` include:

- **`AgentSignal`:** Encapsulates the output of a single analyst agent:
  - `signal: float` ($\in [-1.0, 1.0]$, where $-1.0$ is strong sell, $0.0$ is neutral, $+1.0$ is strong buy);
  - `confidence: float` ($\in [0.0, 1.0]$);
  - `reasoning: str` (semantic textual explanation);
  - `metrics: Dict[str, Any]` (deterministic quantitative values).
- **`PortfolioManagerProposal`:** Emitted by the Portfolio Manager:
  - `target_weights: Dict[str, float]` (proposed asset weights);
  - `conviction_score: float` (aggregate weighted conviction);
  - `disagreement_index: float` (standard deviation / divergence across agent signals);
  - `synthesis_rationale: str` (structured debate explanation).
- **`RiskAssessment`:** Emitted by the deterministic Risk Gate:
  - `decision: Literal["APPROVE", "REVISE"]`;
  - `var_95: float` (portfolio 95% Parametric VaR);
  - `cvar_95: float` (portfolio 95% Expected Shortfall);
  - `max_drawdown: float` (observed peak-to-trough drawdown);
  - `violations: List[str]` (specific textual diagnostic of breached limits);
  - `revision_factor: Optional[float]` (rescaling multiplier $\gamma \in [0.10, 0.85]$).
- **`Order` and `PortfolioState`:** Track virtual execution orders (action, shares, execution price, commission, slippage) and cumulative fund equity ($NAV$, cash balance, asset positions).

---

## 4.8 UML Sequence Interactions

Figure 4.7 details the sequence of synchronous and asynchronous message exchanges during a complete investment research cycle.

![Figure 4.7: UML Sequence Diagram depicting inter-component message exchange during an end-to-end investment research and rebalancing cycle.](figures/fig_sequence.png){width=90%}

The interaction sequence unfolds across seven sequential phases:
1. **Invocation:** The user or scheduled runner triggers `orchestrator.run_cycle(symbols, as_of_date)`.
2. **Data Acquisition:** The orchestrator dispatches asynchronous retrieval requests to `DataIngestionLayer`, returning filtered `MarketData`, `SECFilings`, `NewsItems`, and `MacroSeries`.
3. **Analyst Dispatch:** The orchestrator invokes the four specialist agents concurrently. Each agent executes deterministic math locally and requests qualitative synthesis from the `LLMProvider`.
4. **Target Weight Proposal:** The `PortfolioManager` compiles the reports, checks initial weight bounds, and transmits `PortfolioManagerProposal` to the `RiskGate`.
5. **Deterministic Risk Evaluation:** The `RiskGate` computes portfolio risk metrics against historical return matrices. If violations exist, it returns `RiskAssessment(decision="REVISE", revision_factor=γ)` to the PM. The PM rescales weights and re-submits.
6. **Order Execution:** Upon receiving `RiskAssessment(decision="APPROVE")`, the orchestrator forwards approved weights to the `PaperTradingEngine`.
7. **State Persistence:** The execution engine computes delta shares, deducts fees and slippage, updates cash reserves, and saves `PortfolioState` to the persistence store.

---

## 4.9 LLM Provider Abstraction Layer

To ensure complete resilience against external vendor lock-in, API deprecations, or network failures, all LLM interactions in FinAgent are encapsulated behind the `LLMProvider` abstract base class defined in `finagent/agents/llm.py`. 

Figure 4.8 illustrates the LLM provider abstraction architecture.

![Figure 4.8: LLM Provider Abstraction architecture, illustrating unified interfaces, schema guidance, JSON repair, and deterministic fallback paths.](figures/fig_llm.png){width=90%}

The core interface is defined in **Listing 4.1**:

**Listing 4.1: Abstract LLM Provider Interface (`finagent/agents/llm.py`)**
```python
class LLMProvider(ABC):
    @abstractmethod
    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        """Generate structured data conforming strictly to response_model."""
        pass
```

The system provides concrete implementations for multiple operational contexts:
- **`GeminiLLMProvider`:** Connects to Google's Gemini API via the official OpenAI-compatible endpoint (`https://generativelanguage.googleapis.com/v1beta/openai`). Configured with `gemini-2.5-flash` by default.
- **`OpenAICompatibleLLMProvider`:** Interfaces with any OpenAI-compatible server (OpenAI GPT-4o, Groq, local Ollama, vLLM) using `httpx.Client` with `response_format={"type": "json_object"}`.
- **`CallableMockLLMProvider`:** Returns user-defined deterministic mock responses for unit testing and CI/CD pipelines.
- **`UnconfiguredLLMProvider`:** Raised when API keys are absent, triggering automatic graceful degradation into deterministic rule-based analyst reports (`degraded_mode = True`).

### Robust JSON Schema Parsing and Repair
Commercial LLMs frequently wrap JSON responses in markdown code fences (` ```json ... ``` `) or encapsulate payloads inside arbitrary top-level wrapper keys (e.g., `{"result": { ... }}`). FinAgent implements robust JSON cleaning pipelines that:
1. Strip leading and trailing markdown formatting (`strip_code_fences`);
2. Inspect the JSON root object and automatically unwrap single-key wrapper dictionaries if the inner dictionary matches the target Pydantic fields;
3. Append an explicit JSON schema hint to the system prompt to guide autoregressive decoding.

---

## 4.10 System Deployment and Runtime Topology

FinAgent is designed to operate seamlessly across three primary deployment topologies: local development, continuous integration, and containerized server execution. Figure 4.9 illustrates the deployment architecture.

![Figure 4.9: Containerized deployment topology and process runtime architecture for local, server, and CI/CD environments.](figures/fig_deployment.png){width=90%}

- **Process Isolation:** The web interface (Streamlit, port `8501`) and the REST API microservice (FastAPI/Uvicorn, port `8000`) run as independent, decoupled processes sharing common core libraries and database stores.
- **Persistence Flexibility:** System state can be persisted to an ephemeral in-memory dictionary (for tests and quick local exploration) or a durable MongoDB database instance (for multi-cycle historical research).
- **Environment Isolation:** Development dependencies and secrets are strictly managed via Python virtual environments (`.venv`) and `.env` files, completely isolated from system-wide libraries.

---

## 4.11 Key Architectural Trade-offs and Design Decisions

The development of FinAgent required several critical architectural trade-offs, summarized in Table 4.1.

**Table 4.1: Critical Architectural Trade-offs and Engineering Rationale**

| Design Area | Selected Architecture | Alternative Considered | Engineering Rationale & Justification |
| :--- | :--- | :--- | :--- |
| **Orchestration** | Custom Deterministic Python State Machine | Heavyweight Frameworks (LangGraph, CrewAI, AutoGen) | Eliminates fragile third-party dependencies, ensures 100% deterministic revision cycles, simplifies unit test mocking, and retains direct compatibility with future LangGraph ports. |
| **Risk Enforcement** | Deterministic Python Gate (No LLM Override) | LLM Risk Analyst Persona with soft prompt checks | Guarantees mathematical adherence to hard risk boundaries; completely immunizes the portfolio against hallucinated risk metrics or prompt drift. |
| **Market Data** | Yahoo Finance (`yfinance`) with Caching | Paid Institutional Feeds (Bloomberg / Refinitiv) | Zero financial barrier to entry; enables open academic reproducibility across global student and research teams. |
| **Sentiment Model** | `ProsusAI/finbert` with Deterministic Fallback | Monolithic General-Purpose LLM (e.g. GPT-4 only) | FinBERT is explicitly fine-tuned on financial phraseology, provides calibrated class probabilities, and can run locally without cloud API costs. |
| **Risk Mathematics** | Closed-Form Parametric VaR & CVaR | Monte Carlo Historical Simulation | Extremely fast computation (< 1 ms), zero stochastic variance across repeated runs, and mathematically tractable gradient for proportional weight rescaling. |

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```
