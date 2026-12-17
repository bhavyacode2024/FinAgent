# FinAgent: A Live Multi-Agent AI Framework for Public-Data-Driven Investment Research and Paper Trading {.unnumbered}

\vspace{2cm}

**A Capstone Project Report Submitted in Partial Fulfillment of the Requirements for the Degree of**

**BACHELOR OF TECHNOLOGY**  
in  
**COMPUTER SCIENCE AND ENGINEERING**  
(Specialization in Artificial Intelligence and Machine Learning)

\vspace{1.5cm}

*Submitted by:*

| Student Name | Registration / Roll Number |
| :--- | :--- |
| **Bhavya Gupta** | `[REGISTRATION NO. 1]` |
| **Ishaan Mehra** | `[REGISTRATION NO. 2]` |
| **Ayush R. Kourav** | `[REGISTRATION NO. 3]` |

\vspace{1.5cm}

*Under the Guidance of:*  
**[PROJECT GUIDE NAME]**  
[Designation of Guide]  
Department of Computer Science and Engineering  

\vspace{1.5cm}

**DEPARTMENT OF COMPUTER SCIENCE AND ENGINEERING**  
**FACULTY OF ENGINEERING AND TECHNOLOGY**  
**SRM UNIVERSITY DELHI-NCR, SONEPAT, HARYANA – 131029**  
**ACADEMIC YEAR: 2025–2026**

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Bonafide Certificate {.unnumbered}

This is to certify that the project report entitled **"FinAgent: A Live Multi-Agent AI Framework for Public-Data-Driven Investment Research and Paper Trading"** is the bonafide work carried out by:

- **Bhavya Gupta** (`[REGISTRATION NO. 1]`)
- **Ishaan Mehra** (`[REGISTRATION NO. 2]`)
- **Ayush R. Kourav** (`[REGISTRATION NO. 3]`)

students of the Department of Computer Science and Engineering, SRM University Delhi-NCR, Sonepat, Haryana, in partial fulfillment of the requirements for the award of the degree of **Bachelor of Technology in Computer Science and Engineering with Specialization in Artificial Intelligence and Machine Learning** during the academic year 2025–2026.

It is certified that all corrections and suggestions indicated for internal assessment have been incorporated into this report. The project has not formed the basis for the award of any other degree, diploma, associateship, or fellowship to any candidate in this or any other university.

\vspace{2.5cm}

---------------------------------------- \hfill ----------------------------------------  
**[PROJECT GUIDE NAME]** \hfill **[HEAD OF DEPARTMENT NAME]**  
Project Supervisor \hfill Head of the Department  
Department of Computer Science & Engineering \hfill Department of Computer Science & Engineering  
SRM University Delhi-NCR, Sonepat \hfill SRM University Delhi-NCR, Sonepat  

\vspace{2cm}

**Internal Examiner:** \underline{\hspace{5cm}} \hfill **Date:** \underline{\hspace{3cm}}  

\vspace{1cm}

**External Examiner:** \underline{\hspace{5cm}} \hfill **Date:** \underline{\hspace{3cm}}  

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Declaration {.unnumbered}

We hereby declare that this project report entitled **"FinAgent: A Live Multi-Agent AI Framework for Public-Data-Driven Investment Research and Paper Trading"** is an authentic record of our own research and engineering work carried out under the supervision and guidance of **[PROJECT GUIDE NAME]**, Department of Computer Science and Engineering, SRM University Delhi-NCR, Sonepat.

We confirm that:
1. The analytical framework, software architecture, data pipelines, deterministic risk control algorithms, and user interfaces described in this report were developed and implemented by our team.
2. Direct quotations, algorithms, published research, open-source libraries, and academic source materials have been appropriately acknowledged and referenced in accordance with standard IEEE citation practices.
3. All empirical data presented as synthetic demonstrations are strictly derived from offline reproducible test fixtures and are honestly distinguished from live-market walk-forward evaluations.
4. This work has not been previously submitted, in whole or in part, for the award of any other academic degree, diploma, or certificate at SRM University Delhi-NCR or any other institution of higher learning.

\vspace{2.5cm}

----------------------------------------  
**Bhavya Gupta** (`[REGISTRATION NO. 1]`)  
Date: `[DATE]`  

\vspace{1cm}

----------------------------------------  
**Ishaan Mehra** (`[REGISTRATION NO. 2]`)  
Date: `[DATE]`  

\vspace{1cm}

----------------------------------------  
**Ayush R. Kourav** (`[REGISTRATION NO. 3]`)  
Date: `[DATE]`  

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Acknowledgements {.unnumbered}

The completion of this capstone research and engineering project has been an enriching intellectual journey made possible through the support, guidance, and encouragement of several esteemed individuals and institutions.

First and foremost, we express our profound gratitude to our project guide, **[PROJECT GUIDE NAME]**, Department of Computer Science and Engineering, SRM University Delhi-NCR, for continuous mentorship, insightful critiques, and unwavering encouragement throughout the conceptualization, system implementation, and empirical verification phases of FinAgent. Their rigorous academic standards and emphasis on algorithmic integrity were instrumental in shaping our research methodology.

We extend our sincere thanks to **[HEAD OF DEPARTMENT NAME]**, Head of the Department of Computer Science and Engineering, for providing the institutional support, laboratory infrastructure, and academic environment conducive to advanced artificial intelligence research.

We express our gratitude to the honorable **Vice Chancellor**, the **Dean of Academic Affairs**, and the administration of **SRM University Delhi-NCR, Sonepat**, for facilitating our technical education and providing an open, innovative curriculum.

We are deeply grateful to our departmental faculty members and technical staff whose foundational courses in machine learning, distributed systems, quantitative methods, and software engineering provided the theoretical and practical underpinnings required to execute a multi-agent framework of this complexity.

Finally, we convey our heartfelt appreciation to our parents and family members for their unconditional love, moral support, and patience throughout our B.Tech program. We also thank our peers and classmates for engaging discussions, critical feedback, and camaraderie during stressful debugging and review cycles.

\vspace{1.5cm}

**Bhavya Gupta**  
**Ishaan Mehra**  
**Ayush R. Kourav**  
*SRM University Delhi-NCR, Sonepat*

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Abstract {.unnumbered}

Modern financial market research demands the rapid synthesis of massive, highly heterogeneous public data streams—including SEC EDGAR corporate regulatory disclosures (10-K, 10-Q, 8-K), high-frequency and daily market price actions (OHLCV), continuous financial journalism, and macroeconomic indicators published by the Federal Reserve (FRED). While Large Language Models (LLMs) offer unprecedented textual understanding and semantic extraction capabilities, their naive deployment in quantitative finance suffers from critical failure modes: arithmetic hallucination, lack of deterministic risk enforcement, non-reproducibility, and vulnerability to look-ahead bias. 

This project introduces **FinAgent**, a modular, transparent, and reproducible multi-agent artificial intelligence framework engineered for public-data-driven investment research and virtual capital paper trading. FinAgent resolves fundamental tensions between probabilistic generative intelligence and rigorous financial decision-making through a strict architectural principle: *the separation of semantic reasoning from quantitative arithmetic*. 

The system decomposes financial analysis into four specialized domain agents: (i) a **Fundamental Agent** that computes audited accounting ratios (operating margins, free cash flow conversion, debt-to-equity) and extracts qualitative business drivers via Retrieval-Augmented Generation (RAG); (ii) a **Technical Agent** that computes deterministic momentum, trend, and volatility metrics (RSI, MACD, exponential moving averages, realized volatility) while employing an LLM to assess regime transitions; (iii) a **Sentiment Agent** that classifies timestamped news items using a specialized financial language model (`ProsusAI/finbert`) with LLM event-catalyst extraction; and (iv) a **Macro Agent** that calculates rates of change across macroeconomic series (Federal Funds Rate, CPI inflation, GDP, unemployment) to contextualize cross-asset liquidity conditions.

A central **Portfolio Manager (PM)** agent synthesizes cross-agent convictions, reconciles directional disagreements, and formulates target portfolio weights under explicit asset bounds. Crucially, the proposed allocations must pass an independent, fully deterministic **Risk Gate**. Operating without probabilistic LLM override, the Risk Gate evaluates parametric Value at Risk (VaR), Conditional Value at Risk (CVaR / Expected Shortfall), historical peak-to-trough drawdowns, single-position concentration limits, and minimum liquidity buffers. In the event of a constraint breach, the Risk Gate computes a proportional revision scaling factor and triggers an iterative debate cycle; if the allocation fails to reach compliance within three cycles, capital is automatically safeguarded into cash. 

The entire decision cycle executes against a local paper-trading engine that models realistic market frictions, including execution slippage and basis-point transaction fees, completely isolated from live capital accounts. In offline synthetic benchmark simulations comprising 4 sequential investment cycles, FinAgent executed with zero risk violations, recording a final portfolio equity of \$1,024,424.94 (+2.44% net return) against benchmark buy-and-hold (\$1,022,949.35, +2.29%) and equal-weight (\$1,022,379.99, +2.24%) strategies, while demonstrating superior capital turnover efficiency (0.466 vs. 0.901). Comprehensive unit testing (98 test suites, 100% offline passing status), architectural design patterns, an interactive Streamlit Glassy Dashboard V2, and a FastAPI operational service validate the end-to-end framework as a dependable, inspectable foundation for applied quantitative research.

**Keywords:** Multi-Agent AI Systems, Quantitative Finance, Deterministic Risk Gate, Large Language Models, Sentiment Analysis, Value at Risk, Paper Trading, Retrieval-Augmented Generation.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# List of Abbreviations {.unnumbered}

**Table 0.1: Nomenclature and Technical Abbreviations**

| Abbreviation | Expanded Form | Contextual Role in FinAgent |
| :--- | :--- | :--- |
| **API** | Application Programming Interface | External data ingestion and internal microservice communication |
| **AUM** | Assets Under Management | Total virtual portfolio equity managed by the simulated fund |
| **BPS** | Basis Points (1 bp = 0.01% = 0.0001) | Unit of measurement for transaction commission and slippage costs |
| **CAGR** | Compound Annual Growth Rate | Standardized annualized rate of investment return |
| **CI/CD** | Continuous Integration / Continuous Deployment | Automated testing and build verification pipelines |
| **CPI** | Consumer Price Index | Headline inflation indicator tracked by the Macro Agent via FRED |
| **CVaR** | Conditional Value at Risk (Expected Shortfall) | Average tail loss beyond the Value at Risk threshold at $(1-\alpha)$ |
| **DD** | Drawdown | Peak-to-trough percentage decline in portfolio equity value |
| **DFD** | Data Flow Diagram | Structured representation of information exchange across system boundaries |
| **EBITDA** | Earnings Before Interest, Taxes, Depreciation, & Amortization | Proxy for operational cash generation computed by Fundamental Agent |
| **EDGAR** | Electronic Data Gathering, Analysis, and Retrieval | SEC public repository for corporate 10-K, 10-Q, and 8-K filings |
| **EMA** | Exponential Moving Average | Weighted price trend filter placing greater emphasis on recent data |
| **EPS** | Earnings Per Share | Fundamental profitability metric evaluated across reporting periods |
| **FAISS** | Facebook AI Similarity Search | Vector indexing library for semantic dense document retrieval |
| **FCF** | Free Cash Flow | Operating cash flow minus capital expenditures ($OCF - CapEx$) |
| **FinBERT** | Financial Bidirectional Encoder Representations from Transformers | Domain-adapted BERT model fine-tuned for financial sentiment polarity |
| **FRED** | Federal Reserve Economic Data | Macroeconomic repository maintained by the St. Louis Federal Reserve |
| **GDP** | Gross Domestic Product | Aggregate economic output indicator ingested by the Macro Agent |
| **GUI** | Graphical User Interface | Interactive visualization layer implemented via Streamlit |
| **HHI** | Herfindahl-Hirschman Index | Quantitative metric measuring portfolio asset concentration |
| **HTML** | HyperText Markup Language | Structure of web documents and dashboard visual styling |
| **HTTP** | HyperText Transfer Protocol | Network transport protocol for RESTful API endpoints |
| **IEEE** | Institute of Electrical and Electronics Engineers | Technical standards and citation reference formatting format |
| **JSON** | JavaScript Object Notation | Structured data serialization format used across agent interfaces |
| **LLM** | Large Language Model | Generative foundation model for textual extraction and hypothesis synthesis |
| **MACD** | Moving Average Convergence Divergence | Trend-following momentum indicator calculated from EMAs |
| **MaxDD** | Maximum Drawdown | Maximum observed loss from a historical peak to a subsequent trough |
| **MVO** | Mean-Variance Optimization | Classical Markowitz portfolio construction framework |
| **NAV** | Net Asset Value | Net value of virtual fund assets minus outstanding liabilities |
| **NLP** | Natural Language Processing | Computational techniques for processing and interpreting unstructured text |
| **NPM** | Net Profit Margin | Ratio of net income to total revenue |
| **OCF** | Operating Cash Flow | Cash generated from core operational activities |
| **OHLCV** | Open, High, Low, Close, Volume | Standard discrete candlestick bar data for equity price series |
| **P/E** | Price-to-Earnings Ratio | Market price per share divided by annual earnings per share |
| **PM** | Portfolio Manager | Core synthesizing agent responsible for target weight allocations |
| **Pydantic** | Python Data Validation Library | Strict schema enforcement and type validation engine |
| **RAG** | Retrieval-Augmented Generation | Information retrieval coupled with LLM context grounding |
| **REST** | Representational State Transfer | Stateless architectural style for networked web APIs |
| **RSI** | Relative Strength Index | Bounded momentum oscillator measuring price velocity (0–100) |
| **SDLC** | Software Development Life Cycle | Structured methodology governing software design and implementation |
| **SEC** | Securities and Exchange Commission | US regulatory authority overseeing corporate disclosure compliance |
| **Sharpe** | Sharpe Ratio | Risk-adjusted return metric measuring excess return per unit of volatility |
| **SMA** | Simple Moving Average | Arithmetic mean of closing prices over a specified rolling window |
| **UI** | User Interface | Visual presentation and interactive control panel |
| **VaR** | Value at Risk | Maximum expected loss at a given confidence level over a time horizon |
| **XBRL** | eXtensible Business Reporting Language | Standardized XML-based format for corporate financial reporting |

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```
