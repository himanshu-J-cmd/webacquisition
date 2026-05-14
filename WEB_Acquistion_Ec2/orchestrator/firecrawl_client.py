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
"""Firecrawl containment boundary.

This is the ONLY file in the platform that references Firecrawl-specific
endpoints, field names, or response shapes.  Every other module passes
platform types (ScrapeRequest, CrawlRequest, ExtractedDocument) and must
not import anything from this module except the FirecrawlClient class itself.
"""
from __future__ import annotations

import re
import httpx
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any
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
        # Pre-rendered HTML: local conversion only; Firecrawl v2 cannot accept `html` in-body.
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


class _MarkdownHTMLParser(HTMLParser):
    _BLOCK_TAGS = {
        "article",
        "aside",
        "blockquote",
        "div",
        "footer",
        "form",
        "header",
        "main",
        "nav",
        "p",
        "section",
        "table",
        "tbody",
        "td",
        "th",
        "tr",
        "ul",
        "ol",
    }
    _SKIP_TAGS = {"script", "style", "noscript", "svg"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag in {"br", "hr"}:
            self._parts.append("\n")
        elif tag == "li":
            self._parts.append("\n- ")
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(tag[1])
            self._parts.append("\n" + "#" * level + " ")
        elif tag in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if tag in self._BLOCK_TAGS or tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        text = " ".join(data.split())
        if text:
            self._parts.append(text + " ")

    def markdown(self) -> str:
        markdown = "".join(self._parts)
        markdown = re.sub(r"[ \t]+\n", "\n", markdown)
        markdown = re.sub(r"\n[ \t]+", "\n", markdown)
        markdown = re.sub(r"[ \t]{2,}", " ", markdown)
        markdown = re.sub(r"\n{3,}", "\n\n", markdown)
        return markdown.strip()


def _from_rendered_html(html: str, source_url: str) -> ExtractedDocument:
    parser = _MarkdownHTMLParser()
    parser.feed(html)
    parser.close()
    return ExtractedDocument(
        markdown=parser.markdown(),
        html=html,
        source_url=source_url,
        fetched_at=datetime.now(timezone.utc).isoformat(),
    )


# ── Client ────────────────────────────────────────────────────────────────────

class FirecrawlClient:
    def __init__(self, base_url: str, timeout: float = 60.0):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    async def scrape(self, req: ScrapeRequest) -> ExtractedDocument:
        if req.session_html:
            return await self.scrape_html(
                req.session_html,
                req.url,
                formats=req.formats,
                schema=req.schema_,
            )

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

    async def scrape_html(
        self,
        html: str,
        source_url: str,
        *,
        formats: list[str] | None = None,
        schema: dict[str, Any] | None = None,
    ) -> ExtractedDocument:
        """Convert pre-rendered HTML to markdown; optionally extract JSON via Firecrawl."""
        doc = _from_rendered_html(html, source_url)
        formats = formats or ["markdown"]
        if "json" in formats and schema:
            doc.json_data = await self._extract_from_html(html, source_url, schema)
        return doc

    async def _extract_from_html(
        self, html: str, source_url: str, schema: dict[str, Any]
    ) -> dict[str, Any] | None:
        # Firecrawl v2 no longer accepts pre-rendered `html` in scrape requests.
        # Structured extraction runs against the final navigated URL instead.
        _ = html
        payload = {
            "url": source_url,
            "formats": ["extract"],
            "extract": {"schema": schema},
        }
        try:
            async with httpx.AsyncClient(timeout=max(self._timeout, 180.0)) as client:
                resp = await client.post(f"{self._base_url}/v1/scrape", json=payload)
                resp.raise_for_status()
                return _from_firecrawl_response(resp.json(), source_url).json_data
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise TargetBlockedError(f"Firecrawl received 429 for {source_url}")
            raise FirecrawlUnavailableError(
                upstream_detail=f"HTTP {exc.response.status_code}: {exc.response.text[:200]}"
            )
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise FirecrawlUnavailableError(upstream_detail=str(exc))
