import pytest
import httpx
from orchestrator.services.status_mapper import map_upstream_error
from shared.exceptions import TargetBlockedError, FirecrawlUnavailableError, EgressProxyUnavailableError


def test_timeout_maps_to_target_blocked():
    exc = httpx.TimeoutException("timed out")
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, TargetBlockedError)
    assert result.status_code == 531


def test_connect_error_maps_to_firecrawl_unavailable():
    exc = httpx.ConnectError("refused")
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, FirecrawlUnavailableError)
    assert result.status_code == 503


def test_proxy_connection_error_maps_to_egress_proxy_unavailable():
    exc = RuntimeError("Page.goto: net::ERR_PROXY_CONNECTION_FAILED")
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, EgressProxyUnavailableError)
    assert result.status_code == 503


def test_429_maps_to_target_blocked():
    req = httpx.Request("GET", "https://example.com")
    resp = httpx.Response(429, request=req)
    exc = httpx.HTTPStatusError("429", request=req, response=resp)
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, TargetBlockedError)


def test_531_maps_to_target_blocked_with_detection_reason():
    import json
    body = json.dumps({
        "error": "HTTP 403 with short response body",
        "domain": "example.com",
        "reason": "HTTP 403 with short response body",
        "block_type": "http_403",
    })
    req = httpx.Request("GET", "https://example.com")
    resp = httpx.Response(531, content=body.encode(), request=req)
    exc = httpx.HTTPStatusError("531", request=req, response=resp)
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, TargetBlockedError)
    assert result.block_reason == "HTTP 403 with short response body"
    assert result.domain == "example.com"


def test_platform_error_passes_through():
    from shared.exceptions import PlatformError
    original = PlatformError(531, "already mapped")
    result = map_upstream_error(original, "example.com")
    assert result is original


def test_browser_closed_maps_to_firecrawl_unavailable_with_session_lost():
    exc = RuntimeError(
        "Page.wait_for_timeout: Target page, context or browser has been closed"
    )
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, FirecrawlUnavailableError)
    assert result.status_code == 503
    assert result.session_lost is True


def test_target_crashed_maps_to_firecrawl_unavailable_not_531():
    exc = RuntimeError(
        "Page.wait_for_selector: Target crashed\nCall log:\n  - waiting for locator(\"#epcContent\")\n"
    )
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, FirecrawlUnavailableError)
    assert result.status_code == 503
    assert result.session_lost is True
    assert not isinstance(result, TargetBlockedError)


def test_page_navigating_maps_to_firecrawl_unavailable_not_531():
    exc = RuntimeError(
        "Page.content: Unable to retrieve content because the page is navigating "
        "and changing the content."
    )
    result = map_upstream_error(exc, "kiatechinfo.snapon.com")
    assert isinstance(result, FirecrawlUnavailableError)
    assert result.status_code == 503
    assert not isinstance(result, TargetBlockedError)
