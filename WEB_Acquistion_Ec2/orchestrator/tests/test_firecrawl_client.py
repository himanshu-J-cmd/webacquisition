import pytest
import httpx
from unittest.mock import patch, AsyncMock
from orchestrator.firecrawl_client import FirecrawlClient
from shared.types import ScrapeRequest
from shared.exceptions import FirecrawlUnavailableError, TargetBlockedError


@pytest.mark.asyncio
async def test_scrape_success():
    client = FirecrawlClient(base_url="http://firecrawl:3002")
    req = httpx.Request("POST", "http://firecrawl:3002/v1/scrape")
    mock_response = httpx.Response(
        200,
        request=req,
        json={"data": {"markdown": "# Test", "html": "<h1>Test</h1>"}},
    )
    with patch("httpx.AsyncClient.post", return_value=mock_response):
        doc = await client.scrape(ScrapeRequest(url="https://example.com"))
    assert doc.markdown == "# Test"
    assert doc.source_url == "https://example.com"


@pytest.mark.asyncio
async def test_scrape_429_raises_target_blocked():
    client = FirecrawlClient(base_url="http://firecrawl:3002")
    mock_response = httpx.Response(429, json={"error": "Too Many Requests"})
    req = httpx.Request("POST", "http://firecrawl:3002/v1/scrape")
    with patch("httpx.AsyncClient.post", side_effect=httpx.HTTPStatusError("429", request=req, response=mock_response)):
        with pytest.raises(TargetBlockedError):
            await client.scrape(ScrapeRequest(url="https://example.com"))


@pytest.mark.asyncio
async def test_scrape_connect_error_raises_unavailable():
    client = FirecrawlClient(base_url="http://firecrawl:3002")
    with patch("httpx.AsyncClient.post", side_effect=httpx.ConnectError("connection refused")):
        with pytest.raises(FirecrawlUnavailableError):
            await client.scrape(ScrapeRequest(url="https://example.com"))
