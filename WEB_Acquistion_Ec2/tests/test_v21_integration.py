import pytest
import json
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime
import hmac
import hashlib

from orchestrator.services.webhook_handler import WebhookHandler
from orchestrator.services.result_store import ResultStore
from orchestrator.services.monitor_handler import MonitoringHandler
from orchestrator.services.stream_handler import StreamingCrawlResults


@pytest.fixture
def logger():
    """Mock logger."""
    return MagicMock()


@pytest.fixture
def webhook_handler(logger):
    """WebhookHandler instance."""
    return WebhookHandler(logger=logger)


@pytest.fixture
def monitoring_handler(logger):
    """MonitoringHandler instance."""
    return MonitoringHandler(logger=logger)


@pytest.fixture
def stream_handler(logger):
    """StreamingCrawlResults instance."""
    return StreamingCrawlResults(logger=logger)


class TestWebhookHandler:
    """Test webhook delivery with HMAC signing and retries."""

    @pytest.mark.asyncio
    async def test_webhook_signature_generation(self, webhook_handler):
        """Test HMAC-SHA256 signature generation."""
        payload = {"event": "crawl.completed", "job_id": "test-123"}
        secret = "test-secret"

        headers = await webhook_handler._build_headers(payload, secret)

        assert "X-Crawl-Signature" in headers
        signature = headers["X-Crawl-Signature"]
        assert signature.startswith("v1=")

        # Verify signature matches expected
        expected_sig = "v1=" + hmac.new(
            secret.encode(),
            json.dumps(payload).encode(),
            hashlib.sha256,
        ).hexdigest()
        assert signature == expected_sig

    @pytest.mark.asyncio
    async def test_webhook_signature_verification(self, webhook_handler):
        """Test signature verification on client side."""
        payload = {"event": "crawl.completed"}
        secret = "test-secret"
        body = json.dumps(payload)

        sig = "v1=" + hmac.new(
            secret.encode(), body.encode(), hashlib.sha256
        ).hexdigest()

        assert WebhookHandler.verify_signature(body, sig, secret) is True
        assert WebhookHandler.verify_signature(body, "v1=invalid", secret) is False

    @pytest.mark.asyncio
    async def test_webhook_retry_exponential_backoff(self, webhook_handler):
        """Test exponential backoff retry logic."""
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_post.side_effect = Exception("Connection error")

            dlq_calls = []

            def dlq_callback(job_id, attempt, error):
                dlq_calls.append((job_id, attempt, error))

            result = await webhook_handler.call_webhook(
                "test-123",
                "https://webhook.test.com/callback",
                "secret",
                {"test": "payload"},
                dlq_callback=dlq_callback,
            )

            assert result is False
            assert len(dlq_calls) > 0
            assert dlq_calls[0][0] == "test-123"

    @pytest.mark.asyncio
    async def test_webhook_success_on_retry(self, webhook_handler):
        """Test successful webhook delivery after retry."""
        call_count = [0]

        async def mock_post(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] < 2:
                raise Exception("Temporary failure")

            response = AsyncMock()
            response.status = 200
            response.__aenter__ = AsyncMock(return_value=response)
            response.__aexit__ = AsyncMock(return_value=None)
            return response

        with patch("aiohttp.ClientSession.post", side_effect=mock_post):
            result = await webhook_handler.call_webhook(
                "test-123",
                "https://webhook.test.com/callback",
                "secret",
                {"test": "payload"},
            )

            assert result is True
            assert call_count[0] >= 2


class TestMonitoringHandler:
    """Test real-time monitoring metrics."""

    def test_page_fetch_recording(self, monitoring_handler):
        """Test recording page fetch metrics."""
        monitoring_handler.record_page_fetch("https://example.com", success=True)
        monitoring_handler.record_page_fetch("https://example.com", success=True, cache_hit=True)
        monitoring_handler.record_page_fetch("https://example.com/fail", success=False)

        assert monitoring_handler.pages_fetched == 2
        assert monitoring_handler.pages_failed == 1
        assert monitoring_handler.cache_hits == 1

    def test_error_recording(self, monitoring_handler):
        """Test recording errors."""
        monitoring_handler.record_error(
            "https://example.com/error",
            "Timeout after 30s",
            error_type="timeout",
        )

        assert len(monitoring_handler.recent_errors) == 1
        error = monitoring_handler.recent_errors[0]
        assert error["url"] == "https://example.com/error"
        assert error["error"] == "Timeout after 30s"
        assert error["type"] == "timeout"

    def test_current_metrics_snapshot(self, monitoring_handler):
        """Test metrics snapshot generation."""
        monitoring_handler.record_page_fetch("https://example.com", success=True)
        monitoring_handler.record_page_fetch("https://example.com", success=True, cache_hit=True)
        monitoring_handler.current_cpu_percent = 45.2
        monitoring_handler.current_memory_percent = 62.1
        monitoring_handler.browser_pool_in_use = 3
        monitoring_handler.browser_pool_available = 2

        metrics = monitoring_handler.get_current_metrics()

        assert metrics["pages_fetched"] == 2
        assert metrics["pages_failed"] == 0
        assert metrics["cache_hits"] == 1
        assert metrics["cache_hit_rate"] == 0.5
        assert metrics["cpu_percent"] == 45.2
        assert metrics["memory_percent"] == 62.1
        assert metrics["browser_pool"]["in_use"] == 3
        assert metrics["browser_pool"]["utilization_percent"] == 60.0

    def test_error_summary(self, monitoring_handler):
        """Test error summary by type."""
        monitoring_handler.record_error("url1", "error1", "timeout")
        monitoring_handler.record_error("url2", "error2", "timeout")
        monitoring_handler.record_error("url3", "error3", "network")

        summary = monitoring_handler.get_error_summary()

        assert summary["timeout"] == 2
        assert summary["network"] == 1

    def test_reset_counters(self, monitoring_handler):
        """Test counter reset."""
        monitoring_handler.record_page_fetch("url", success=True)
        monitoring_handler.record_error("url", "error")

        assert monitoring_handler.pages_fetched == 1
        assert len(monitoring_handler.recent_errors) == 1

        monitoring_handler.reset_counters()

        assert monitoring_handler.pages_fetched == 0
        assert monitoring_handler.pages_failed == 0
        assert len(monitoring_handler.recent_errors) == 0


class TestStreamingCrawlResults:
    """Test NDJSON streaming output."""

    @pytest.mark.asyncio
    async def test_stream_single_page(self, stream_handler):
        """Test streaming single page result."""
        async def mock_frontier():
            yield {
                "url": "https://example.com",
                "status": "ok",
                "formats": {"markdown": "# Example"},
            }

        results = []
        async for line in stream_handler.stream_crawl_results("job-123", mock_frontier()):
            results.append(json.loads(line))

        assert len(results) == 2  # Page + summary

        # Check page result
        assert results[0]["page"] == 1
        assert results[0]["url"] == "https://example.com"
        assert results[0]["status"] == "ok"
        assert "markdown" in results[0]["formats"]

        # Check summary
        assert results[1]["completed"] is True
        assert results[1]["job_id"] == "job-123"
        assert results[1]["pages_fetched"] == 1

    @pytest.mark.asyncio
    async def test_stream_with_errors(self, stream_handler):
        """Test streaming with error handling."""
        async def mock_frontier():
            yield {
                "url": "https://example.com",
                "status": "ok",
                "formats": {"markdown": "# Example"},
            }
            yield {
                "url": "https://example.com/error",
                "status": "error",
                "error": "Connection timeout",
            }

        results = []
        async for line in stream_handler.stream_crawl_results("job-123", mock_frontier()):
            results.append(json.loads(line))

        assert len(results) == 3  # Page 1 + Page 2 + summary

        assert results[0]["status"] == "ok"
        assert results[1]["status"] == "error"
        assert results[1]["error"] == "Connection timeout"

        # Check summary counts
        assert results[2]["pages_fetched"] == 1
        assert results[2]["pages_failed"] == 1

    @pytest.mark.asyncio
    async def test_ndjson_format_validation(self, stream_handler):
        """Test NDJSON format validation."""
        valid_line = '{"key": "value"}\n'
        assert stream_handler.verify_ndjson_format(valid_line) is True

        invalid_lines = ["invalid json", '{"incomplete":', ""]
        for line in invalid_lines:
            assert stream_handler.verify_ndjson_format(line) is False


class TestResultStore:
    """Test S3 result storage."""

    @pytest.mark.asyncio
    async def test_result_store_initialization(self):
        """Test ResultStore initialization."""
        store = ResultStore(
            s3_bucket="test-bucket",
            s3_region="us-east-1",
            logger=MagicMock(),
        )

        assert store.s3_bucket == "test-bucket"
        assert store.s3_region == "us-east-1"

    @pytest.mark.asyncio
    async def test_result_store_compression(self):
        """Test result compression."""
        import gzip

        store = ResultStore(
            s3_bucket="test-bucket",
            s3_region="us-east-1",
            logger=MagicMock(),
        )

        results = {"pages": [{"url": "test", "content": "test" * 1000}]}
        compressed = gzip.compress(json.dumps(results).encode())

        assert len(compressed) < len(json.dumps(results).encode())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
