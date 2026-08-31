"""
Schema Generator — Efficient extraction via schema-based patterns.

Generates extraction schemas for CSS selector-based data extraction,
10-100x faster than LLM-based extraction without model inference.
"""

import json
import logging
from typing import Optional, Any
from pydantic import BaseModel

from shared import logging as slog

logger = logging.getLogger(__name__)


class SchemaField(BaseModel):
    """Single schema field definition."""

    name: str
    selector: str
    type: str = "text"
    attribute: Optional[str] = None
    multiple: bool = False
    description: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "name": "title",
                "selector": "h1",
                "type": "text",
                "multiple": False,
            }
        }


class ExtractionSchema(BaseModel):
    """Complete extraction schema for JsonCssExtractionStrategy."""

    name: str
    baseSelector: str
    description: Optional[str] = None
    fields: list[SchemaField]

    def to_crawl4ai_schema(self) -> dict[str, Any]:
        """Convert to Crawl4AI JsonCssExtractionStrategy format."""
        return {
            "name": self.name,
            "baseSelector": self.baseSelector,
            "fields": [
                {
                    "name": f.name,
                    "selector": f.selector,
                    "type": f.type,
                    "attribute": f.attribute,
                    "multiple": f.multiple,
                }
                for f in self.fields
            ],
        }


class SchemaGenerator:
    """Generate extraction schemas for common patterns."""

    @staticmethod
    def product_listing_schema(
        product_selector: str = "div.product",
        title_selector: str = "h2.title",
        price_selector: str = ".price",
        description_selector: Optional[str] = None,
        image_selector: Optional[str] = None,
        url_selector: Optional[str] = None,
    ) -> ExtractionSchema:
        """Generate schema for e-commerce product listings."""
        fields = [
            SchemaField(
                name="title",
                selector=title_selector,
                type="text",
            ),
            SchemaField(
                name="price",
                selector=price_selector,
                type="text",
            ),
        ]

        if description_selector:
            fields.append(
                SchemaField(
                    name="description",
                    selector=description_selector,
                    type="text",
                )
            )

        if image_selector:
            fields.append(
                SchemaField(
                    name="image",
                    selector=image_selector,
                    type="attribute",
                    attribute="src",
                )
            )

        if url_selector:
            fields.append(
                SchemaField(
                    name="url",
                    selector=url_selector,
                    type="attribute",
                    attribute="href",
                )
            )

        return ExtractionSchema(
            name="products",
            baseSelector=product_selector,
            description="E-commerce product listing extraction",
            fields=fields,
        )

    @staticmethod
    def article_schema(
        article_selector: str = "article",
        headline_selector: str = "h1",
        author_selector: Optional[str] = None,
        date_selector: Optional[str] = None,
        content_selector: str = ".content",
        tags_selector: Optional[str] = None,
    ) -> ExtractionSchema:
        """Generate schema for news articles and blog posts."""
        fields = [
            SchemaField(
                name="headline",
                selector=headline_selector,
                type="text",
            ),
            SchemaField(
                name="content",
                selector=content_selector,
                type="text",
            ),
        ]

        if author_selector:
            fields.append(
                SchemaField(
                    name="author",
                    selector=author_selector,
                    type="text",
                )
            )

        if date_selector:
            fields.append(
                SchemaField(
                    name="publish_date",
                    selector=date_selector,
                    type="text",
                )
            )

        if tags_selector:
            fields.append(
                SchemaField(
                    name="tags",
                    selector=tags_selector,
                    type="text",
                    multiple=True,
                )
            )

        return ExtractionSchema(
            name="articles",
            baseSelector=article_selector,
            description="Article/blog post extraction",
            fields=fields,
        )

    @staticmethod
    def table_schema(
        table_selector: str = "table",
        header_selector: str = "th",
        row_selector: str = "tr",
        cell_selector: str = "td",
    ) -> ExtractionSchema:
        """Generate schema for HTML tables."""
        return ExtractionSchema(
            name="table_data",
            baseSelector=row_selector,
            description="HTML table row extraction",
            fields=[
                SchemaField(
                    name="cell",
                    selector=cell_selector,
                    type="text",
                    multiple=True,
                )
            ],
        )

    @staticmethod
    def custom_schema(
        name: str,
        base_selector: str,
        field_definitions: list[dict[str, Any]],
        description: Optional[str] = None,
    ) -> ExtractionSchema:
        """Create a custom schema from field definitions.

        Args:
            name: Schema name
            base_selector: CSS selector for container elements
            field_definitions: List of field dicts:
                {
                    "name": "field_name",
                    "selector": ".css-selector",
                    "type": "text|attribute|html",
                    "attribute": "src|href|..." (for attribute type),
                    "multiple": False
                }
            description: Optional schema description

        Returns:
            ExtractionSchema ready for Crawl4AI
        """
        fields = []
        for fd in field_definitions:
            fields.append(SchemaField(**fd))

        return ExtractionSchema(
            name=name,
            baseSelector=base_selector,
            description=description,
            fields=fields,
        )

    @staticmethod
    def validate_schema(schema: dict[str, Any]) -> bool:
        """Validate schema structure against Crawl4AI requirements."""
        required = {"name", "baseSelector", "fields"}
        if not all(key in schema for key in required):
            logger.warning("invalid_schema_missing_keys", schema=schema)
            return False

        if not isinstance(schema["fields"], list) or not schema["fields"]:
            logger.warning("invalid_schema_empty_fields", schema=schema)
            return False

        for field in schema["fields"]:
            if not all(key in field for key in {"name", "selector"}):
                logger.warning(
                    "invalid_schema_field_missing_keys",
                    field=field,
                )
                return False

        return True


class ContentFilterConfig(BaseModel):
    """Configuration for content filtering strategies."""

    strategy: str  # "pruning" | "bm25"
    user_query: Optional[str] = None
    bm25_threshold: Optional[float] = None
    keep_tables: bool = True
    keep_code_blocks: bool = True
    min_word_count: int = 10

    class Config:
        json_schema_extra = {
            "example": {
                "strategy": "bm25",
                "user_query": "machine learning algorithms",
                "bm25_threshold": 1.0,
            }
        }


def build_content_filter_config(
    strategy: str = "pruning",
    user_query: Optional[str] = None,
    bm25_threshold: float = 1.0,
) -> dict[str, Any]:
    """Build content filter config for Crawl4AI DefaultMarkdownGenerator.

    Args:
        strategy: "pruning" (remove low-quality) or "bm25" (relevance-based)
        user_query: Query for BM25 relevance filtering
        bm25_threshold: Minimum BM25 score to keep content

    Returns:
        Config dict for markdown_generator parameter
    """
    if strategy == "bm25" and not user_query:
        raise ValueError("user_query required for bm25 strategy")

    return {
        "strategy": strategy,
        "user_query": user_query,
        "bm25_threshold": bm25_threshold,
    }
