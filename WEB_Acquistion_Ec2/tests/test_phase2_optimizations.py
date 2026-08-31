"""
Phase 2 Optimization Tests — Schema, content filtering, and browser config.
"""

import pytest
from orchestrator.schema_generator import SchemaGenerator, ExtractionSchema
from orchestrator.content_filter import (
    create_pruning_filter,
    create_bm25_filter,
    create_fit_markdown_config,
    get_filter_preset,
)
from orchestrator.browser_config import BrowserConfigBuilder, get_browser_preset


class TestSchemaGeneration:
    """Test schema generation for common patterns."""

    def test_product_listing_schema_generation(self):
        """Should generate product extraction schema."""
        schema = SchemaGenerator.product_listing_schema(
            product_selector="div.product",
            title_selector="h2.title",
            price_selector=".price",
        )

        assert schema.name == "products"
        assert schema.baseSelector == "div.product"
        assert len(schema.fields) == 2
        assert schema.fields[0].name == "title"
        assert schema.fields[1].name == "price"

    def test_product_schema_with_optional_fields(self):
        """Should include optional fields when provided."""
        schema = SchemaGenerator.product_listing_schema(
            product_selector="div.product",
            title_selector="h2.title",
            price_selector=".price",
            description_selector=".desc",
            image_selector="img.thumbnail",
            url_selector="a.link",
        )

        assert len(schema.fields) == 5
        field_names = {f.name for f in schema.fields}
        assert "description" in field_names
        assert "image" in field_names
        assert "url" in field_names

    def test_article_schema_generation(self):
        """Should generate article/blog extraction schema."""
        schema = SchemaGenerator.article_schema(
            article_selector="article",
            headline_selector="h1",
            content_selector=".content",
        )

        assert schema.name == "articles"
        assert len(schema.fields) == 2
        field_names = {f.name for f in schema.fields}
        assert "headline" in field_names
        assert "content" in field_names

    def test_table_schema_generation(self):
        """Should generate table extraction schema."""
        schema = SchemaGenerator.table_schema(
            table_selector="table.data",
            row_selector="tr",
            cell_selector="td",
        )

        assert schema.name == "table_data"
        assert schema.baseSelector == "tr"
        assert len(schema.fields) == 1
        assert schema.fields[0].multiple is True

    def test_custom_schema_generation(self):
        """Should create custom schema from field definitions."""
        fields = [
            {"name": "name", "selector": ".name", "type": "text"},
            {"name": "email", "selector": ".email", "type": "text"},
            {"name": "phone", "selector": ".phone", "type": "text"},
        ]
        schema = SchemaGenerator.custom_schema(
            name="contacts",
            base_selector="div.contact-card",
            field_definitions=fields,
            description="Contact card extraction",
        )

        assert schema.name == "contacts"
        assert len(schema.fields) == 3
        assert schema.description == "Contact card extraction"

    def test_schema_validation_success(self):
        """Should validate correct schema structure."""
        schema = {
            "name": "products",
            "baseSelector": "div.product",
            "fields": [
                {"name": "title", "selector": "h2", "type": "text"},
            ],
        }

        assert SchemaGenerator.validate_schema(schema) is True

    def test_schema_validation_missing_required(self):
        """Should reject schema missing required fields."""
        invalid_schemas = [
            {"baseSelector": "div", "fields": []},  # Missing name
            {"name": "products", "fields": []},  # Missing baseSelector
            {"name": "products", "baseSelector": "div"},  # Missing fields
        ]

        for schema in invalid_schemas:
            assert SchemaGenerator.validate_schema(schema) is False

    def test_schema_to_crawl4ai_format(self):
        """Should convert to Crawl4AI SDK format."""
        schema = SchemaGenerator.product_listing_schema(
            product_selector="div.product",
            title_selector="h2",
            price_selector=".price",
        )

        crawl4ai_schema = schema.to_crawl4ai_schema()

        assert "name" in crawl4ai_schema
        assert "baseSelector" in crawl4ai_schema
        assert "fields" in crawl4ai_schema
        assert len(crawl4ai_schema["fields"]) == 2


class TestContentFiltering:
    """Test content filtering strategies."""

    def test_pruning_filter_creation(self):
        """Should create pruning filter config."""
        config = create_pruning_filter(
            min_word_count=15,
            keep_tables=True,
            keep_code_blocks=True,
        )

        assert config["strategy"] == "pruning"
        assert config["min_word_count"] == 15
        assert config["keep_tables"] is True
        assert config["keep_code_blocks"] is True

    def test_bm25_filter_creation(self):
        """Should create BM25 filter config."""
        config = create_bm25_filter(
            user_query="machine learning",
            bm25_threshold=1.5,
        )

        assert config["strategy"] == "bm25"
        assert config["user_query"] == "machine learning"
        assert config["bm25_threshold"] == 1.5

    def test_bm25_filter_requires_query(self):
        """Should reject BM25 without user_query."""
        with pytest.raises(ValueError, match="user_query required"):
            create_bm25_filter(user_query="")

        with pytest.raises(ValueError, match="user_query required"):
            create_bm25_filter(user_query=None)

    def test_fit_markdown_config_pruning(self):
        """Should create fit markdown config with pruning."""
        config = create_fit_markdown_config(
            max_words=1000,
            strategy="pruning",
        )

        assert config["fit_markdown"] is True
        assert config["strategy"] == "pruning"
        assert config["max_words"] == 1000

    def test_fit_markdown_config_bm25(self):
        """Should create fit markdown config with BM25."""
        config = create_fit_markdown_config(
            max_words=500,
            strategy="bm25",
            user_query="product specifications",
        )

        assert config["fit_markdown"] is True
        assert config["strategy"] == "bm25"
        assert config["user_query"] == "product specifications"

    def test_filter_presets(self):
        """Should provide filter presets."""
        aggressive = get_filter_preset("aggressive")
        balanced = get_filter_preset("balanced")
        permissive = get_filter_preset("permissive")

        # Aggressive should have higher min_word_count
        assert aggressive["min_word_count"] > balanced["min_word_count"]
        assert balanced["min_word_count"] > permissive["min_word_count"]

    def test_code_focused_preset(self):
        """Code-focused preset should keep code but not tables."""
        config = get_filter_preset("code_focused")

        assert config["keep_code_blocks"] is True
        assert config["keep_tables"] is False


class TestBrowserConfiguration:
    """Test BrowserConfig options and presets."""

    def test_default_browser_config(self):
        """Should create default browser config."""
        config = BrowserConfigBuilder.default()

        assert config.headless is True
        assert config.viewport_width == 1920
        assert config.viewport_height == 1080

    def test_mobile_browser_config(self):
        """Should create mobile browser config."""
        config = BrowserConfigBuilder.mobile()

        assert config.headless is True
        assert config.viewport_width == 375
        assert config.viewport_height == 667
        assert "iPhone" in config.user_agent

    def test_desktop_with_headers_config(self):
        """Should include comprehensive headers."""
        config = BrowserConfigBuilder.desktop_with_headers()

        assert config.extra_http_headers is not None
        assert "Accept-Language" in config.extra_http_headers
        assert "Sec-Fetch-Mode" in config.extra_http_headers

    def test_bot_detection_evasion_config(self):
        """Should include evasion settings."""
        config = BrowserConfigBuilder.bot_detection_evasion()

        assert config.headless is True
        assert config.user_agent is not None
        assert "Chrome" in config.user_agent
        assert config.ignore_https_errors is False

    def test_browser_presets(self):
        """Should access browser presets by name."""
        default = get_browser_preset("default")
        mobile = get_browser_preset("mobile")
        evasion = get_browser_preset("bot_detection_evasion")

        assert default.viewport_width == 1920
        assert mobile.viewport_width == 375
        assert evasion.user_agent is not None

    def test_invalid_browser_preset(self):
        """Should raise error for unknown preset."""
        with pytest.raises(ValueError, match="Unknown preset"):
            get_browser_preset("nonexistent")

    def test_browser_config_with_proxy(self):
        """Should set proxy configuration."""
        config = BrowserConfigBuilder.default()
        config.proxy = "http://proxy.example.com:8080"

        assert config.proxy == "http://proxy.example.com:8080"

    def test_browser_config_with_cookies(self):
        """Should set cookies."""
        cookies = [
            {"name": "session", "value": "abc123"},
        ]
        config = BrowserConfigBuilder.default()
        config.cookies = cookies

        assert config.cookies == cookies
