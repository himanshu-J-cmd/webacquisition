"""
Content Filtering — Reduce noise in extracted markdown.

Strategies for filtering low-quality content and prioritizing relevant sections.
Works with Crawl4AI DefaultMarkdownGenerator for fit_markdown functionality.
"""

import logging
from typing import Optional, Any
from pydantic import BaseModel

from shared import logging as slog

logger = logging.getLogger(__name__)


class FilterStrategy(BaseModel):
    """Content filter configuration."""

    strategy_type: str  # "pruning" or "bm25"
    min_word_count: int = 10
    keep_tables: bool = True
    keep_code_blocks: bool = True
    keep_lists: bool = True


class PruningFilter(FilterStrategy):
    """Remove low-quality content (navigation, ads, boilerplate)."""

    strategy_type: str = "pruning"
    excluded_patterns: list[str] = [
        "cookie",
        "advertisement",
        "sidebar",
        "footer",
        "nav",
    ]

    def to_crawl4ai_config(self) -> dict[str, Any]:
        """Convert to Crawl4AI DefaultMarkdownGenerator config."""
        return {
            "min_word_count": self.min_word_count,
            "keep_tables": self.keep_tables,
            "keep_code_blocks": self.keep_code_blocks,
        }


class BM25Filter(FilterStrategy):
    """Relevance-based filtering using BM25 scoring."""

    strategy_type: str = "bm25"
    user_query: str
    bm25_threshold: float = 1.0

    def to_crawl4ai_config(self) -> dict[str, Any]:
        """Convert to Crawl4AI BM25ContentFilter config."""
        return {
            "user_query": self.user_query,
            "bm25_threshold": self.bm25_threshold,
        }


def create_pruning_filter(
    min_word_count: int = 10,
    keep_tables: bool = True,
    keep_code_blocks: bool = True,
) -> dict[str, Any]:
    """Create pruning filter config.

    Removes low-quality content while preserving structured data.

    Args:
        min_word_count: Minimum words per paragraph
        keep_tables: Preserve HTML tables
        keep_code_blocks: Preserve code blocks

    Returns:
        Config for Crawl4AI DefaultMarkdownGenerator
    """
    return {
        "strategy": "pruning",
        "min_word_count": min_word_count,
        "keep_tables": keep_tables,
        "keep_code_blocks": keep_code_blocks,
    }


def create_bm25_filter(
    user_query: str,
    bm25_threshold: float = 1.0,
) -> dict[str, Any]:
    """Create BM25 relevance filter config.

    Scores content against user query and keeps high-relevance sections.
    Best for: documentation, research, broad crawls.

    Args:
        user_query: Query to score content against
        bm25_threshold: Minimum score to keep content (0.0-10.0+)

    Returns:
        Config for Crawl4AI BM25ContentFilter

    Example:
        filter = create_bm25_filter(
            user_query="machine learning algorithms",
            bm25_threshold=1.5
        )
    """
    if not user_query or len(user_query.strip()) < 3:
        raise ValueError("user_query must be at least 3 characters")

    return {
        "strategy": "bm25",
        "user_query": user_query,
        "bm25_threshold": bm25_threshold,
    }


class FitMarkdownConfig(BaseModel):
    """Configuration for "fit" markdown generation (optimized length)."""

    max_words: Optional[int] = None
    strategy: str = "pruning"
    user_query: Optional[str] = None
    bm25_threshold: Optional[float] = None


def create_fit_markdown_config(
    max_words: Optional[int] = None,
    strategy: str = "pruning",
    user_query: Optional[str] = None,
) -> dict[str, Any]:
    """Create fit markdown config for optimized length output.

    Use this when you need concise markdown with minimal redundancy.

    Args:
        max_words: Target word count (adaptive truncation)
        strategy: "pruning" or "bm25" for filtering
        user_query: Query for BM25 strategy

    Returns:
        Config for markdown_generator parameter

    Example:
        config = create_fit_markdown_config(
            max_words=1000,
            strategy="bm25",
            user_query="product specifications"
        )
    """
    cfg = {
        "fit_markdown": True,
        "strategy": strategy,
    }

    if max_words:
        cfg["max_words"] = max_words

    if strategy == "bm25":
        if not user_query:
            raise ValueError("user_query required for bm25 strategy")
        cfg["user_query"] = user_query
        cfg["bm25_threshold"] = 1.0

    return cfg


# Preset configurations for common use cases
FILTER_PRESETS = {
    "aggressive": create_pruning_filter(min_word_count=20),
    "balanced": create_pruning_filter(min_word_count=10),
    "permissive": create_pruning_filter(min_word_count=5),
    "code_focused": {
        "strategy": "pruning",
        "min_word_count": 10,
        "keep_tables": False,
        "keep_code_blocks": True,
    },
}


def get_filter_preset(name: str) -> dict[str, Any]:
    """Get a preset filter configuration.

    Available presets:
    - aggressive: Remove short paragraphs (<20 words)
    - balanced: Standard filtering (<10 words)
    - permissive: Minimal filtering (<5 words)
    - code_focused: Keep code, remove tables

    Args:
        name: Preset name

    Returns:
        Filter configuration

    Raises:
        ValueError: If preset not found
    """
    if name not in FILTER_PRESETS:
        raise ValueError(
            f"Unknown preset: {name}. Available: {list(FILTER_PRESETS.keys())}"
        )
    return FILTER_PRESETS[name].copy()
