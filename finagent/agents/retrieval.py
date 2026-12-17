"""Retrieval interface for corporate filing chunks (10-K, 10-Q, 8-K).

Defines the contract for retrieving timestamped regulatory filing passages
without coupling the Fundamental Agent to a specific vector database implementation.
"""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field, field_validator


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class FilingSnippet(BaseModel):
    """A timestamped passage retrieved from a public corporate filing."""

    source_id: str = Field(
        ...,
        min_length=1,
        description="Unique citation identifier (e.g., '0000320193-24-000106#item1a-p2')",
    )
    symbol: str = Field(..., min_length=1, description="Company ticker symbol")
    filing_type: str = Field(
        ..., min_length=1, description="SEC form type (e.g., '10-K', '10-Q', '8-K')"
    )
    fiscal_period: str = Field(
        ..., min_length=1, description="Reporting period covered (e.g., 'FY2024', 'Q3-2024')"
    )
    filing_date: datetime = Field(
        ...,
        description="Public availability timestamp (UTC) when the filing was published",
    )
    section: Optional[str] = Field(
        default=None, description="Filing section (e.g., 'Item 1A. Risk Factors', 'Item 7. MD&A')"
    )
    excerpt: str = Field(
        ..., min_length=1, description="Verbatim text passage from the filing"
    )

    @field_validator("filing_date")
    @classmethod
    def normalize_filing_date(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class FilingRetriever(ABC):
    """Abstract interface for retrieving relevant corporate filing passages."""

    @abstractmethod
    def retrieve(
        self,
        symbol: str,
        query: str,
        as_of: datetime,
        top_k: int = 5,
    ) -> list[FilingSnippet]:
        """Retrieve up to `top_k` filing passages for `symbol` published on or before `as_of`.

        Args:
            symbol: Company ticker symbol.
            query: Search query terms.
            as_of: Simulated decision timestamp $t$. Any filing with
                `filing_date > as_of` must be excluded to prevent look-ahead bias.
            top_k: Maximum number of passages to return.

        Returns:
            List of `FilingSnippet` objects ordered by relevance.
        """


class InMemoryFilingRetriever(FilingRetriever):
    """Lightweight in-memory retriever for unit tests and pre-loaded filing passages.

    Enforces strict point-in-time filtering (`filing_date <= as_of`) and basic
    keyword overlap scoring.
    """

    def __init__(self, snippets: Optional[list[FilingSnippet]] = None) -> None:
        self._snippets: list[FilingSnippet] = list(snippets or [])

    def add_snippets(self, snippets: list[FilingSnippet]) -> None:
        """Register additional filing snippets in memory."""
        self._snippets.extend(snippets)

    def retrieve(
        self,
        symbol: str,
        query: str,
        as_of: datetime,
        top_k: int = 5,
    ) -> list[FilingSnippet]:
        if top_k <= 0:
            return []

        cutoff = _ensure_utc(as_of)
        target_symbol = symbol.strip().upper()
        query_terms = {
            token.lower()
            for token in query.replace(",", " ").split()
            if len(token.strip()) >= 3
        }

        eligible: list[tuple[int, FilingSnippet]] = []
        for snippet in self._snippets:
            if snippet.symbol.strip().upper() != target_symbol:
                continue
            if snippet.filing_date > cutoff:
                # Strictly exclude future filings to prevent look-ahead bias
                continue

            haystack = f"{snippet.section or ''} {snippet.excerpt}".lower()
            score = sum(1 for term in query_terms if term in haystack)
            eligible.append((score, snippet))

        # Sort by keyword overlap descending, then by most recent filing_date
        eligible.sort(key=lambda item: (item[0], item[1].filing_date), reverse=True)
        return [item[1] for item in eligible[:top_k]]
