# Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
#
# PROPRIETARY AND CONFIDENTIAL
# This software is the exclusive property of MOTOR Information Systems and its
# affiliates. It is protected by copyright law and international treaties.
# Unauthorized reproduction, distribution, disclosure, reverse engineering, or
# use of this software, in whole or in part, without the prior written consent
# of MOTOR Information Systems is strictly prohibited.
#
# PRIVACY NOTICE
# This software may process data about vehicles, dealers, and end users in
# connection with its operation. All data handling must comply with the MOTOR
# Information Systems Privacy Policy and applicable privacy laws including GDPR,
# CCPA, and any other regulations in force in the jurisdiction of use. This
# software must not be deployed to collect, store, or transmit personal data
# without appropriate authorisation, data-processing agreements, and security
# controls. Data subjects retain rights of access, correction, deletion, and
# portability as required by applicable law.
#
# For licensing or privacy inquiries: legal@motorinformationsystems.com
import pytest
import httpx
from unittest.mock import patch, AsyncMock
from orchestrator.firecrawl_client import FirecrawlClient
from shared.types import ScrapeRequest
from shared.exceptions import FirecrawlUnavailableError, TargetBlockedError


@pytest.mark.asyncio
async def test_scrape_success():
    client = FirecrawlClient(base_url="http://firecrawl:3002")
    mock_response = httpx.Response(
        200,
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


@pytest.mark.asyncio
async def test_scrape_html_converts_rendered_html_without_firecrawl():
    client = FirecrawlClient(base_url="http://firecrawl:3002")
    html = "<html><body><h1>Parts</h1><script>ignored()</script><p>Decals &amp; Emblems</p></body></html>"
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        doc = await client.scrape_html(html, "https://example.com/parts")
    assert mock_post.await_count == 0
    assert "# Parts" in doc.markdown
    assert "Decals & Emblems" in doc.markdown
    assert "ignored" not in doc.markdown
    assert doc.html == html


@pytest.mark.asyncio
async def test_scrape_html_extracts_json_when_schema_requested():
    client = FirecrawlClient(base_url="http://firecrawl:3002")
    html = "<html><body><h1>NBA</h1></body></html>"
    schema = {"type": "object", "properties": {"title": {"type": "string"}}}
    mock_response = httpx.Response(
        200,
        json={"data": {"extract": {"title": "NBA"}}},
    )
    with patch("httpx.AsyncClient.post", return_value=mock_response):
        doc = await client.scrape_html(
            html,
            "https://example.com/search?q=NBA",
            formats=["markdown", "html", "json"],
            schema=schema,
        )
    assert doc.markdown
    assert doc.html == html
    assert doc.json_data == {"title": "NBA"}
