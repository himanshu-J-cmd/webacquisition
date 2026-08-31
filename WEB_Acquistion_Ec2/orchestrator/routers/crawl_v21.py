from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, HttpUrl, model_validator
from shared.pacing import pace_before_next_request, pacing_from_request
from typing import Optional, List
from datetime import datetime
import asyncio
import uuid

router = APIRouter(prefix="/api", tags=["crawl-v2.1"])


class CrawlRequestV21(BaseModel):
    """v.2.1 crawl request with webhook and streaming support."""

    seed_url: str
    include_paths: Optional[List[str]] = None
    exclude_paths: Optional[List[str]] = None
    delay_min_seconds: float = Field(default=5.0, ge=0)
    delay_max_seconds: float = Field(default=20.0, ge=0)
    per_domain_delay_ms: int = Field(default=0, ge=0)
    max_pages: int = 50
    max_concurrency: int = 1

    # v.2.1: Webhook support
    webhook_url: Optional[HttpUrl] = None
    webhook_secret: Optional[str] = None
    async_mode: bool = False  # If True, return immediately with job_id

    # v.2.1: Streaming support
    stream: bool = False  # If True, return NDJSON stream

    @model_validator(mode="after")
    def validate_pacing(self) -> CrawlRequestV21:
        if self.delay_min_seconds > self.delay_max_seconds:
            raise ValueError(
                f"delay_min_seconds ({self.delay_min_seconds}) must be <= "
                f"delay_max_seconds ({self.delay_max_seconds})"
            )
        return self


class CrawlResponseAsync(BaseModel):
    """Response for async crawl requests."""

    job_id: str
    status: str  # "queued"
    webhook_url: Optional[str] = None
    estimated_duration_seconds: Optional[int] = None


@router.post("/crawl")
async def start_crawl(body: CrawlRequestV21, ctx):
    """
    Start a crawl job with v.2.1 features.

    Supports:
    - Streaming: Returns NDJSON stream of results
    - Async + Webhooks: Fire-and-forget with webhook notification
    - Traditional blocking: Wait for all results (v.2.0 behavior)

    Returns:
        202 Accepted (async) with job_id
        200 OK (blocking) with results
        200 OK (streaming) with chunked response
    """
    job_id = f"crawl-{uuid.uuid4().hex[:12]}"
    ctx.logger.info(
        f"Starting crawl {job_id}: {body.seed_url} (async={body.async_mode}, stream={body.stream})"
    )

    # Acquire domain lock
    async with ctx.domain_lock.lock(body.seed_url):
        # Initialize frontier
        frontier = ctx.crawl_frontier_class(
            seed_url=body.seed_url,
            include_paths=body.include_paths,
            exclude_paths=body.exclude_paths,
            max_pages=body.max_pages,
        )

        # Create job record
        ctx.job_store.create_job(
            job_id,
            {
                "status": "running",
                "start_time": datetime.utcnow().isoformat(),
                "mode": "async" if body.async_mode else ("stream" if body.stream else "blocking"),
                "webhook_url": str(body.webhook_url) if body.webhook_url else None,
            },
        )

        # Handle async mode (webhook)
        if body.async_mode:
            asyncio.create_task(
                _run_crawl_async_with_webhook(
                    job_id, body, frontier, ctx
                )
            )
            return {
                "status": "202",
                "job_id": job_id,
                "webhook_url": str(body.webhook_url) if body.webhook_url else None,
                "estimated_duration_seconds": int(
                    body.max_pages * pacing_from_request(body).expected_delay_seconds()
                ),
            }

        # Handle streaming mode
        if body.stream:
            async def stream_results():
                try:
                    async for line in _run_crawl_streaming(job_id, body, frontier, ctx):
                        yield line
                except Exception as e:
                    ctx.logger.error(f"Streaming error for {job_id}: {e}")
                    yield f'{{"error": "{str(e)}"}}\n'

            return StreamingResponse(
                stream_results(),
                media_type="application/x-ndjson",
            )

        # Handle blocking mode (v.2.0 behavior)
        results = await _run_crawl_blocking(job_id, body, frontier, ctx)
        return results


async def _run_crawl_async_with_webhook(job_id: str, body: CrawlRequestV21, frontier, ctx):
    """Background task: Run crawl and call webhook on completion."""
    try:
        results = await _run_crawl_blocking(job_id, body, frontier, ctx)
        ctx.job_store.update_job(job_id, {"status": "completed"})

        # Call webhook if configured
        if body.webhook_url:
            webhook_payload = {
                "event": "crawl.completed",
                "job_id": job_id,
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "duration_seconds": results.get("duration_seconds", 0),
                "result": {
                    "pages_fetched": results.get("pages_fetched", 0),
                    "pages_failed": results.get("pages_failed", 0),
                    "cache_hits": results.get("cache_hits", 0),
                },
            }

            # Store results in S3 and add pre-signed URL
            try:
                url, expiry = await ctx.result_store.store_results(job_id, results)
                webhook_payload["result"]["results_s3_url"] = url
                webhook_payload["result"]["results_s3_expires_at"] = expiry
            except Exception as e:
                ctx.logger.error(f"Failed to store results for {job_id}: {e}")

            # Call webhook with retries
            success = await ctx.webhook_handler.call_webhook(
                job_id,
                str(body.webhook_url),
                body.webhook_secret,
                webhook_payload,
                dlq_callback=lambda jid, attempt, err: ctx.job_store.enqueue_webhook_retry(
                    jid, attempt, err
                ),
            )

            if success:
                ctx.logger.info(f"Webhook delivery succeeded for {job_id}")
            else:
                ctx.logger.warning(f"Webhook delivery failed for {job_id}")

    except Exception as e:
        ctx.logger.error(f"Async crawl failed for {job_id}: {e}")
        ctx.job_store.update_job(job_id, {"status": "failed", "error": str(e)})


async def _run_crawl_streaming(job_id: str, body: CrawlRequestV21, frontier, ctx):
    """Stream crawl results as NDJSON (one page per line)."""
    page_count = 0
    pages_failed = 0
    start_time = datetime.utcnow()

    try:
        # Iterate through frontier
        while not frontier.is_complete():
            url = frontier.pop_next()
            if not url:
                await asyncio.sleep(0.1)
                continue

            page_count += 1

            # Check L1 cache
            cached = ctx.cache.get_l1(url)
            if cached:
                # Yield cached result
                yield json_line({
                    "page": page_count,
                    "url": url,
                    "status": "ok",
                    "cached": True,
                    "formats": cached.get("formats", {}),
                })

                # Discover links from cached content
                links = frontier.discover_and_enqueue(url, cached.get("html", ""))
                continue

            # Fetch from Crawl4AI
            try:
                result = await ctx.crawl4ai.scrape(body)
                yield json_line({
                    "page": page_count,
                    "url": url,
                    "status": "ok",
                    "cached": False,
                    "formats": result.get("formats", {}),
                })

                # Discover links from result
                links = frontier.discover_and_enqueue(url, result.get("html", ""))

            except Exception as e:
                pages_failed += 1
                yield json_line({
                    "page": page_count,
                    "url": url,
                    "status": "error",
                    "error": str(e),
                })

            await pace_before_next_request(pacing_from_request(body))

    finally:
        # Send final summary
        duration = (datetime.utcnow() - start_time).total_seconds()
        yield json_line({
            "completed": True,
            "job_id": job_id,
            "pages_fetched": page_count - pages_failed,
            "pages_failed": pages_failed,
            "duration_seconds": int(duration),
            "timestamp": datetime.utcnow().isoformat() + "Z",
        })

        ctx.job_store.update_job(job_id, {
            "status": "completed",
            "pages_fetched": page_count - pages_failed,
            "pages_failed": pages_failed,
            "duration_seconds": int(duration),
        })


async def _run_crawl_blocking(job_id: str, body: CrawlRequestV21, frontier, ctx):
    """Traditional blocking crawl (v.2.0 behavior)."""
    pages = []
    pages_failed = 0
    cache_hits = 0
    start_time = datetime.utcnow()

    while not frontier.is_complete():
        url = frontier.pop_next()
        if not url:
            await asyncio.sleep(0.1)
            continue

        # Check L1 cache
        cached = ctx.cache.get_l1(url)
        if cached:
            cache_hits += 1
            pages.append(cached)

            # Discover links from cached content
            frontier.discover_and_enqueue(url, cached.get("html", ""))
            continue

        # Fetch from Crawl4AI
        try:
            result = await ctx.crawl4ai.scrape(body)
            pages.append(result)

            # Discover links from result
            frontier.discover_and_enqueue(url, result.get("html", ""))

        except Exception as e:
            pages_failed += 1
            ctx.logger.warning(f"Failed to fetch {url}: {e}")

        await pace_before_next_request(pacing_from_request(body))

    duration = (datetime.utcnow() - start_time).total_seconds()

    return {
        "job_id": job_id,
        "status": "completed",
        "pages": pages,
        "pages_fetched": len(pages) - pages_failed,
        "pages_failed": pages_failed,
        "cache_hits": cache_hits,
        "duration_seconds": int(duration),
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }


def json_line(obj: dict) -> str:
    """Convert dict to NDJSON line."""
    import json

    return json.dumps(obj) + "\n"
