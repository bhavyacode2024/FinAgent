# Chapter 5: Implementation: Data Layer and Specialist Analyst Agents

## 5.1 Core Configuration and Environment Management

At the core of FinAgent's operational architecture is a centralized, strongly typed configuration management system implemented in `finagent/core/config.py`. Built upon `pydantic-settings`, the `Settings` class provides declarative validation, type coercion, and environment variable loading while enforcing strict security boundaries.

**Listing 5.1: Centralized Configuration Schema (`finagent/core/config.py`)**
```python
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )
    
    # Capital & Execution Frictions
    INITIAL_VIRTUAL_CAPITAL: float = Field(default=1_000_000.0, ge=1_000.0)
    TRANSACTION_FEE_BPS: float = Field(default=10.0, ge=0.0)
    SLIPPAGE_BPS: float = Field(default=5.0, ge=0.0)
    
    # Portfolio Constraints
    MAX_POSITION_WEIGHT: float = Field(default=0.20, gt=0.0, le=1.0)
    MIN_CASH_WEIGHT: float = Field(default=0.05, ge=0.0, lt=1.0)
    
    # Deterministic Risk Limits
    MAX_DRAWDOWN_LIMIT: float = Field(default=0.15, gt=0.0, le=1.0)
    VAR_CONFIDENCE: float = Field(default=0.95, gt=0.5, lt=1.0)
    VAR_LIMIT: float = Field(default=0.08, gt=0.0)
    CVAR_LIMIT: float = Field(default=0.12, gt=0.0)
    
    # LLM & Storage Backends
    LLM_PROVIDER: str = Field(default="gemini")
    GEMINI_API_KEY: str = Field(default="")
    GEMINI_MODEL: str = Field(default="gemini-2.5-flash")
    PORTFOLIO_STORE_BACKEND: str = Field(default="auto") # auto | memory | mongodb
```

To eliminate test contamination—where developers' local `.env` API keys leak into automated unit tests—the test harness explicitly instantiates configuration using `Settings(_env_file=None)`. This guarantees total test isolation and offline reproducibility.

---

## 5.2 Public Data Ingestion Layer

FinAgent implements dedicated ingestion clients for each external public data source, located in the `finagent/data/` package.

### 5.2.1 Market Price Ingestion (`finagent/data/market.py`)
Market equity price series are ingested via `YahooMarketDataProvider` wrapping `yfinance`. Ingestion features include:
- **Price Bar Validation:** Ingests daily Open, High, Low, Close, and Volume (OHLCV) series, validating that $Low \le Open, Close \le High$ and $Volume \ge 0$.
- **Thread-Pool Parallelism:** In live multi-ticker research modes, ticker data is fetched concurrently using Python's `concurrent.futures.ThreadPoolExecutor`, reducing total data retrieval latency from ~12 seconds to under 2.5 seconds.
- **In-Memory Caching:** External API responses are cached with a configurable Time-To-Live (300 seconds default) to protect external servers from redundant polling during rapid dashboard user interactions.

### 5.2.2 Corporate Regulatory Filings (`finagent/data/sec.py`)
Corporate financial disclosures (10-K, 10-Q, 8-K) are retrieved from the SEC EDGAR public repository:
- **User-Agent Compliance:** All HTTP requests transmit custom compliant headers (`FinAgentResearchBot/1.0 (academic@srmist.edu.in)`) adhering strictly to SEC EDGAR Fair Access guidelines (under 10 requests per second).
- **Document Chunking:** Raw filing HTML/text is parsed, stripped of boilerplate XML tags, and split into semantically coherent chunks of 500–1,000 tokens with a 100-token sliding overlap.
- **Timestamp Integrity:** Every chunk is tagged with its official SEC EDGAR acceptance timestamp $t_{\text{accepted}}$, ensuring that un-filed corporate disclosures cannot be accessed retroactively in historical backtests.

### 5.2.3 Macroeconomic Indicators (`finagent/data/macro.py`)
Macroeconomic time series are ingested from the Federal Reserve Bank of St. Louis FRED database:
- **Core Series Ingested:** Federal Funds Effective Rate (`FEDFUNDS`), Consumer Price Index for All Urban Consumers (`CPIAUCSL`), Gross Domestic Product (`GDP`), and Civilian Unemployment Rate (`UNRATE`).
- **Frequency Normalization and Rate of Change:** FRED series report at divergent frequencies (daily, monthly, quarterly). The ingestion client aligns series through backward-filling (avoiding forward look-ahead) and computes trailing percentage rates of change:
$$\Delta \text{Macro}_t = \frac{X_t - X_{t-k}}{X_{t-k}}$$

### 5.2.4 Synthetic Offline Fixtures (`report/data/` and `finagent/data/fixtures.py`)
To ensure complete academic reproducibility without requiring network access, FinAgent bundles comprehensive offline synthetic fixtures:
- `TECH_ALPHA`: High-growth technology enterprise exhibiting strong revenue expansion (+25%), expanding operating margins (32%), high positive momentum, and low leverage.
- `FIN_BETA`: Large commercial banking institution exhibiting moderate revenue growth (+4%), stable net interest margins (24%), conservative leverage, and dividend stability.
- `HEALTH_GAMMA`: Healthcare and biotechnology enterprise exhibiting flat revenue growth (-1%), compressed operating margins (14%), and negative news sentiment.

---

## 5.3 Class Hierarchy and Object-Oriented Agent Design

All specialist analyst agents inherit from a common architectural pattern, illustrated in Figure 5.1.

![Figure 5.1: Class hierarchy and object-oriented structure of Specialist Analyst Agents and deterministic quantitative calculators.](figures/fig_classes.png){width=90%}

Each domain agent encapsulates:
1. An internal **Deterministic Quantitative Calculator** (`FundamentalMetricsCalculator`, `TechnicalIndicatorCalculator`, `SentimentScorer`, `MacroMetricEngine`) that computes verified numerical indicators.
2. An **LLM Reasoning Interface** (`LLMProvider`) that injects deterministic indicators and textual context into a structured prompt, parses JSON output, and returns an `AgentSignal`.

---

## 5.4 Fundamental Analyst Agent (`finagent/agents/fundamental.py`)

The Fundamental Agent evaluates corporate solvency, earnings quality, and qualitative business drivers.

### 5.4.1 Deterministic Accounting Metrics
The agent extracts balance sheet and income statement items to compute standardized accounting ratios:

1. **Operating Margin:**
$$\text{Operating Margin} = \frac{\text{Operating Income (EBIT)}}{\text{Total Revenue}}$$
2. **Free Cash Flow (FCF) Conversion:**
$$\text{FCF} = \text{Operating Cash Flow} - \text{Capital Expenditures}, \quad \text{FCF Conversion} = \frac{\text{FCF}}{\text{Operating Income}}$$
3. **Debt-to-Equity (D/E) Ratio:**
$$\text{Debt-to-Equity} = \frac{\text{Total Short-Term Debt} + \text{Total Long-Term Debt}}{\text{Total Stockholders' Equity}}$$
4. **Current Ratio (Liquidity):**
$$\text{Current Ratio} = \frac{\text{Total Current Assets}}{\text{Total Current Liabilities}}$$

### 5.4.2 Dense RAG Retrieval over Filing Chunks
To provide qualitative grounding, the agent queries an internal retrieval engine (`InMemoryFilingRetriever`, with optional FAISS dense indexing). Given a query regarding business risks or capital allocation, the retriever computes cosine similarity over document embeddings:

$$\text{Sim}(q, d_i) = \frac{e(q) \cdot e(d_i)}{\|e(q)\| \|e(d_i)\|}$$

The top-$k$ retrieved chunks are formatted with explicit section citations (e.g., `[SEC 10-K, Item 1A: Risk Factors, p. 42]`).

### 5.4.3 Prompt Structure and Output Validation
The prompt injects both deterministic ratios and retrieved filing excerpts, demanding a structured JSON response conforming to `FundamentalReport`:

**Listing 5.2: Fundamental Agent Output Schema (`finagent/agents/schemas.py`)**
```python
class FundamentalReport(BaseModel):
    symbol: str
    signal: float = Field(ge=-1.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    operating_margin: float
    fcf_conversion: float
    debt_to_equity: float
    qualitative_drivers: List[str]
    citations: List[str]
    reasoning: str
```

If the LLM is unconfigured, the agent falls back to a deterministic rules engine: if operating margin $> 0.20$ and debt-to-equity $< 1.5$, signal $= +0.6$; otherwise signal $= -0.4$.

---

## 5.5 Technical Analyst Agent (`finagent/agents/technical.py`)

The Technical Agent evaluates price momentum, trend stability, and volatility regimes.

### 5.5.1 Deterministic Indicator Suite (`finagent/agents/technical_indicators.py`)
All technical indicators are computed using pure vectorized `numpy` and `pandas` operations:

1. **Exponential Moving Average (EMA):**
$$EMA_t = \alpha \cdot P_t + (1 - \alpha) \cdot EMA_{t-1}, \quad \alpha = \frac{2}{N + 1}$$
where $N \in \{12, 26, 50, 200\}$.
2. **Relative Strength Index (RSI - 14 Period):**
Using Wilder's smoothing for average gain $U$ and average loss $D$:
$$RS = \frac{EMA_{14}(\max(0, \Delta P))}{EMA_{14}(\max(0, -\Delta P))}, \quad RSI = 100 - \frac{100}{1 + RS}$$
3. **Moving Average Convergence Divergence (MACD):**
$$\text{MACD Line} = EMA_{12}(P) - EMA_{26}(P)$$
$$\text{Signal Line} = EMA_9(\text{MACD Line}), \quad \text{Histogram} = \text{MACD Line} - \text{Signal Line}$$
4. **Realized Volatility ($\sigma_{20}$):**
$$\sigma_{20} = \sqrt{\frac{252}{19} \sum_{i=1}^{20} (r_i - \bar{r})^2}, \quad r_i = \ln\left(\frac{P_i}{P_{i-1}}\right)$$

### 5.5.2 Technical Regime Synthesis
The Technical Agent passes these numerical indicators to the LLM, prompting it to synthesize whether the asset resides in an oversold accumulation regime, a bullish trend-continuation regime, or an overbought distribution regime. The resulting signal $\in [-1.0, 1.0]$ is strictly bounded.

---

## 5.6 Sentiment Analyst Agent (`finagent/agents/sentiment.py`)

The Sentiment Agent processes high-volume market journalism and press releases to quantify investor sentiment.

### 5.6.1 FinBERT Polarity Scoring (`finagent/agents/sentiment_model.py`)
Headlines are classified using `ProsusAI/finbert`, a domain-adapted BERT model fine-tuned on financial text. For each headline $h_j$, the model outputs a three-class probability vector:
$$p(h_j) = \left[ p_{\text{pos}}, p_{\text{neg}}, p_{\text{neu}} \right], \quad \sum p_c = 1.0$$
The item-level polarity score is computed as:
$$s(h_j) = p_{\text{pos}} - p_{\text{neg}} \in [-1.0, 1.0]$$

For unit testing and lightweight environments, `DeterministicTestFinBERTModel` provides keyword-anchored deterministic scores without requiring GPU memory or heavy PyTorch downloads.

### 5.6.2 Aggregate Sentiment and Catalyst Synthesis
The overall sentiment score for an asset over $M$ timestamped news items is computed as a time-decayed weighted average:

$$S_{\text{aggregate}} = \frac{\sum_{j=1}^M e^{-\lambda (t - t_j)} s(h_j)}{\sum_{j=1}^M e^{-\lambda (t - t_j)}}$$

The agent then prompts the LLM to extract primary corporate catalysts (e.g., product releases, executive departures, legal settlements), outputting a structured `SentimentReport`.

---

## 5.7 Macroeconomic Analyst Agent (`finagent/agents/macro.py`)

The Macro Agent analyzes the broader economic environment to provide a top-down risk overlay.

The agent tracks four fundamental economic indicators:
- **Monetary Policy Stance:** Directional trend of the Federal Funds Rate ($\Delta \text{FedFunds}$). Rapid hikes indicate liquidity tightening; rate cuts indicate expansionary liquidity.
- **Inflationary Pressure:** Trailing 12-month change in CPI ($\Delta \text{CPI}$). High inflation erodes consumer purchasing power and pressures corporate margins.
- **Growth Momentum:** Real GDP quarter-over-quarter annualized growth rate.
- **Labor Market Health:** Monthly Civilian Unemployment Rate and trend.

The Macro Agent synthesizes these indicators into an overarching macroeconomic regime classification:
- `EXPANSIONARY`: Falling interest rates, positive GDP growth, moderate inflation;
- `STAGFLATIONARY`: Elevated inflation, rising interest rates, decelerating GDP;
- `CONTRACTIONARY`: High unemployment, falling GDP, defensive liquidity conditions;
- `NEUTRAL_MODERATE`: Balanced economic metrics.

The Macro Agent outputs a macroeconomic regime signal and liquidity multiplier that scales the aggregate market exposure of the portfolio.

---

## 5.8 Worked End-to-End Example: Signal Breakdown for `TECH_ALPHA`

To illustrate the concrete inputs and outputs generated by the four specialist agents, Table 5.1 provides the complete signal breakdown for the `TECH_ALPHA` synthetic asset during an offline evaluation cycle.

**Table 5.1: Complete Specialist Analyst Breakdown for Asset `TECH_ALPHA`**

| Analytical Dimension | Specialist Agent | Deterministic Inputs / Math | LLM Qualitative Synthesis | Output Signal & Confidence |
| :--- | :--- | :--- | :--- | :--- |
| **Fundamental Analysis** | Fundamental Agent | - Revenue Growth: $+25.2\%$ YoY<br>- Operating Margin: $32.4\%$<br>- FCF Conversion: $88.5\%$<br>- Debt-to-Equity: $0.45$ (Low) | "Enterprise displays exceptional pricing power, software-driven recurring revenue expansion, and pristine balance sheet liquidity." | **Signal: $+0.80$**<br>Confidence: $0.85$ |
| **Technical Analysis** | Technical Agent | - Closing Price: $\$152.40$<br>- 50-day SMA: $\$141.20$<br>- RSI (14-period): $58.4$ (Neutral-Bullish)<br>- MACD Histogram: $+1.24$ (Expanding)<br>- 20-day Realized Vol: $18.2\%$ | "Bullish trend structure confirmed. Asset trades above rising 50-day moving average with positive MACD momentum divergence." | **Signal: $+0.65$**<br>Confidence: $0.80$ |
| **Sentiment Analysis** | Sentiment Agent | - Ingested Headlines: 6 items<br>- FinBERT Polarity: $p_{\text{pos}}=0.78, p_{\text{neg}}=0.04$<br>- Aggregate Score: $+0.74$ | "Overwhelmingly positive coverage regarding enterprise cloud platform expansion and major commercial contract wins." | **Signal: $+0.75$**<br>Confidence: $0.90$ |
| **Macro Analysis** | Macro Agent | - Fed Funds Rate: $5.25\%$ (Flat)<br>- Trailing CPI: $3.1\%$ (Moderating)<br>- GDP Growth: $+2.1\%$<br>- Regime: `NEUTRAL_EXPANSION` | "Stable monetary environment with disinflationary momentum creates favorable liquidity backdrop for large-cap growth assets." | **Signal: $+0.40$**<br>Confidence: $0.70$ |

As demonstrated in Table 5.1, all four specialist agents produce aligned, highly positive signals for `TECH_ALPHA`, providing a clear basis for the Portfolio Manager to propose a high-conviction target allocation.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```
