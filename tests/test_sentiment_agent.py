"""Unit tests for the FinAgent Sentiment Agent, FinBERT model interface,
news deduplication, point-in-time filtering, and fallback behavior.
"""

from datetime import datetime, timezone

import numpy as np
from pydantic import ValidationError
import pytest

from finagent.agents import (
    CallableMockLLMProvider,
    DeterministicTestFinBERTModel,
    NewsArticleItem,
    SentimentAgent,
    SentimentAnalysisInput,
    SentimentModelUnavailableError,
    SentimentScoreDistribution,
    preprocess_and_deduplicate_news,
)


def _sample_test_articles() -> list[NewsArticleItem]:
    """Synthetic news items clearly marked with `is_test_fixture=True`."""
    return [
        NewsArticleItem(
            article_id="SYNTH-NEWS-101",
            symbol="SYNTH",
            published_at=datetime(2025, 2, 10, 14, 30, 0, tzinfo=timezone.utc),
            source="SYNTHETIC_TEST_FEED_A",
            headline="SYNTH Corp reports record Q4 earnings beat and raised guidance",
            article_text=(
                "[TEST FIXTURE] Quarterly revenue beat consensus estimates with strong "
                "enterprise subscription growth."
            ),
            is_test_fixture=True,
        ),
        # Syndicated duplicate of SYNTH-NEWS-101 published 10 minutes later with different ID
        NewsArticleItem(
            article_id="SYNTH-NEWS-102-DUP",
            symbol="SYNTH",
            published_at=datetime(2025, 2, 10, 14, 40, 0, tzinfo=timezone.utc),
            source="SYNTHETIC_TEST_FEED_B",
            headline="  SYNTH Corp reports record Q4 earnings beat and raised guidance ",
            article_text=(
                "[TEST FIXTURE] Quarterly revenue beat consensus estimates with strong "
                "enterprise subscription growth."
            ),
            is_test_fixture=True,
        ),
        NewsArticleItem(
            article_id="SYNTH-NEWS-103",
            symbol="SYNTH",
            published_at=datetime(2025, 2, 12, 9, 15, 0, tzinfo=timezone.utc),
            source="SYNTHETIC_TEST_FEED_A",
            headline="Analysts upgraded SYNTH target price citing cloud demand",
            article_text="[TEST FIXTURE] Institutional research note highlighted strong backlog.",
            is_test_fixture=True,
        ),
        # Future article published AFTER the simulated decision time (2025-02-15)
        NewsArticleItem(
            article_id="SYNTH-NEWS-999-FUTURE",
            symbol="SYNTH",
            published_at=datetime(2025, 2, 20, 12, 0, 0, tzinfo=timezone.utc),
            source="SYNTHETIC_TEST_FEED_A",
            headline="Future regulatory lawsuit announced in late February",
            article_text="[TEST FIXTURE] This article must be excluded as of 2025-02-15.",
            is_test_fixture=True,
        ),
    ]


# ---------------------------------------------------------------------------
# 1. FinBERT Score Distribution Validation Tests
# ---------------------------------------------------------------------------


def test_sentiment_score_distribution_validation() -> None:
    """Verify probabilities sum to 1.0, net_score = pos - neg, and invalid sums fail."""
    dist = SentimentScoreDistribution.from_probabilities(
        positive=0.70, negative=0.10, neutral=0.20
    )
    assert np.isclose(dist.positive, 0.70)
    assert np.isclose(dist.negative, 0.10)
    assert np.isclose(dist.neutral, 0.20)
    assert np.isclose(dist.net_score, 0.60)
    assert dist.dominant_label == "positive"

    # Probabilities not summing to 1.0 must raise ValidationError
    with pytest.raises(ValidationError, match="must sum to 1.0"):
        SentimentScoreDistribution(
            positive=0.80,
            negative=0.50,
            neutral=0.20,
            net_score=0.30,
            dominant_label="positive",
        )


# ---------------------------------------------------------------------------
# 2. Timestamp Filtering & News Deduplication Tests
# ---------------------------------------------------------------------------


def test_preprocess_deduplicates_and_excludes_future_articles() -> None:
    """Verify syndicated duplicates and future articles after `as_of` are removed."""
    articles = _sample_test_articles()
    # Add an exact article_id duplicate as well
    articles.append(articles[0])

    result = preprocess_and_deduplicate_news(
        symbol="SYNTH",
        articles=articles,
        as_of=datetime(2025, 2, 15, 0, 0, 0, tzinfo=timezone.utc),
    )

    # 5 input articles -> 1 future excluded, 2 duplicates removed -> 2 unique retained
    assert result.future_articles_excluded == 1
    assert result.duplicates_removed == 2
    assert len(result.articles) == 2
    assert [a.article_id for a in result.articles] == [
        "SYNTH-NEWS-101",
        "SYNTH-NEWS-103",
    ]


# ---------------------------------------------------------------------------
# 3. FinBERT Interface + LLM Contextual Synthesis & Citation Sanitization
# ---------------------------------------------------------------------------


def test_sentiment_agent_combines_finbert_and_llm_and_strips_fake_citations() -> None:
    """Verify FinBERT scores are separated from LLM interpretation and fake IDs are removed."""
    finbert = DeterministicTestFinBERTModel()
    mock_llm = CallableMockLLMProvider(
        name="mock_sentiment_llm",
        response_payload={
            "event_and_catalyst_summary": "Q4 earnings beat and subsequent analyst upgrade.",
            "financial_relevance_assessment": "Material positive earnings surprise with raised guidance.",
            "identified_catalysts": ["Q4 revenue beat", "Raised full-year guidance"],
            "identified_headwinds": [],
            "cited_article_ids": [
                "SYNTH-NEWS-101",
                "SYNTH-NEWS-103",
                "INVENTED-ARTICLE-ID-777",  # Must be stripped!
            ],
            "signal": "BULLISH",
            "confidence": 0.85,
            "uncertainty_level": "LOW",
            "uncertainty_reasons": [],
        },
    )

    agent = SentimentAgent(sentiment_model=finbert, llm_provider=mock_llm)
    report = agent.analyze(
        SentimentAnalysisInput(
            symbol="SYNTH",
            as_of=datetime(2025, 2, 15, 0, 0, 0, tzinfo=timezone.utc),
            articles=_sample_test_articles(),
        )
    )

    # Verify fixture tracking and deduplication audit
    assert report.contains_test_fixtures is True
    assert report.aggregate_sentiment.analyzed_article_count == 2
    assert report.aggregate_sentiment.scored_article_count == 2
    assert report.aggregate_sentiment.duplicates_removed == 1
    assert report.aggregate_sentiment.future_articles_excluded == 1

    # Both retained articles have positive keywords -> positive=0.80, negative=0.05 -> net_score=0.75
    assert np.isclose(report.aggregate_sentiment.mean_positive or 0.0, 0.80)
    assert np.isclose(report.aggregate_sentiment.mean_negative or 0.0, 0.05)
    assert np.isclose(report.aggregate_sentiment.mean_net_score or 0.0, 0.75)
    assert report.aggregate_sentiment.deterministic_sentiment_signal == "BULLISH"

    # Verify fabricated citation was stripped
    assert "INVENTED-ARTICLE-ID-777" not in report.event_interpretation.cited_article_ids
    assert report.event_interpretation.cited_article_ids == [
        "SYNTH-NEWS-101",
        "SYNTH-NEWS-103",
    ]
    assert any("Removed unverified article citation" in w for w in report.warnings)


# ---------------------------------------------------------------------------
# 4. Unavailable FinBERT Model & Unavailable LLM Fallback Tests
# ---------------------------------------------------------------------------


def test_unavailable_finbert_and_unavailable_llm_degrade_gracefully() -> None:
    """Verify agent preserves news provenance without fabricating scores when models fail."""
    unavailable_finbert = DeterministicTestFinBERTModel(
        raise_error=SentimentModelUnavailableError(
            "Local ProsusAI/finbert weights not found in offline test environment."
        )
    )
    agent = SentimentAgent(sentiment_model=unavailable_finbert)

    report = agent.analyze(
        SentimentAnalysisInput(
            symbol="SYNTH",
            as_of=datetime(2025, 2, 15, 0, 0, 0, tzinfo=timezone.utc),
            articles=_sample_test_articles(),
        )
    )

    assert report.sentiment_model_degraded is True
    assert report.llm_degraded is True
    assert report.aggregate_sentiment.analyzed_article_count == 2
    assert report.aggregate_sentiment.scored_article_count == 0
    assert report.aggregate_sentiment.mean_positive is None
    assert report.aggregate_sentiment.deterministic_sentiment_signal == "INSUFFICIENT_DATA"
    assert report.event_interpretation.signal == "INSUFFICIENT_DATA"
    assert report.event_interpretation.uncertainty_level == "HIGH"
    assert len(report.supporting_sources) == 2


def test_empty_news_list_returns_insufficient_data() -> None:
    """Verify empty article list returns INSUFFICIENT_DATA with HIGH uncertainty."""
    agent = SentimentAgent(sentiment_model=DeterministicTestFinBERTModel())
    report = agent.analyze(
        SentimentAnalysisInput(
            symbol="SYNTH",
            as_of=datetime(2025, 2, 15, 0, 0, 0, tzinfo=timezone.utc),
            articles=[],
        )
    )

    assert report.aggregate_sentiment.analyzed_article_count == 0
    assert report.aggregate_sentiment.deterministic_sentiment_signal == "INSUFFICIENT_DATA"
    assert report.event_interpretation.signal == "INSUFFICIENT_DATA"
    assert report.event_interpretation.uncertainty_level == "HIGH"
