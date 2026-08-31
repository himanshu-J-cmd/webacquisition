"""
Schema Extraction Router — Efficient structured data extraction.

Provides endpoints for schema generation and CSS selector-based extraction.
10-100x faster than LLM-based extraction without inference latency.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, HttpUrl
from typing import Optional, Any
import json

from orchestrator.schema_generator import (
    SchemaGenerator,
    ExtractionSchema,
    SchemaField,
    ContentFilterConfig,
)

router = APIRouter(prefix="/api/schema", tags=["schema-extraction"])


class SchemaGenerateRequest(BaseModel):
    """Request to generate a standard extraction schema."""

    template: str  # "product", "article", "table", or "custom"
    base_selector: str
    config: Optional[dict[str, Any]] = None
    description: Optional[str] = None


class SchemaGenerateResponse(BaseModel):
    """Generated extraction schema."""

    schema: dict[str, Any]
    description: str


class SchemaValidateRequest(BaseModel):
    """Request to validate an extraction schema."""

    schema: dict[str, Any]


class SchemaValidateResponse(BaseModel):
    """Schema validation result."""

    valid: bool
    errors: Optional[list[str]] = None


class SchemaExtractionRequest(BaseModel):
    """Request to extract structured data using schema."""

    url: HttpUrl
    schema: dict[str, Any]
    max_pages: int = 1


class FieldDefinition(BaseModel):
    """Single field for custom schema."""

    name: str
    selector: str
    type: str = "text"
    attribute: Optional[str] = None
    multiple: bool = False


class CustomSchemaRequest(BaseModel):
    """Request to create custom schema."""

    name: str
    base_selector: str
    fields: list[FieldDefinition]
    description: Optional[str] = None


@router.post("/generate", response_model=SchemaGenerateResponse)
async def generate_schema(req: SchemaGenerateRequest):
    """Generate a standard extraction schema.

    Supported templates:
    - product: E-commerce product listings
    - article: News articles and blog posts
    - table: HTML tables
    - custom: Custom field definitions

    Returns:
        Generated schema ready for extraction
    """
    try:
        if req.template == "product":
            config = req.config or {}
            schema = SchemaGenerator.product_listing_schema(
                product_selector=config.get("product_selector", "div.product"),
                title_selector=config.get("title_selector", "h2.title"),
                price_selector=config.get("price_selector", ".price"),
                description_selector=config.get("description_selector"),
                image_selector=config.get("image_selector"),
                url_selector=config.get("url_selector"),
            )
            return SchemaGenerateResponse(
                schema=schema.to_crawl4ai_schema(),
                description="E-commerce product listing extraction",
            )

        elif req.template == "article":
            config = req.config or {}
            schema = SchemaGenerator.article_schema(
                article_selector=config.get("article_selector", "article"),
                headline_selector=config.get("headline_selector", "h1"),
                author_selector=config.get("author_selector"),
                date_selector=config.get("date_selector"),
                content_selector=config.get("content_selector", ".content"),
                tags_selector=config.get("tags_selector"),
            )
            return SchemaGenerateResponse(
                schema=schema.to_crawl4ai_schema(),
                description="Article/blog post extraction",
            )

        elif req.template == "table":
            config = req.config or {}
            schema = SchemaGenerator.table_schema(
                table_selector=config.get("table_selector", "table"),
                header_selector=config.get("header_selector", "th"),
                row_selector=config.get("row_selector", "tr"),
                cell_selector=config.get("cell_selector", "td"),
            )
            return SchemaGenerateResponse(
                schema=schema.to_crawl4ai_schema(),
                description="HTML table extraction",
            )

        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown template: {req.template}. "
                "Supported: product, article, table",
            )

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/custom", response_model=SchemaGenerateResponse)
async def create_custom_schema(req: CustomSchemaRequest):
    """Create a custom extraction schema.

    Args:
        name: Schema name
        base_selector: CSS selector for container elements
        fields: List of field definitions with selectors
        description: Optional schema description

    Returns:
        Custom schema ready for extraction
    """
    try:
        field_defs = [f.dict(exclude_none=True) for f in req.fields]
        schema = SchemaGenerator.custom_schema(
            name=req.name,
            base_selector=req.base_selector,
            field_definitions=field_defs,
            description=req.description,
        )
        return SchemaGenerateResponse(
            schema=schema.to_crawl4ai_schema(),
            description=req.description or "Custom extraction schema",
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/validate", response_model=SchemaValidateResponse)
async def validate_schema(req: SchemaValidateRequest):
    """Validate an extraction schema.

    Checks for required fields and proper structure.

    Returns:
        Validation result with any errors
    """
    valid = SchemaGenerator.validate_schema(req.schema)

    if not valid:
        errors = []
        if "name" not in req.schema:
            errors.append("Missing required field: name")
        if "baseSelector" not in req.schema:
            errors.append("Missing required field: baseSelector")
        if "fields" not in req.schema or not req.schema["fields"]:
            errors.append("Missing or empty fields array")

        return SchemaValidateResponse(valid=False, errors=errors)

    return SchemaValidateResponse(valid=True)


@router.get("/examples")
async def get_schema_examples():
    """Get example schemas for common use cases."""
    return {
        "product": {
            "name": "products",
            "baseSelector": "div.product",
            "description": "E-commerce product listing",
            "fields": [
                {
                    "name": "title",
                    "selector": "h2.title",
                    "type": "text",
                }
            ],
        },
        "article": {
            "name": "articles",
            "baseSelector": "article",
            "description": "News article",
            "fields": [
                {"name": "headline", "selector": "h1", "type": "text"},
                {"name": "content", "selector": ".content", "type": "text"},
            ],
        },
        "table": {
            "name": "table_data",
            "baseSelector": "tr",
            "description": "HTML table rows",
            "fields": [
                {
                    "name": "cell",
                    "selector": "td",
                    "type": "text",
                    "multiple": True,
                }
            ],
        },
    }
