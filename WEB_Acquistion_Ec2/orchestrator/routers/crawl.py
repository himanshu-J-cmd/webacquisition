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
import asyncio
import fnmatch
import re
from urllib.parse import urljoin, urlparse, urlunparse
from fastapi import APIRouter, Request, HTTPException
from shared.types import CrawlRequest, ExtractedDocument, ScrapeRequest
from shared.exceptions import PlatformError, TargetBlockedError
from orchestrator.cache.cache_policy import CachePolicy

router = APIRouter(prefix="/crawl", tags=["crawl"])


@router.post("", status_code=202)
async def start_crawl(body: CrawlRequest, request: Request) -> dict:
    ctx = request.app.state
    domain = urlparse(body.seed_url).netloc

    # Acquire domain lock (returns 409 if another job holds it)
    import uuid
    job_id = str(uuid.uuid4())
    await ctx.domain_lock.acquire(domain, job_id)

    # Discover pages via Firecrawl crawl start (gets list), then process in-platform
    try:
        pages = await _discover_pages(body, ctx)
    except Exception as exc:
        await ctx.domain_lock.release(domain, job_id)
        raise

    job = await ctx.job_store.create(seed_url=body.seed_url, pages=pages, job_id=job_id)
    job.status = "running"
    await ctx.job_store.update(job)

    # Run crawl in background
    asyncio.create_task(_run_crawl(job.job_id, body, pages, domain, ctx))

    return {"status": "accepted", "job_id": job.job_id}


@router.get("/{job_id}")
async def crawl_status(job_id: str, request: Request) -> dict:
    ctx = request.app.state
    job = await ctx.job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    return {"job": job.model_dump()}


@router.delete("/{job_id}", status_code=204)
async def cancel_crawl(job_id: str, request: Request):
    ctx = request.app.state
    job = await ctx.job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    job.status = "cancelled"
    await ctx.job_store.update(job)
    domain = urlparse(job.seed_url).netloc
    await ctx.domain_lock.release(domain, job_id)


async def _discover_pages(body: CrawlRequest, ctx) -> list[str]:
    from shared.exceptions import FirecrawlUnavailableError
    try:
        fc_job_id = await ctx.firecrawl.crawl_start(body)
        # Poll until Firecrawl returns the URL list
        status = {}
        for _ in range(20):
            await asyncio.sleep(2)
            status = await ctx.firecrawl.crawl_status(fc_job_id)
            if status.get("status") in ("completed", "failed"):
                break
        urls = [item.get("url", "") for item in status.get("data", [])]
        pages = _normalize_pages(urls, body)
        if len(pages) > 1 or body.max_pages <= 1:
            return pages
    except FirecrawlUnavailableError:
        pass

    return await _discover_pages_from_seed_links(body, ctx)


async def _discover_pages_from_seed_links(body: CrawlRequest, ctx) -> list[str]:
    scrape_req = ScrapeRequest(url=body.seed_url, formats=["markdown"], cache_mode=body.cache_mode)
    doc = await ctx.firecrawl.scrape(scrape_req)
    links = re.findall(r"\]\(([^)]+)\)", doc.markdown or "")
    return _normalize_pages([body.seed_url, *links], body)


def _normalize_pages(urls: list[str], body: CrawlRequest) -> list[str]:
    seed = urlparse(body.seed_url)
    pages: list[str] = []
    seen: set[str] = set()

    for raw_url in urls:
        url = _canonical_url(raw_url, body.seed_url)
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or parsed.netloc != seed.netloc:
            continue
        if not _path_allowed(url, body):
            continue
        if url in seen:
            continue
        seen.add(url)
        pages.append(url)
        if len(pages) >= body.max_pages:
            break

    return pages or [body.seed_url]


def _canonical_url(raw_url: str, seed_url: str) -> str:
    url = raw_url.strip()
    if not url or url.startswith(("javascript:", "mailto:", "tel:")):
        return ""
    parsed = urlparse(urljoin(seed_url, url))
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, ""))


def _path_allowed(url: str, body: CrawlRequest) -> bool:
    parsed = urlparse(url)
    candidates = [url, parsed.path or "/"]
    if body.include_paths and not any(
        fnmatch.fnmatch(candidate, pattern)
        for pattern in body.include_paths
        for candidate in candidates
    ):
        return False
    if body.exclude_paths and any(
        fnmatch.fnmatch(candidate, pattern)
        for pattern in body.exclude_paths
        for candidate in candidates
    ):
        return False
    return True


async def _run_crawl(job_id: str, body: CrawlRequest, pages: list[str], domain: str, ctx) -> None:
    policy = CachePolicy(body.cache_mode)
    job = await ctx.job_store.get(job_id)
    if not job:
        return

    for i, url in enumerate(pages):
        if job.status == "cancelled":
            break

        scrape_req = ScrapeRequest(url=url, formats=["markdown"], cache_mode=body.cache_mode)
        params = {"formats": ["markdown"]}

        try:
            if policy.use_l1:
                cached = await ctx.l1_cache.get(url, params, [])
                if cached:
                    job.completed_pages += 1
                    await ctx.job_store.update(job)
                    continue

            doc = await ctx.firecrawl.scrape(scrape_req)

            if policy.write_l1:
                await ctx.l1_cache.set(url, params, [], doc)

            job.completed_pages += 1
        except TargetBlockedError:
            job.status = "blocked"
            job.error = f"429 detected at page {i + 1} ({url}). Crawl halted."
            await ctx.job_store.update(job)
            await ctx.domain_lock.release(domain, job_id)
            return
        except Exception as exc:
            job.failed_pages += 1
        finally:
            await ctx.job_store.update(job)

        if body.per_domain_delay_ms:
            await asyncio.sleep(body.per_domain_delay_ms / 1000)

    job.status = "completed" if job.status == "running" else job.status
    await ctx.job_store.update(job)
    await ctx.domain_lock.release(domain, job_id)
