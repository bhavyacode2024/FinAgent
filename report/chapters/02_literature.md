# Chapter 2: Literature Review and Theoretical Foundations

## 2.1 Evolution of Quantitative Portfolio Management

The systematic allocation of capital across financial assets has undergone profound theoretical and computational evolution over the past seven decades. The foundation of modern quantitative portfolio construction was established by Harry Markowitz in his seminal work on Modern Portfolio Theory (MPT) (Markowitz, 1952). Markowitz formalized the trade-off between expected investment return and portfolio risk, defining risk as the variance of portfolio returns:

$$\min_{w} \quad \frac{1}{2} w^T \Sigma w - \lambda w^T \mu \quad \text{subject to} \quad \sum_{i=1}^N w_i = 1, \quad w_i \ge 0$$

where $w \in \mathbb{R}^N$ represents the vector of portfolio weights, $\Sigma \in \mathbb{R}^{N \times N}$ is the asset return covariance matrix, $\mu \in \mathbb{R}^N$ is the vector of expected asset returns, and $\lambda$ is a risk-tolerance parameter. Markowitz demonstrated that because asset price fluctuations are not perfectly correlated ($\rho_{ij} < 1$), an investor can construct an "efficient frontier" of portfolios that maximize expected return for a given level of variance, or equivalently, minimize variance for a target expected return.

Subsequent decades expanded this foundation. William Sharpe introduced the Capital Asset Pricing Model (CAPM) (Sharpe, 1964), decomposing asset risk into non-diversifiable systematic market risk ($\beta$) and idiosyncratic firm-specific risk ($\alpha$):

$$\mathbb{E}[R_i] = R_f + \beta_i (\mathbb{E}[R_m] - R_f)$$

Fischer Black and Robert Litterman (Black & Litterman, 1992) resolved practical instability issues in Markowitz optimization—where minor estimation errors in $\mu$ produce extreme, un-investable portfolio weights—by proposing a Bayesian framework that blends passive market equilibrium returns with subjective, confidence-weighted investor views. Concurrently, Eugene Fama and Kenneth French (Fama & French, 1993, 2015) expanded single-factor models into multi-factor asset pricing models, establishing that empirical equity returns are systematically driven by firm size (SMB: Small Minus Big), value characteristics (HML: High Minus Low book-to-market), profitability (RMW), and investment conservatism (CMA).

While these classical quantitative frameworks possess mathematical elegance, they share a critical limitation: they operate exclusively on structured, historical numerical data. They possess zero native capacity to digest qualitative textual narratives, management earnings guidance, regulatory filings, or breaking geopolitical news that fundamentally alter future asset return distributions before such impacts manifest in historical price series.

---

## 2.2 Quantitative Risk Management: Theory and Mathematics of Tail Risk

The management of portfolio risk requires quantifying not only average dispersion (standard deviation or variance) but specifically *tail risk*—the probability and magnitude of severe, non-normal downside losses.

### 2.2.1 Value at Risk (VaR)
Value at Risk (VaR) is the industry standard benchmark metric for measuring financial risk (Jorion, 2006). For a given portfolio, time horizon $\Delta t$, and confidence level $(1 - \alpha)$ (typically $\alpha = 0.05$ for $95\%$ confidence), the Value at Risk represents the threshold dollar loss or percentage return loss such that the probability of experiencing a loss greater than or equal to $VaR_{\alpha}$ over $\Delta t$ is exactly $\alpha$:

$$\mathbb{P}(L \ge VaR_{\alpha}) = \alpha \quad \iff \quad VaR_{\alpha} = \inf \{ l \in \mathbb{R} \mid F_L(l) \ge 1 - \alpha \}$$

where $L = - \Delta V$ represents the portfolio loss (the negative change in portfolio value) and $F_L(l) = \mathbb{P}(L \le l)$ is the cumulative distribution function of losses.

Under the parametric assumption that portfolio returns $R_p = w^T R$ follow a continuous distribution with mean $\mu_p$ and volatility $\sigma_p = \sqrt{w^T \Sigma w}$, the parametric Value at Risk at confidence level $(1 - \alpha)$ over time horizon $\Delta t$ is computed analytically as:

$$VaR_{\alpha} = - \left( \mu_p \Delta t + z_{\alpha} \sigma_p \sqrt{\Delta t} \right)$$

where $z_{\alpha} = \Phi^{-1}(\alpha)$ is the standard normal critical value. For a one-tailed $95\%$ confidence level ($\alpha = 0.05$), $z_{0.05} \approx -1.64485$. For zero-mean daily returns ($\mu_p \approx 0$), this simplifies to:

$$VaR_{0.95} = 1.64485 \cdot \sigma_p \sqrt{\Delta t}$$

### 2.2.2 Theoretical Shortcomings of VaR and Coherent Risk Measures
Despite its widespread adoption in Basel regulatory capital accords, Value at Risk exhibits severe theoretical deficiencies, formalized by Artzner et al. (1999). A mathematically rigorous risk measure $\rho: \mathcal{X} \to \mathbb{R}$ must satisfy the four axioms of a *coherent risk measure*:

1. **Translation Invariance:** $\rho(X + c) = \rho(X) - c$ for all $c \in \mathbb{R}$.
2. **Subadditivity:** $\rho(X_1 + X_2) \le \rho(X_1) + \rho(X_2)$. Merging portfolios cannot increase aggregate risk.
3. **Positive Homogeneity:** $\rho(\lambda X) = \lambda \rho(X)$ for all $\lambda \ge 0$.
4. **Monotonicity:** If $X_1 \le X_2$ almost surely, then $\rho(X_1) \ge \rho(X_2)$.

Value at Risk **violates subadditivity** for non-normal or heavy-tailed distributions. Under skewed or fat-tailed distributions common in financial crises, a combined portfolio can exhibit a higher VaR than the sum of its individual sub-portfolio VaRs ($VaR(X_1 + X_2) > VaR(X_1) + VaR(X_2)$), creating perverse incentives against portfolio diversification. Furthermore, VaR is completely insensitive to the severity of losses beyond the $(1 - \alpha)$ quantile; it states the cutoff threshold but provides zero information regarding whether losses in the tail are moderate or catastrophic.

### 2.2.3 Conditional Value at Risk (CVaR / Expected Shortfall)
To resolve the theoretical defects of VaR, Rockafellar and Uryasev (2000) introduced Conditional Value at Risk (CVaR), also termed Expected Shortfall (ES). CVaR is defined as the conditional expectation of portfolio loss given that the loss has exceeded the Value at Risk threshold:

$$CVaR_{\alpha} = \mathbb{E}[L \mid L \ge VaR_{\alpha}] = \frac{1}{\alpha} \int_0^{\alpha} VaR_{1 - u}(L) \, du$$

Under a parametric normal distribution with portfolio volatility $\sigma_p$, CVaR possesses a closed-form solution:

$$CVaR_{\alpha} = \mu_p + \sigma_p \frac{\phi(z_{\alpha})}{\alpha}$$

where $\phi(\cdot)$ is the standard normal probability density function. For $\alpha = 0.05$:

$$\frac{\phi(-1.64485)}{0.05} = \frac{0.103136}{0.05} \approx 2.0627$$

Hence, for daily normal returns with zero mean:

$$CVaR_{0.95} \approx 2.0627 \cdot \sigma_p$$

Conditional Value at Risk is mathematically proven to be a coherent risk measure, satisfying subadditivity across all distribution classes. It captures the true expected magnitude of extreme black-swan events.

![Figure 2.1: Mathematical illustration of Value at Risk (VaR) and Conditional Value at Risk (CVaR / Expected Shortfall) on a portfolio loss distribution tail.](figures/fig_var_illustration.png){width=90%}

### 2.2.4 Maximum Drawdown and Asset Concentration Metrics
In addition to distribution quantiles, real-world portfolio risk management requires tracking path-dependent and structural concentration metrics:

1. **Maximum Drawdown (MaxDD):** Measures the maximum observed peak-to-trough decline in cumulative portfolio net asset value (NAV) over a time horizon $[0, T]$:
$$DD_t = \frac{\max_{s \in [0, t]} NAV_s - NAV_t}{\max_{s \in [0, t]} NAV_s}, \quad MaxDD = \max_{t \in [0, T]} DD_t$$
2. **Herfindahl-Hirschman Concentration Index (HHI):** Measures structural concentration across asset weights:
$$HHI = \sum_{i=1}^N w_i^2$$
An equally-weighted portfolio of $N$ assets yields $HHI = \frac{1}{N}$, whereas a fully concentrated single-asset portfolio yields $HHI = 1.0$.

---

## 2.3 Natural Language Processing in Finance

Financial textual data possesses unique linguistic characteristics: specialized accounting terminology, dense numerical reporting, ambiguous corporate euphemisms, and asymmetric sentiment impact (bad news typically impacts market volatility far more severely than good news).

Early financial NLP relied on bag-of-words and rule-based sentiment dictionaries. Loughran and McDonald (2011) demonstrated that general-purpose NLP lexicons (such as the Harvard Psycholinguistic Dictionary) severely misclassify financial disclosures. For example, general lexicons classify standard accounting terms such as "tax," "cost," "depreciation," "liability," and "foreign" as negative sentiment words, leading to biased document scores. Loughran and McDonald curated a domain-specific financial sentiment lexicon that became the quantitative standard for dictionary-based document scoring.

The introduction of the Transformer architecture (Vaswani et al., 2017) and Bidirectional Encoder Representations from Transformers (BERT) revolutionized financial text processing. Dogu Araci (2019) introduced **FinBERT**, pre-training BERT on financial corpora and fine-tuning on Financial PhraseBank. FinBERT achieved state-of-the-art accuracy in classifying financial sentences into three distinct sentiment probabilities: positive, negative, and neutral:

$$\hat{y} = \text{Softmax}(W \cdot h_{[\text{CLS}]} + b) \in \mathbb{R}^3$$

Subsequent efforts extended Transformers to massive parameter scales. Wu et al. (2023) developed **BloombergGPT**, a 50-billion parameter decoder-only model trained on a 363-billion token proprietary financial dataset alongside general web text. BloombergGPT demonstrated superior performance on financial NLP benchmarks. However, BloombergGPT remains a closed, proprietary model inaccessible to the broader academic research community. To democratize financial foundation models, Yang et al. (2023) introduced **FinGPT**, an open-source framework emphasizing low-rank parameter-efficient fine-tuning (LoRA) of open-weights models (such as LLaMA) on dynamic financial data streams.

Concurrently, **Retrieval-Augmented Generation (RAG)** (Lewis et al., 2020) emerged as the primary mechanism for grounding generative models in verified corporate disclosures. Rather than relying on an LLM's parametric memory—which cannot observe filings released post-training—RAG chunks SEC 10-K and 10-Q documents, indexes them using dense vector embeddings (e.g., FAISS or cosine-similarity vector stores), retrieves the top-$k$ relevant chunks for a user query, and conditions the LLM's response on explicit document citations.

---

## 2.4 Multi-Agent Systems, Debate Topologies, and Reasoning in Finance

While individual LLMs can summarize text, complex financial decision-making requires reconciling conflicting viewpoints across distinct analytical disciplines. This has prompted the development of multi-agent architectures in artificial intelligence.

Du et al. (2023) and Liang et al. (2023) established that multi-agent debate significantly improves factual reasoning and mitigates individual hallucination. In multi-agent debate, distinct agent personas with divergent prompts, access to differing information subsets, or opposing optimization goals exchange arguments over multiple rounds. The synthesis of these debates consistently outperforms single-agent chain-of-thought (CoT) prompting (Wei et al., 2022) or ReAct reasoning-action loops (Yao et al., 2023).

In financial trading, recent literature has explored multi-agent frameworks:
- **TradingAgents (Xiao et al., 2024):** Evaluated collaborative multi-agent simulation for automated trading, demonstrating that role-specialized agents (e.g., macro analyst, technical analyst) produce more stable strategies than generic trading prompts.
- **FinMem (Yu et al., 2023):** Explored layered cognitive memory architectures for financial agents, allowing agents to retain long-term historical trading reflections.
- **StockAgent (Zhang et al., 2024):** Simulated market dynamics and trader interactions using multi-agent populations.

However, a critical vulnerability runs through existing academic multi-agent trading literature: **the lack of an independent deterministic risk gate**. In nearly all published multi-agent financial systems, the agents' final debate consensus is directly converted into trading orders. If the agents collectively succumb to collective hallucination, optimistic groupthink, or prompt injection, unconstrained trades are transmitted directly to the execution simulator. FinAgent explicitly addresses this critical deficiency by positioning an un-overridable, deterministic Python risk barrier between agent debate synthesis and portfolio order execution.

---

## 2.5 Institutional Tooling: Comparative Analysis of Goldman Sachs `gs-quant`

In enterprise investment banking and institutional asset management, specialized Python SDKs have been developed to expose institutional quantitative infrastructure. A prominent open-source example is **`gs-quant`**, maintained by Goldman Sachs.

During the architectural design phase of FinAgent, the team conducted an in-depth evaluation of `gs-quant` to assess whether it could serve as a core computational engine for our multi-agent framework. `gs-quant` provides Python abstractions for:
- Structuring and pricing complex OTC derivative instruments (swaps, swaptions, FX options);
- Calculating Greeks ($\Delta, \Gamma, \mathcal{V}, \Theta, \rho$) and institutional risk measures across global multi-asset books;
- Backtesting systematic derivative and factor strategies against Goldman Sachs proprietary risk models.

However, following technical evaluation, `gs-quant` was deliberately **rejected as a dependency** for FinAgent for several decisive architectural reasons:

1. **Institutional Credential Barrier:** The vast majority of computational capabilities in `gs-quant` require active, authenticated API keys connecting to Goldman Sachs' proprietary Marquee platform (`https://api.marquee.gs.com`). Marquee is a commercial, enterprise service requiring institutional billing and client access agreements, fundamentally violating FinAgent's core requirement of zero-cost, open academic reproducibility.
2. **Derivative and Fixed-Income Focus:** `gs-quant` is engineered primarily for pricing complex interest-rate derivatives, structured credit, and cross-currency products. FinAgent focuses on cash equities, ETFs, SEC corporate filings, and macro liquidity indicators, where derivative pricing engines introduce unnecessary overhead.
3. **Heavy Environmental Dependencies:** `gs-quant` introduces a sprawling graph of enterprise dependencies that complicate reproducible containerized deployment on student and commodity research hardware.

By contrasting `gs-quant` with FinAgent, the role of our framework is clarified: whereas `gs-quant` provides an institutional derivative pricing SDK tied to a closed banking portal, FinAgent provides an open, multi-agent reasoning and deterministic risk orchestration framework grounded in publicly available data.

---

## 2.6 Literature Feature Comparison Matrix

Table 2.1 provides a structured comparative analysis of FinAgent against existing academic and institutional frameworks across eight essential dimensions.

**Table 2.1: Systematic Comparison of FinAgent Against Academic and Institutional Frameworks**

| Dimension | Classical MPT (Markowitz, 1952) | Black-Litterman (1992) | Institutional SDKs (`gs-quant`) | Single-Agent FinLLM (BloombergGPT) | Academic Multi-Agent (TradingAgents) | **FinAgent (This Project)** |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Data Ingestion** | Numerical Prices only | Prices + Analyst Views | Proprietary Marquee API | Structured + Unstructured | Web News / Scraped text | **Public Heterogeneous (SEC, FRED, Yahoo, News)** |
| **Separation of Math & LLM** | Pure Math (No LLM) | Pure Math (No LLM) | Pure Math (No LLM) | None (LLM does all) | None (LLM does all) | **Strict (Deterministic Python vs. LLM Reasoning)** |
| **Temporal Integrity Enforcement** | Assumed | Assumed | User-dependent | Prone to pre-training leak | Prone to prompt leakage | **Strict Filtering ($\mathcal{F}_t = \{D_i \mid t_{\text{avail}} \le t\}$)** |
| **Deterministic Risk Gate** | Quadratic bounds | Linear bounds | Institutional Risk Engine | None (Soft prompt) | None (Soft prompt) | **Independent Hard Gate (VaR, CVaR, MaxDD, Cash)** |
| **Multi-Agent Debate Protocol** | None | None | None | None | Agent-to-Agent Debate | **Stateful Graph Debate + Closed Revision Loop** |
| **Execution Simulation Engine** | Frictionless | Frictionless | Institutional execution | Frictionless | Simplified broker | **Paper-Trading (Slippage, Cost BPS, Fractional)** |
| **Corporate SEC RAG Integration** | No | No | No | Parametric memory | Limited | **Modular Dense RAG with Document Citations** |
| **Open Reproducibility** | High (Open Math) | High (Open Math) | Low (Marquee Key required) | Low (Proprietary Weights) | Moderate (Code open) | **100% Offline Passing (Zero Paid API Required)** |

---

## 2.7 Identified Research Gaps and FinAgent's Contributions

Based on the survey of prior literature, three critical research gaps were identified:

- **Gap 1: The Arithmetic Reliability Paradox in Financial LLMs.** Existing generative AI frameworks in finance delegate quantitative computations to LLM text generation, leading to numerical errors and non-verifiable outputs. FinAgent bridges this gap by enforcing deterministic calculation modules for all ratios, indicators, and risk metrics.
- **Gap 2: The Absence of Hard Risk Enforcement in Agentic Systems.** Published multi-agent trading models allow LLMs to directly dictate final portfolio execution without mathematical safety gates. FinAgent bridges this gap by introducing an independent, deterministic Risk Gate with automatic iterative rescaling feedback and defensive cash fallback.
- **Gap 3: Fragility and High Cost of Academic Financial Testbeds.** Academic AI trading prototypes often fail when cloud APIs change, require expensive subscriptions, or depend on proprietary data feeds. FinAgent bridges this gap by providing an offline-capable, fully tested, modular Python platform that operates seamlessly across mock, local, and commercial LLM providers.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```
