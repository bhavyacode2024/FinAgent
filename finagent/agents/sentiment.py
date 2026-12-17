"""FinAgent Sentiment Analyst Agent.

Combines a domain-specific financial sentiment classifier (FinBERT) with
LLM-based event and catalyst contextualization while enforcing point-in-time
timestamps and news deduplication.
"""

from datetime import datetime, timezone
import json
import logging
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from finagent.agents.llm import (
    LLMError,
    LLMProvider,
    UnconfiguredLLMProvider,
)
from finagent.agents.sentiment_model import (
    AggregateSentimentMetrics,
    FinBERTSentimentModel,
    FinancialSentimentModel,
    NewsArticleItem,
    ScoredNewsArticle,
    SentimentModelError,
    compute_aggregate_sentiment,
    preprocess_and_deduplicate_news,
)

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class SentimentAnalysisInput(BaseModel):
    """Typed input schema for the Sentiment Agent."""

    symbol: str = Field(..., min_length=1, description="Target company ticker symbol")
    as_of: datetime = Field(
        ...,
        description="Simulated decision timestamp (UTC). Articles published after `as_of` are excluded.",
    )
    articles: list[NewsArticleItem] = Field(
        default_factory=list,
        description="Raw financial news items to filter, deduplicate, and analyze",
    )

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        clean = value.strip().upper()
        if not clean:
            raise ValueError("Symbol cannot be blank.")
        return clean

    @field_validator("as_of")
    @classmethod
    def normalize_as_of(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class EventRelevanceInterpretation(BaseModel):
    """Contextual interpretation of news events and catalysts.

    Strictly separated from FinBERT numerical sentiment scores.
    """

    event_and_catalyst_summary: str = Field(
        ..., min_length=1, description="Summary of key news events and corporate developments"
    )
    financial_relevance_assessment: str = Field(
        ...,
        min_length=1,
        description="Assessment of whether events are material, conditional, or transient",
    )
    identified_catalysts: list[str] = Field(
        default_factory=list, description="Positive catalysts identified in the news"
    )
    identified_headwinds: list[str] = Field(
        default_factory=list, description="Risks, controversies, or headwinds identified"
    )
    cited_article_ids: list[str] = Field(
        default_factory=list, description="Verified article_id references supporting the analysis"
    )
    signal: Literal["BULLISH", "NEUTRAL", "BEARISH", "INSUFFICIENT_DATA"] = Field(
        ..., description="Contextual sentiment signal"
    )
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Confidence score in [0.0, 1.0]"
    )
    uncertainty_level: Literal["LOW", "MODERATE", "HIGH"] = Field(
        ..., description="Uncertainty level based on news volume, model availability, and source quality"
    )
    uncertainty_reasons: list[str] = Field(
        default_factory=list, description="Explicit reasons for uncertainty"
    )


class SentimentAnalysisReport(BaseModel):
    """Structured output report from the Sentiment Agent.

    Separates `scored_articles` and `aggregate_sentiment` (FinBERT model scores)
    from `event_interpretation` (LLM contextual synthesis).
    """

    agent_name: str = "sentiment_agent"
    symbol: str
    as_of_timestamp: datetime
    contains_test_fixtures: bool = Field(
        ...,
        description="True if any analyzed article is marked `is_test_fixture=True`",
    )
    scored_articles: list[ScoredNewsArticle]
    aggregate_sentiment: AggregateSentimentMetrics
    event_interpretation: EventRelevanceInterpretation
    supporting_sources: list[str]
    sentiment_model_used: str
    llm_provider_used: str
    sentiment_model_degraded: bool = Field(
        default=False,
        description="True if FinBERT model was unavailable when scoring articles",
    )
    llm_degraded: bool = Field(
        default=False,
        description="True if LLM provider was unavailable and deterministic fallback was used",
    )
    warnings: list[str] = Field(default_factory=list)


SENTIMENT_SYSTEM_PROMPT = """You are the FinAgent Sentiment Analyst.
You receive timestamp-validated, deduplicated financial news articles along with their FinBERT sentiment scores.

STRICT RULES:
1. Do NOT alter or invent FinBERT numerical sentiment scores.
2. Evaluate the financial relevance of the news (whether the event is material, conditional, or noise).
3. Cite ONLY `article_id` values present in the input articles.
4. Reflect low article counts, conflicting headlines, or unavailable FinBERT scores in `uncertainty_level` and `uncertainty_reasons`.
5. Respond ONLY with a valid JSON object matching the EventRelevanceInterpretation schema."""


class SentimentAgent:
    """Sentiment research agent combining FinBERT classification with LLM event analysis."""

    def __init__(
        self,
        sentiment_model: Optional[FinancialSentimentModel] = None,
        llm_provider: Optional[LLMProvider] = None,
    ) -> None:
        self.sentiment_model: FinancialSentimentModel = (
            sentiment_model or FinBERTSentimentModel(local_files_only=True)
        )
        self.llm_provider: LLMProvider = llm_provider or UnconfiguredLLMProvider()

    def analyze(self, analysis_input: SentimentAnalysisInput) -> SentimentAnalysisReport:
        """Filter, deduplicate, score with FinBERT, and interpret financial news as of `as_of`."""
        warnings: list[str] = []
        as_of = analysis_input.as_of

        # 1. Point-in-time filtering and deduplication
        prep = preprocess_and_deduplicate_news(
            symbol=analysis_input.symbol,
            articles=analysis_input.articles,
            as_of=as_of,
        )
        unique_articles = prep.articles

        if prep.future_articles_excluded > 0:
            warnings.append(
                f"Excluded {prep.future_articles_excluded} article(s) published after "
                f"as_of={as_of.isoformat()} to prevent look-ahead bias."
            )
        if prep.duplicates_removed > 0:
            warnings.append(
                f"Removed {prep.duplicates_removed} duplicate/syndicated news article(s)."
            )

        contains_fixtures = any(a.is_test_fixture for a in unique_articles)
        if contains_fixtures:
            warnings.append(
                "Dataset contains test fixture articles (`is_test_fixture=True`)."
            )

        # 2. Score deduplicated articles with FinBERT model interface
        sentiment_model_degraded = False
        scored_articles: list[ScoredNewsArticle] = []

        if unique_articles:
            texts_to_score = [
                f"{a.headline.strip()}. {a.article_text.strip()}" for a in unique_articles
            ]
            try:
                distributions = self.sentiment_model.score_texts(texts_to_score)
                if len(distributions) != len(unique_articles):
                    raise SentimentModelError(
                        f"Expected {len(unique_articles)} sentiment distributions, "
                        f"got {len(distributions)}."
                    )
                for article, dist in zip(unique_articles, distributions):
                    scored_articles.append(
                        ScoredNewsArticle(
                            article_id=article.article_id,
                            symbol=article.symbol,
                            published_at=article.published_at,
                            source=article.source,
                            headline=article.headline,
                            article_text=article.article_text,
                            url=article.url,
                            is_test_fixture=article.is_test_fixture,
                            sentiment_scores=dist,
                        )
                    )
            except SentimentModelError as exc:
                logger.warning(
                    "Sentiment model '%s' unavailable for %s: %s",
                    self.sentiment_model.model_name,
                    analysis_input.symbol,
                    exc,
                )
                sentiment_model_degraded = True
                warnings.append(f"FinBERT sentiment model unavailable: {exc}")
                for article in unique_articles:
                    scored_articles.append(
                        ScoredNewsArticle(
                            article_id=article.article_id,
                            symbol=article.symbol,
                            published_at=article.published_at,
                            source=article.source,
                            headline=article.headline,
                            article_text=article.article_text,
                            url=article.url,
                            is_test_fixture=article.is_test_fixture,
                            sentiment_scores=None,
                        )
                    )

        # 3. Compute deterministic aggregate FinBERT metrics
        aggregate = compute_aggregate_sentiment(
            symbol=analysis_input.symbol,
            scored_articles=scored_articles,
            duplicates_removed=prep.duplicates_removed,
            future_articles_excluded=prep.future_articles_excluded,
        )

        allowed_article_ids = {a.article_id for a in scored_articles}
        supporting_sources = sorted(
            {f"{a.source} ({a.article_id})" for a in scored_articles}
        )

        # 4. Contextual LLM event relevance interpretation (with graceful fallback)
        llm_degraded = False
        if not scored_articles:
            warnings.append(
                f"No eligible news articles available for {analysis_input.symbol} at or before {as_of.isoformat()}."
            )
            interpretation = EventRelevanceInterpretation(
                event_and_catalyst_summary="No eligible news articles available as of decision timestamp.",
                financial_relevance_assessment="Insufficient news data to assess financial relevance.",
                identified_catalysts=[],
                identified_headwinds=[],
                cited_article_ids=[],
                signal="INSUFFICIENT_DATA",
                confidence=0.0,
                uncertainty_level="HIGH",
                uncertainty_reasons=["Zero eligible news articles as of decision timestamp."],
            )
        else:
            user_prompt = json.dumps(
                {
                    "symbol": analysis_input.symbol,
                    "as_of": as_of.isoformat(),
                    "aggregate_sentiment": aggregate.model_dump(mode="json"),
                    "scored_articles": [a.model_dump(mode="json") for a in scored_articles],
                },
                indent=2,
            )
            try:
                interpretation = self.llm_provider.generate_structured(
                    system_prompt=SENTIMENT_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    response_model=EventRelevanceInterpretation,
                )
                interpretation = self._sanitize_article_citations(
                    interpretation=interpretation,
                    allowed_ids=allowed_article_ids,
                    warnings=warnings,
                )
            except LLMError as exc:
                logger.info(
                    "Using deterministic sentiment fallback for %s (LLM '%s': %s)",
                    analysis_input.symbol,
                    self.llm_provider.provider_name,
                    exc,
                )
                llm_degraded = True
                warnings.append(f"LLM event interpretation fallback used: {exc}")
                interpretation = self._build_fallback_interpretation(
                    aggregate=aggregate,
                    scored_articles=scored_articles,
                    sentiment_model_degraded=sentiment_model_degraded,
                )

        return SentimentAnalysisReport(
            symbol=analysis_input.symbol,
            as_of_timestamp=as_of,
            contains_test_fixtures=contains_fixtures,
            scored_articles=scored_articles,
            aggregate_sentiment=aggregate,
            event_interpretation=interpretation,
            supporting_sources=supporting_sources,
            sentiment_model_used=self.sentiment_model.model_name,
            llm_provider_used=self.llm_provider.provider_name,
            sentiment_model_degraded=sentiment_model_degraded,
            llm_degraded=llm_degraded,
            warnings=warnings,
        )

    @staticmethod
    def _sanitize_article_citations(
        interpretation: EventRelevanceInterpretation,
        allowed_ids: set[str],
        warnings: list[str],
    ) -> EventRelevanceInterpretation:
        """Remove any fabricated article_id citations not present in the input news."""
        valid_ids: list[str] = []
        removed_ids: list[str] = []
        for aid in interpretation.cited_article_ids:
            if aid in allowed_ids:
                if aid not in valid_ids:
                    valid_ids.append(aid)
            else:
                removed_ids.append(aid)

        if removed_ids:
            warnings.append(
                f"Removed unverified article citation(s) from LLM output: {removed_ids}"
            )
        return interpretation.model_copy(update={"cited_article_ids": valid_ids})

    @staticmethod
    def _build_fallback_interpretation(
        aggregate: AggregateSentimentMetrics,
        scored_articles: list[ScoredNewsArticle],
        sentiment_model_degraded: bool,
    ) -> EventRelevanceInterpretation:
        """Build a transparent fallback interpretation when LLM service is unavailable."""
        reasons: list[str] = [
            "LLM service unavailable; event relevance derived from FinBERT score summary."
        ]
        if sentiment_model_degraded:
            reasons.append("FinBERT model unavailable; article sentiment scores could not be computed.")
        if aggregate.analyzed_article_count < 3:
            reasons.append(
                f"Low sample size ({aggregate.analyzed_article_count} unique article(s))."
            )

        if aggregate.scored_article_count > 0 and aggregate.mean_net_score is not None:
            summary = (
                f"Analyzed {aggregate.scored_article_count} unique news article(s): "
                f"{aggregate.positive_article_count} positive, "
                f"{aggregate.negative_article_count} negative, "
                f"{aggregate.neutral_article_count} neutral "
                f"(mean net FinBERT score: {aggregate.mean_net_score:+.3f})."
            )
            relevance = (
                "FinBERT base classification available; qualitative event materiality "
                "requires LLM synthesis."
            )
            conf = round(min(0.75, abs(aggregate.mean_net_score)), 2)
            uncertainty: Literal["LOW", "MODERATE", "HIGH"] = (
                "MODERATE" if aggregate.scored_article_count >= 3 else "HIGH"
            )
        else:
            summary = (
                f"Collected {aggregate.analyzed_article_count} unique news article(s), "
                "but FinBERT sentiment probabilities were unavailable."
            )
            relevance = "Unable to quantify sentiment or event materiality without model services."
            conf = 0.0
            uncertainty = "HIGH"

        catalysts = [
            f"[{a.article_id}] {a.headline}"
            for a in scored_articles
            if a.sentiment_scores and a.sentiment_scores.dominant_label == "positive"
        ]
        headwinds = [
            f"[{a.article_id}] {a.headline}"
            for a in scored_articles
            if a.sentiment_scores and a.sentiment_scores.dominant_label == "negative"
        ]

        return EventRelevanceInterpretation(
            event_and_catalyst_summary=summary,
            financial_relevance_assessment=relevance,
            identified_catalysts=catalysts,
            identified_headwinds=headwinds,
            cited_article_ids=[a.article_id for a in scored_articles],
            signal=aggregate.deterministic_sentiment_signal,
            confidence=conf,
            uncertainty_level=uncertainty,
            uncertainty_reasons=reasons,
        )
