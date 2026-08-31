"""
Phase 1 Optimization Tests — Batch, dynamic content, and session support.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from orchestrator.crawl4ai_client import Crawl4AIClient
from shared.types import ScrapeRequest, ExtractedDocument


class TestBatchCrawling:
    """Test scrape_many() for parallel concurrent processing."""

    @pytest.mark.asyncio
    async def test_batch_scrape_returns_ordered_results(self):
        """Results should maintain request order for correlation."""
        client = Crawl4AIClient()
        requests = [
            ScrapeRequest(url="https://example1.com", formats=["markdown"]),
            ScrapeRequest(url="https://example2.com", formats=["markdown"]),
            ScrapeRequest(url="https://example3.com", formats=["markdown"]),
        ]

        mock_result = MagicMock()
        mock_result.success = True
        mock_result.markdown = "Content"
        mock_result.fetched_at = "2026-05-15T10:00:00Z"

        with patch.object(client, "_ensure_crawler") as mock_crawler:
            crawler = AsyncMock()
            crawler.arun_many = AsyncMock(return_value=[mock_result] * 3)
            mock_crawler.return_value = crawler

            docs = await client.scrape_many(requests, max_concurrent=5)

            assert len(docs) == 3
            assert docs[0].source_url == "https://example1.com"
            assert docs[1].source_url == "https://example2.com"
            assert docs[2].source_url == "https://example3.com"

    @pytest.mark.asyncio
    async def test_batch_scrape_respects_max_concurrent(self):
        """Should pass max_concurrent to arun_many()."""
        client = Crawl4AIClient()
        requests = [
            ScrapeRequest(url=f"https://example{i}.com", formats=["markdown"])
            for i in range(10)
        ]

        mock_result = MagicMock()
        mock_result.success = True
        mock_result.markdown = "Content"
        mock_result.fetched_at = "2026-05-15T10:00:00Z"

        with patch.object(client, "_ensure_crawler") as mock_crawler:
            crawler = AsyncMock()
            crawler.arun_many = AsyncMock(return_value=[mock_result] * 10)
            mock_crawler.return_value = crawler

            await client.scrape_many(requests, max_concurrent=3)

            crawler.arun_many.assert_called_once()
            call_kwargs = crawler.arun_many.call_args[1]
            assert call_kwargs["max_concurrent"] == 3

    @pytest.mark.asyncio
    async def test_batch_scrape_handles_mixed_success_failure(self):
        """Failures should not block other results."""
        client = Crawl4AIClient()
        requests = [
            ScrapeRequest(url="https://success.com", formats=["markdown"]),
            ScrapeRequest(url="https://failure.com", formats=["markdown"]),
            ScrapeRequest(url="https://success2.com", formats=["markdown"]),
        ]

        success_result = MagicMock()
        success_result.success = True
        success_result.markdown = "Content"
        success_result.fetched_at = "2026-05-15T10:00:00Z"

        failure_result = MagicMock()
        failure_result.success = False
        failure_result.error_message = "Timeout"

        results = [success_result, failure_result, success_result]

        with patch.object(client, "_ensure_crawler") as mock_crawler:
            crawler = AsyncMock()
            crawler.arun_many = AsyncMock(return_value=results)
            mock_crawler.return_value = crawler

            docs = await client.scrape_many(requests)

            assert len(docs) == 3
            assert docs[0].markdown == "Content"
            assert docs[1].markdown is None
            assert docs[2].markdown == "Content"


class TestDynamicContentSupport:
    """Test wait_for, js_code, and page_timeout parameters."""

    @pytest.mark.asyncio
    async def test_scrape_with_wait_for_selector(self):
        """Should wait for CSS selector before extraction."""
        client = Crawl4AIClient()
        request = ScrapeRequest(url="https://ajax.example.com", formats=["markdown"])

        mock_result = MagicMock()
        mock_result.success = True
        mock_result.markdown = "Dynamic Content"
        mock_result.fetched_at = "2026-05-15T10:00:00Z"

        with patch.object(client, "_ensure_crawler") as mock_crawler:
            crawler = AsyncMock()
            crawler.arun = AsyncMock(return_value=mock_result)
            mock_crawler.return_value = crawler

            doc = await client.scrape(
                request,
                wait_for="css:.ajax-content",
            )

            # Verify CrawlerRunConfig included wait_for
            call_kwargs = crawler.arun.call_args[1]
            config = call_kwargs["config"]
            assert config.wait_for == "css:.ajax-content"
            assert doc.markdown == "Dynamic Content"

    @pytest.mark.asyncio
    async def test_scrape_with_js_code_execution(self):
        """Should execute JavaScript before extraction."""
        client = Crawl4AIClient()
        request = ScrapeRequest(url="https://example.com", formats=["markdown"])
        js_script = "window.scrollTo(0, document.body.scrollHeight);"

        mock_result = MagicMock()
        mock_result.success = True
        mock_result.markdown = "Scrolled Content"
        mock_result.fetched_at = "2026-05-15T10:00:00Z"

        with patch.object(client, "_ensure_crawler") as mock_crawler:
            crawler = AsyncMock()
            crawler.arun = AsyncMock(return_value=mock_result)
            mock_crawler.return_value = crawler

            doc = await client.scrape(request, js_code=js_script)

            call_kwargs = crawler.arun.call_args[1]
            config = call_kwargs["config"]
            assert config.js_code == js_script

    @pytest.mark.asyncio
    async def test_scrape_with_custom_timeout(self):
        """Should use custom page timeout."""
        client = Crawl4AIClient()
        request = ScrapeRequest(url="https://slow.example.com", formats=["markdown"])

        mock_result = MagicMock()
        mock_result.success = True
        mock_result.markdown = "Content"
        mock_result.fetched_at = "2026-05-15T10:00:00Z"

        with patch.object(client, "_ensure_crawler") as mock_crawler:
            crawler = AsyncMock()
            crawler.arun = AsyncMock(return_value=mock_result)
            mock_crawler.return_value = crawler

            await client.scrape(request, page_timeout=60000)

            call_kwargs = crawler.arun.call_args[1]
            config = call_kwargs["config"]
            assert config.page_timeout == 60000


class TestSessionAuthentication:
    """Test session reuse for authenticated crawling."""

    @pytest.mark.asyncio
    async def test_authenticate_session_success(self):
        """Should authenticate and return True on success."""
        client = Crawl4AIClient()

        mock_result = MagicMock()
        mock_result.success = True

        with patch.object(client, "_ensure_crawler") as mock_crawler:
            crawler = AsyncMock()
            crawler.arun = AsyncMock(return_value=mock_result)
            mock_crawler.return_value = crawler

            result = await client.authenticate_session(
                session_id="test_session",
                login_url="https://example.com/login",
                auth_js_code="document.querySelector('[name=user]').value='test';",
                wait_for_selector=".dashboard",
            )

            assert result is True
            call_kwargs = crawler.arun.call_args[1]
            config = call_kwargs["config"]
            assert config.session_id == "test_session"
            assert config.wait_for == ".dashboard"

    @pytest.mark.asyncio
    async def test_authenticate_session_failure(self):
        """Should return False on auth failure."""
        client = Crawl4AIClient()

        mock_result = MagicMock()
        mock_result.success = False
        mock_result.error_message = "Login failed"

        with patch.object(client, "_ensure_crawler") as mock_crawler:
            crawler = AsyncMock()
            crawler.arun = AsyncMock(return_value=mock_result)
            mock_crawler.return_value = crawler

            result = await client.authenticate_session(
                session_id="test_session",
                login_url="https://example.com/login",
                auth_js_code="",
            )

            assert result is False

    @pytest.mark.asyncio
    async def test_scrape_with_authenticated_session(self):
        """Should reuse session_id in subsequent scrape calls."""
        client = Crawl4AIClient()
        request = ScrapeRequest(url="https://example.com/protected", formats=["markdown"])

        mock_result = MagicMock()
        mock_result.success = True
        mock_result.markdown = "Protected Content"
        mock_result.fetched_at = "2026-05-15T10:00:00Z"

        with patch.object(client, "_ensure_crawler") as mock_crawler:
            crawler = AsyncMock()
            crawler.arun = AsyncMock(return_value=mock_result)
            mock_crawler.return_value = crawler

            doc = await client.scrape(request, session_id="premium_user")

            call_kwargs = crawler.arun.call_args[1]
            config = call_kwargs["config"]
            assert config.session_id == "premium_user"
            assert doc.markdown == "Protected Content"
