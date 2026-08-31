"""Firecrawl containment boundary.

This is the ONLY file in the platform that references Firecrawl-specific
endpoints, field names, or response shapes.  Every other module passes
platform types (ScrapeRequest, CrawlRequest, ExtractedDocument) and must
not import anything from this module except the FirecrawlClient class itself.
"""
from __future__ import annotations

import httpx
from datetime import datetime, timezone
from shared.types import ScrapeRequest, CrawlRequest, ExtractedDocument
from shared.exceptions import FirecrawlUnavailableError, TargetBlockedError


# ── Firecrawl-specific field mapping ──────────────────────────────────────────

_FORMAT_MAP = {
    "markdown": "markdown",
    "html": "html",
    "json": "extract",
}


def _to_firecrawl_scrape(req: ScrapeRequest) -> dict:
    payload: dict = {
        "url": req.url,
        "formats": [_FORMAT_MAP.get(f, f) for f in req.formats],
    }
    if req.schema_:
        payload["extract"] = {"schema": req.schema_}
    if req.session_html:
        # Pre-rendered HTML: tell Firecrawl to parse rather than fetch
        payload["html"] = req.session_html
        payload["skipTlsVerification"] = False
    return payload


def _to_firecrawl_crawl(req: CrawlRequest) -> dict:
    payload: dict = {
        "url": req.seed_url,
        "crawlerOptions": {
            "maxDepth": 5,
            "limit": req.max_pages,
        },
        "pageOptions": {
            "onlyMainContent": False,
        },
    }
    if req.include_paths:
        payload["crawlerOptions"]["includes"] = req.include_paths
    if req.exclude_paths:
        payload["crawlerOptions"]["excludes"] = req.exclude_paths
    return payload


def _from_firecrawl_response(raw: dict, source_url: str) -> ExtractedDocument:
    data = raw.get("data", raw)
    return ExtractedDocument(
        markdown=data.get("markdown"),
        html=data.get("html"),
        json_data=data.get("extract") or data.get("json"),
        source_url=source_url,
        fetched_at=datetime.now(timezone.utc).isoformat(),
    )


# ── Client ────────────────────────────────────────────────────────────────────

class FirecrawlClient:
    def __init__(self, base_url: str, timeout: float = 60.0):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    async def scrape(self, req: ScrapeRequest) -> ExtractedDocument:
        payload = _to_firecrawl_scrape(req)
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(f"{self._base_url}/v1/scrape", json=payload)
                resp.raise_for_status()
                return _from_firecrawl_response(resp.json(), req.url)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise TargetBlockedError(f"Firecrawl received 429 for {req.url}")
            raise FirecrawlUnavailableError(
                upstream_detail=f"HTTP {exc.response.status_code}: {exc.response.text[:200]}"
            )
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise FirecrawlUnavailableError(upstream_detail=str(exc))

    async def crawl_start(self, req: CrawlRequest) -> str:
        """Returns the Firecrawl job ID."""
        payload = _to_firecrawl_crawl(req)
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(f"{self._base_url}/v1/crawl", json=payload)
                resp.raise_for_status()
                data = resp.json()
                return data.get("id") or data.get("jobId", "")
        except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            raise FirecrawlUnavailableError(upstream_detail=str(exc))

    async def crawl_status(self, firecrawl_job_id: str) -> dict:
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(f"{self._base_url}/v1/crawl/{firecrawl_job_id}")
                resp.raise_for_status()
                return resp.json()
        except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            raise FirecrawlUnavailableError(upstream_detail=str(exc))

    async def scrape_html(self, html: str, source_url: str) -> ExtractedDocument:
        """Convert pre-rendered HTML to markdown/json without fetching the URL."""
        payload = {
            "url": source_url,
            "formats": ["markdown", "html"],
            "html": html,
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(f"{self._base_url}/v1/scrape", json=payload)
                resp.raise_for_status()
                return _from_firecrawl_response(resp.json(), source_url)
        except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            raise FirecrawlUnavailableError(upstream_detail=str(exc))
