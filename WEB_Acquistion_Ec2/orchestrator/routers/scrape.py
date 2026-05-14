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
import httpx
from urllib.parse import urlparse
from fastapi import APIRouter, Request, HTTPException
from shared.types import ScrapeRequest, ExtractedDocument
from shared.exceptions import PlatformError
from orchestrator.cache.cache_policy import CachePolicy
from orchestrator.services.status_mapper import map_upstream_error

router = APIRouter(prefix="/scrape", tags=["scrape"])


def _document_payload(doc: ExtractedDocument, formats: list[str]) -> dict:
    """Honor requested formats and attach UTF-8 byte counts for large payloads."""
    data = doc.model_dump()
    if "markdown" not in formats:
        data["markdown"] = None
    if "html" not in formats:
        data["html"] = None
    if "json" not in formats:
        data["json_data"] = None
    md = data.get("markdown") or ""
    html = data.get("html") or ""
    data["markdown_bytes"] = len(md.encode("utf-8"))
    data["html_bytes"] = len(html.encode("utf-8"))
    return data


@router.post("")
async def scrape(body: ScrapeRequest, request: Request) -> dict:
    ctx = request.app.state
    policy = CachePolicy(body.cache_mode)
    domain = urlparse(body.url).netloc
    params = {
        "formats": body.formats,
        "schema": body.schema_,
        "headed_browser": body.headed_browser,
        "stealth": body.stealth,
    }
    actions = [a.model_dump() for a in body.actions]

    # L1 lookup
    if policy.use_l1:
        cached = await ctx.l1_cache.get(body.url, params, actions)
        if cached:
            return {"status": "ok", "document": _document_payload(cached, body.formats)}

    if policy.cache_only:
        await ctx.l1_cache.require(body.url, params, actions)

    # Route: browser actions needed?
    try:
        if body.actions or body.headed_browser or body.stealth:
            doc = await _scrape_with_browser(body, ctx)
        else:
            doc = await ctx.firecrawl.scrape(body)
    except PlatformError:
        raise
    except Exception as exc:
        raise map_upstream_error(exc, domain)

    if policy.write_l1:
        await ctx.l1_cache.set(body.url, params, actions, doc)

    return {"status": "ok", "document": _document_payload(doc, body.formats)}


async def _scrape_with_browser(body: ScrapeRequest, ctx) -> ExtractedDocument:
    cfg = ctx.settings
    client_timeout_s = (body.timeout_ms / 1000) + 120
    async with httpx.AsyncClient(timeout=client_timeout_s) as client:
        resp = await client.post(
            f"{cfg.browser_service_url}/render",
            json={
                "url": body.url,
                "actions": [a.model_dump() for a in body.actions],
                "timeout_ms": body.timeout_ms,
                "headed_browser": body.headed_browser,
                "stealth": body.stealth,
            },
        )
        try:
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text
            try:
                parsed = exc.response.json()
                detail = parsed.get("detail", detail)
                if isinstance(detail, dict):
                    detail = detail.get("detail", str(detail))
            except ValueError:
                pass
            raise PlatformError(exc.response.status_code, str(detail)) from exc
        rendered = resp.json()
        rendered_html = rendered["html"]
        source_url = rendered.get("url") or body.url

    # Full rendered HTML → local markdown/html; schema extraction via Firecrawl when requested
    return await ctx.firecrawl.scrape_html(
        rendered_html,
        source_url,
        formats=body.formats,
        schema=body.schema_,
    )
