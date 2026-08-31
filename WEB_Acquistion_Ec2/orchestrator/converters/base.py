from abc import ABC, abstractmethod
from typing import Optional

from shared.exceptions import FirecrawlUnavailableError


class HTMLConverter(ABC):
    """Abstract base for pluggable HTML→markdown/JSON extractors."""

    @abstractmethod
    async def convert(
        self, html: str, formats: list[str], schema: Optional[dict] = None
    ) -> dict:
        """
        Convert HTML to requested formats.

        Args:
            html: Raw HTML string
            formats: List of requested output formats (markdown, html, json)
            schema: Optional JSON schema for structured extraction

        Returns:
            Dictionary with keys 'markdown', 'html', 'json_data' per formats

        Raises:
            FirecrawlUnavailableError if conversion fails
        """
        pass


class Crawl4AIConverter(HTMLConverter):
    """HTML converter using Crawl4AI's extraction engine."""

    def __init__(self, crawl4ai_client):
        self._client = crawl4ai_client

    async def convert(
        self, html: str, formats: list[str], schema: Optional[dict] = None
    ) -> dict:
        return await self._client.extract_html(html, formats, schema)


class TrafilaturaConverter(HTMLConverter):
    """HTML converter using trafilatura (lightweight, no external deps)."""

    async def convert(
        self, html: str, formats: list[str], schema: Optional[dict] = None
    ) -> dict:
        try:
            import trafilatura

            extracted = trafilatura.extract(html, include_comments=False, favor_precision=True)
            result = {}
            if "markdown" in formats:
                result["markdown"] = extracted or ""
            if "html" in formats:
                result["html"] = trafilatura.extract(
                    html, output_format="html", include_comments=False
                )
            if "json" in formats and schema:
                # Trafilatura doesn't do structured extraction; return None or a warning
                result["json_data"] = None
            return result

        except Exception as exc:
            raise FirecrawlUnavailableError(f"Trafilatura conversion failed: {exc}") from exc


class ReadabilityConverter(HTMLConverter):
    """HTML converter using readability-lxml (mozilla's readability)."""

    async def convert(
        self, html: str, formats: list[str], schema: Optional[dict] = None
    ) -> dict:
        try:
            from readability import Document

            doc = Document(html)
            content = doc.summary()

            result = {}
            if "markdown" in formats:
                # readability returns HTML; basic HTML→markdown conversion
                import html2text

                h = html2text.HTML2Text()
                result["markdown"] = h.handle(content)
            if "html" in formats:
                result["html"] = content
            if "json" in formats:
                result["json_data"] = None
            return result

        except Exception as exc:
            raise FirecrawlUnavailableError(f"Readability conversion failed: {exc}") from exc


def get_converter(backend_name: str, crawl4ai_client=None) -> HTMLConverter:
    """Factory for pluggable HTML converters."""
    match backend_name:
        case "crawl4ai":
            if not crawl4ai_client:
                raise ValueError("crawl4ai_client required for Crawl4AIConverter")
            return Crawl4AIConverter(crawl4ai_client)
        case "trafilatura":
            return TrafilaturaConverter()
        case "readability":
            return ReadabilityConverter()
        case _:
            raise ValueError(f"Unknown HTML converter: {backend_name}")
