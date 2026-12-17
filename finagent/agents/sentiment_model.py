"""FinBERT sentiment analysis interface, news deduplication, and deterministic aggregation.

Model Requirements & Fallback Behavior:
---------------------------------------
1. **Primary Financial Sentiment Classifier (`FinBERTSentimentModel`):**
   - Model Checkpoint: `ProsusAI/finbert` (Araci, 2019).
   - Runtime Dependencies: `transformers>=4.44.0` and `torch>=2.2.0`.
   - Lazy Loading: The Hugging Face tokenizer and model weights (~440 MB) are only
     loaded when `score_texts()` is invoked. Importing FinAgent or running offline
     unit tests never triggers network downloads.
   - Output Contract: For each news text (headline + body), outputs normalized
     softmax probabilities `(positive, negative, neutral)` summing to 1.0, plus
     `net_score = positive - negative` in [-1.0, 1.0].

2. **Fallback & Offline Testing Behavior:**
   - If `transformers`/`torch` are not installed or model weights cannot be loaded
     offline (`local_files_only=True` by default in offline environments),
     `FinBERTSentimentModel` raises `SentimentModelUnavailableError`.
   - `SentimentAgent` catches `SentimentModelUnavailableError`, sets
     `sentiment_model_degraded=True`, preserves the deduplicated and timestamp-validated
     news records with `scores=None`, sets `uncertainty_level="HIGH"`, and never
     fabricates FinBERT probability scores.
   - For deterministic offline unit testing without downloading `ProsusAI/finbert`,
     inject `DeterministicTestFinBERTModel`.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import logging
from typing import Callable, Literal, Optional

import numpy as np
from pydantic import BaseModel, Field, field_validator, model_validator

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class SentimentModelError(Exception):
    """Base exception for sentiment model errors."""


class SentimentModelUnavailableError(SentimentModelError):
    """Raised when FinBERT dependencies or model weights are unavailable."""


class SentimentScoreDistribution(BaseModel):
    """Positive, negative, and neutral probability distribution from FinBERT."""

    positive: float = Field(..., ge=0.0, le=1.0)
    negative: float = Field(..., ge=0.0, le=1.0)
    neutral: float = Field(..., ge=0.0, le=1.0)
    net_score: float = Field(
        ...,
        ge=-1.0,
        le=1.0,
        description="positive - negative in [-1.0, 1.0]",
    )
    dominant_label: Literal["positive", "negative", "neutral"]

    @model_validator(mode="after")
    def validate_probability_sum_and_net(self) -> "SentimentScoreDistribution":
        total = self.positive + self.negative + self.neutral
        if not np.isclose(total, 1.0, atol=1e-3):
            raise ValueError(
                f"Sentiment probabilities (positive={self.positive}, negative={self.negative}, "
                f"neutral={self.neutral}) must sum to 1.0 (got {total:.4f})."
            )
        expected_net = self.positive - self.negative
        if not np.isclose(self.net_score, expected_net, atol=1e-4):
            raise ValueError(
                f"net_score ({self.net_score}) must equal positive - negative ({expected_net})."
            )
        return self

    @classmethod
    def from_probabilities(
        cls, positive: float, negative: float, neutral: float
    ) -> "SentimentScoreDistribution":
        """Construct a validated distribution from raw probability values."""
        probs = np.array([positive, negative, neutral], dtype=np.float64)
        if (probs < 0.0).any() or np.isnan(probs).any():
            raise ValueError("Sentiment probabilities must be non-negative finite numbers.")
        total = float(probs.sum())
        if total <= 0.0:
            raise ValueError("Sum of sentiment probabilities must be > 0.")
        norm = probs / total
        pos, neg, neu = float(norm[0]), float(norm[1]), float(norm[2])
        labels: tuple[Literal["positive", "negative", "neutral"], ...] = (
            "positive",
            "negative",
            "neutral",
        )
        dom = labels[int(np.argmax(norm))]
        return cls(
            positive=pos,
            negative=neg,
            neutral=neu,
            net_score=pos - neg,
            dominant_label=dom,
        )


class NewsArticleItem(BaseModel):
    """Input financial news record with publication timestamp and provenance."""

    article_id: str = Field(
        ..., min_length=1, description="Unique article citation ID (e.g., 'NEWS-001')"
    )
    symbol: str = Field(..., min_length=1, description="Target company ticker symbol")
    published_at: datetime = Field(
        ..., description="UTC timestamp when the article was published"
    )
    source: str = Field(
        ..., min_length=1, description="Publisher or feed name (e.g., 'Reuters', 'SYNTH_FIXTURE')"
    )
    headline: str = Field(..., min_length=1, description="News headline")
    article_text: str = Field(..., min_length=1, description="Article body or summary text")
    url: Optional[str] = Field(default=None, description="Optional source URL")
    is_test_fixture: bool = Field(
        default=False,
        description="Explicitly marks synthetic/offline test fixtures so they are never confused with real news",
    )

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        clean = value.strip().upper()
        if not clean:
            raise ValueError("Symbol cannot be blank.")
        return clean

    @field_validator("published_at")
    @classmethod
    def normalize_published_at(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class ScoredNewsArticle(BaseModel):
    """Deduplicated, timestamp-validated news article paired with its FinBERT score."""

    article_id: str
    symbol: str
    published_at: datetime
    source: str
    headline: str
    article_text: str
    url: Optional[str] = None
    is_test_fixture: bool = False
    sentiment_scores: Optional[SentimentScoreDistribution] = None


class AggregateSentimentMetrics(BaseModel):
    """Deterministic aggregate FinBERT sentiment metrics across valid articles."""

    symbol: str
    analyzed_article_count: int = Field(..., ge=0)
    scored_article_count: int = Field(..., ge=0)
    duplicates_removed: int = Field(default=0, ge=0)
    future_articles_excluded: int = Field(default=0, ge=0)
    earliest_published_at: Optional[datetime] = None
    latest_published_at: Optional[datetime] = None

    mean_positive: Optional[float] = None
    mean_negative: Optional[float] = None
    mean_neutral: Optional[float] = None
    mean_net_score: Optional[float] = None

    positive_article_count: int = 0
    negative_article_count: int = 0
    neutral_article_count: int = 0

    deterministic_sentiment_signal: Literal[
        "BULLISH", "NEUTRAL", "BEARISH", "INSUFFICIENT_DATA"
    ]


class FinancialSentimentModel(ABC):
    """Abstract interface for financial text sentiment models (e.g., FinBERT)."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Identifier of the sentiment model."""

    @abstractmethod
    def score_texts(self, texts: list[str]) -> list[SentimentScoreDistribution]:
        """Compute (positive, negative, neutral) sentiment scores for each input text."""


class FinBERTSentimentModel(FinancialSentimentModel):
    """Hugging Face `ProsusAI/finbert` sentiment classifier with lazy loading."""

    def __init__(
        self,
        checkpoint: str = "ProsusAI/finbert",
        local_files_only: bool = True,
        max_length: int = 512,
    ) -> None:
        self.checkpoint = checkpoint
        self.local_files_only = local_files_only
        self.max_length = max_length
        self._tokenizer = None
        self._model = None

    @property
    def model_name(self) -> str:
        return f"finbert:{self.checkpoint}"

    def _ensure_loaded(self) -> None:
        if self._tokenizer is not None and self._model is not None:
            return
        try:
            import torch  # noqa: F401
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            self._tokenizer = AutoTokenizer.from_pretrained(
                self.checkpoint, local_files_only=self.local_files_only
            )
            self._model = AutoModelForSequenceClassification.from_pretrained(
                self.checkpoint, local_files_only=self.local_files_only
            )
            self._model.eval()
        except Exception as exc:
            raise SentimentModelUnavailableError(
                f"FinBERT model '{self.checkpoint}' could not be loaded "
                f"(local_files_only={self.local_files_only}): {exc}"
            ) from exc

    def score_texts(self, texts: list[str]) -> list[SentimentScoreDistribution]:
        if not texts:
            return []
        self._ensure_loaded()
        assert self._tokenizer is not None and self._model is not None

        import torch

        encoded = self._tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=self.max_length,
            return_tensors="pt",
        )
        with torch.no_grad():
            logits = self._model(**encoded).logits
            probs = torch.softmax(logits, dim=-1).cpu().numpy()

        id2label = {
            int(idx): str(label).lower()
            for idx, label in self._model.config.id2label.items()
        }

        distributions: list[SentimentScoreDistribution] = []
        for row in probs:
            label_map = {id2label[i]: float(row[i]) for i in range(len(row))}
            distributions.append(
                SentimentScoreDistribution.from_probabilities(
                    positive=label_map.get("positive", 0.0),
                    negative=label_map.get("negative", 0.0),
                    neutral=label_map.get("neutral", 0.0),
                )
            )
        return distributions


class DeterministicTestFinBERTModel(FinancialSentimentModel):
    """Offline test fixture implementation of `FinancialSentimentModel`.

    Clearly labeled as a test double so unit tests can verify positive, negative,
    and neutral FinBERT score handling without downloading a 440 MB checkpoint.
    """

    def __init__(
        self,
        score_fn: Optional[Callable[[str], SentimentScoreDistribution]] = None,
        raise_error: Optional[Exception] = None,
    ) -> None:
        self._score_fn = score_fn
        self._raise_error = raise_error

    @property
    def model_name(self) -> str:
        return "test_double_finbert_offline"

    def score_texts(self, texts: list[str]) -> list[SentimentScoreDistribution]:
        if self._raise_error is not None:
            raise self._raise_error
        if self._score_fn is not None:
            return [self._score_fn(t) for t in texts]

        results: list[SentimentScoreDistribution] = []
        for text in texts:
            lower = text.lower()
            if any(w in lower for w in ("beat", "record", "growth", "raised", "upgraded", "strong")):
                results.append(
                    SentimentScoreDistribution.from_probabilities(
                        positive=0.80, negative=0.05, neutral=0.15
                    )
                )
            elif any(w in lower for w in ("miss", "decline", "lawsuit", "downgraded", "shortfall", "loss")):
                results.append(
                    SentimentScoreDistribution.from_probabilities(
                        positive=0.06, negative=0.78, neutral=0.16
                    )
                )
            else:
                results.append(
                    SentimentScoreDistribution.from_probabilities(
                        positive=0.15, negative=0.15, neutral=0.70
                    )
                )
        return results


@dataclass(frozen=True)
class NewsPreprocessingResult:
    """Audit result of news timestamp filtering and deduplication."""

    articles: list[NewsArticleItem]
    duplicates_removed: int
    future_articles_excluded: int


def preprocess_and_deduplicate_news(
    symbol: str,
    articles: list[NewsArticleItem],
    as_of: datetime,
) -> NewsPreprocessingResult:
    """Filter news items by symbol and `published_at <= as_of`, then deduplicate.

    Deduplication removes:
    1. Duplicate `article_id` records.
    2. Syndicated/repeated articles with identical normalized `(headline, article_text)`
       content fingerprints, retaining the earliest published record.
    """
    cutoff = _ensure_utc(as_of)
    target_symbol = symbol.strip().upper()

    # Filter by target symbol first
    symbol_articles = [a for a in articles if a.symbol == target_symbol]

    # 1. Enforce point-in-time cutoff (published_at <= as_of)
    pit_articles: list[NewsArticleItem] = []
    future_excluded = 0
    for article in symbol_articles:
        if article.published_at <= cutoff:
            pit_articles.append(article)
        else:
            future_excluded += 1

    # Sort chronologically by published_at ascending so earliest publication wins deduplication
    pit_articles.sort(key=lambda a: (a.published_at, a.article_id))

    # 2. Deduplicate by article_id and normalized content hash
    seen_ids: set[str] = set()
    seen_fingerprints: set[str] = set()
    unique_articles: list[NewsArticleItem] = []
    duplicates_removed = 0

    for article in pit_articles:
        norm_text = " ".join(
            f"{article.headline.lower().strip()} || {article.article_text.lower().strip()}".split()
        )
        fingerprint = hashlib.sha256(norm_text.encode("utf-8")).hexdigest()

        if article.article_id in seen_ids or fingerprint in seen_fingerprints:
            duplicates_removed += 1
            continue

        seen_ids.add(article.article_id)
        seen_fingerprints.add(fingerprint)
        unique_articles.append(article)

    return NewsPreprocessingResult(
        articles=unique_articles,
        duplicates_removed=duplicates_removed,
        future_articles_excluded=future_excluded,
    )


def compute_aggregate_sentiment(
    symbol: str,
    scored_articles: list[ScoredNewsArticle],
    duplicates_removed: int,
    future_articles_excluded: int,
    bullish_threshold: float = 0.15,
    bearish_threshold: float = -0.15,
) -> AggregateSentimentMetrics:
    """Calculate deterministic aggregate sentiment scores from FinBERT article outputs."""
    n_total = len(scored_articles)
    earliest = scored_articles[0].published_at if n_total > 0 else None
    latest = scored_articles[-1].published_at if n_total > 0 else None

    valid_scores = [
        a.sentiment_scores for a in scored_articles if a.sentiment_scores is not None
    ]
    n_scored = len(valid_scores)

    if n_scored == 0:
        return AggregateSentimentMetrics(
            symbol=symbol.strip().upper(),
            analyzed_article_count=n_total,
            scored_article_count=0,
            duplicates_removed=duplicates_removed,
            future_articles_excluded=future_articles_excluded,
            earliest_published_at=earliest,
            latest_published_at=latest,
            deterministic_sentiment_signal="INSUFFICIENT_DATA",
        )

    mean_pos = float(np.mean([s.positive for s in valid_scores]))
    mean_neg = float(np.mean([s.negative for s in valid_scores]))
    mean_neu = float(np.mean([s.neutral for s in valid_scores]))
    mean_net = float(np.mean([s.net_score for s in valid_scores]))

    pos_count = sum(1 for s in valid_scores if s.dominant_label == "positive")
    neg_count = sum(1 for s in valid_scores if s.dominant_label == "negative")
    neu_count = sum(1 for s in valid_scores if s.dominant_label == "neutral")

    if mean_net >= bullish_threshold:
        det_signal: Literal["BULLISH", "NEUTRAL", "BEARISH", "INSUFFICIENT_DATA"] = "BULLISH"
    elif mean_net <= bearish_threshold:
        det_signal = "BEARISH"
    else:
        det_signal = "NEUTRAL"

    return AggregateSentimentMetrics(
        symbol=symbol.strip().upper(),
        analyzed_article_count=n_total,
        scored_article_count=n_scored,
        duplicates_removed=duplicates_removed,
        future_articles_excluded=future_articles_excluded,
        earliest_published_at=earliest,
        latest_published_at=latest,
        mean_positive=mean_pos,
        mean_negative=mean_neg,
        mean_neutral=mean_neu,
        mean_net_score=mean_net,
        positive_article_count=pos_count,
        negative_article_count=neg_count,
        neutral_article_count=neu_count,
        deterministic_sentiment_signal=det_signal,
    )
