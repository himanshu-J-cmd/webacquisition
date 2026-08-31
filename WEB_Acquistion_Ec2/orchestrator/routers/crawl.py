import asyncio
import uuid
import json
import time
from urllib.parse import urlparse
from datetime import datetime, timezone
from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import StreamingResponse, JSONResponse

from shared.types import CrawlRequest, ScrapeRequest
from shared.pacing import pace_before_next_request, pacing_from_request
from shared.exceptions import PlatformError, TargetBlockedError
from shared import logging as slog
from orchestrator.cache.cache_policy import CachePolicy
from orchestrator.enterprise import Permission
from orchestrator.enterprise.storage_security import StorageSecurity
from orchestrator.dependencies import require_permission, get_current_user
from orchestrator.services.acquisition_crawl import (
    create_crawl_acquisition_context,
    maybe_enforce_crawl_break,
)
from orchestrator.services.acquisition_window_guard import enforce_acquisition_window_open
from orchestrator.services.scrape_identity import (
    bind_scrape_identity,
    log_extra,
    owner_fields,
    resolve_owner_via_store,
)

logger = slog.get_logger(__name__)
router = APIRouter(prefix="/crawl", tags=["crawl"])


async def _release_crawl_locks(ctx, job_id: str, lock_domain: str, oem_username: str | None) -> None:
    """Release owner lock (domain+username) and/or legacy domain lock."""
    if oem_username:
        await ctx.job_owner_lock.release("crawl", job_id)
    await ctx.domain_lock.release(lock_domain, job_id)


@router.post("", status_code=202)
async def start_crawl(
    body: CrawlRequest,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
) -> dict:
    """Start a new crawl job. Returns 202 with job_id; crawl runs in background. Or streams NDJSON if stream=True."""
    ctx = request.app.state
    domain, oem_username = resolve_owner_via_store(
        getattr(ctx, "browser_session_store", None),
        url=body.seed_url,
        username=body.username,
    )
    # Domain lock + frontier still key on the seed host (not family apex).
    lock_domain = urlparse(body.seed_url).netloc or domain
    bind_scrape_identity(request, domain or lock_domain, oem_username)
    owner = owner_fields(domain or lock_domain, oem_username)
    enforce_acquisition_window_open(ctx.settings, domain or lock_domain)
    user_payload, user_token = current_user

    if not oem_username:
        raise HTTPException(
            status_code=400,
            detail="username is required (one active crawl per domain + username)",
        )

    job_id = str(uuid.uuid4())

    # Exclusive owner lock (domain + username), same pattern as scrape sessions.
    await ctx.job_owner_lock.claim(
        "crawl",
        job_id,
        url=body.seed_url,
        username=oem_username,
    )

    try:
        # Initialize frontier with seed URL
        await ctx.crawl_frontier.initialize(job_id, body)

        # Create job record with explicit job_id
        job = await ctx.job_store.create(job_id=job_id, seed_url=body.seed_url, pages=[])
        job.status = "running"
        job.webhook_url = body.webhook_url
        job.webhook_secret = body.webhook_secret
        await ctx.job_store.update(job)

        logger.info(
            "crawl_accepted job_id=%s domain=%s username=%s",
            job_id,
            owner.get("domain"),
            owner.get("username"),
            extra=log_extra(owner.get("domain"), owner.get("username"), session_id=job_id, status="accepted"),
        )

        # Streaming response
        if body.stream:
            return StreamingResponse(
                _run_crawl_streaming(
                    job_id, body, lock_domain, ctx, user_payload.user_id, user_payload.username, oem_username
                ),
                media_type="application/x-ndjson",
                status_code=200,
            )

        # Background job
        asyncio.create_task(
            _run_crawl(
                job_id, body, lock_domain, ctx, user_payload.user_id, user_payload.username, oem_username
            )
        )

        return {"status": "accepted", "job_id": job_id, **owner}

    except Exception as exc:
        await _release_crawl_locks(ctx, job_id, lock_domain, oem_username)
        raise


@router.get("/{job_id}")
async def crawl_status(
    job_id: str,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_READ)),
) -> dict:
    """Get current crawl job status."""
    ctx = request.app.state
    job = await ctx.job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    frontier_stats = await ctx.crawl_frontier.get_stats(job_id)
    return {
        "job": job.model_dump(),
        "frontier": frontier_stats,
    }


@router.delete("/{job_id}", status_code=204)
async def cancel_crawl(
    job_id: str,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
):
    """Cancel a running crawl job."""
    ctx = request.app.state
    job = await ctx.job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    job.status = "cancelled"
    await ctx.job_store.update(job)
    domain = urlparse(job.seed_url).netloc
    await ctx.job_owner_lock.release("crawl", job_id)
    await ctx.domain_lock.release(domain, job_id)


async def _run_crawl(
    job_id: str,
    body: CrawlRequest,
    domain: str,
    ctx,
    user_id: str,
    username: str,
    oem_username: str | None = None,
) -> None:
    """
    Main crawl loop. Manages frontier, pacing, link discovery, and resume semantics.

    Running in background; updates job state to DynamoDB as it progresses.
    """
    policy = CachePolicy(body.cache_mode)

    job = await ctx.job_store.get(job_id)
    if not job:
        return

    acq_ctx = create_crawl_acquisition_context(body, ctx.settings)

    try:
        while True:
            # Check for cancellation
            job = await ctx.job_store.get(job_id)
            if job and job.status == "cancelled":
                break

            # Pop next URL from frontier
            url = await ctx.crawl_frontier.pop_next(job_id)
            if not url:
                break

            if job.total_pages >= body.max_pages:
                break

            stop_crawl, job = await maybe_enforce_crawl_break(
                acq_ctx, job_id, domain, job, ctx
            )
            if stop_crawl:
                break

            current_page = job.total_pages + 1
            page_started = time.monotonic()
            # Scrape the URL
            scrape_req = ScrapeRequest(
                url=url,
                formats=["markdown", "html"],
                cache_mode=body.cache_mode,
            )
            params = {"formats": ["markdown", "html"]}

            try:
                # 1. SSRF check (before policy fetches robots.txt or target fetch)
                ssrf_allowed, ssrf_reason = await ctx.network_guard.is_url_allowed(url)
                if not ssrf_allowed:
                    await ctx.audit_logger.log_policy_decision(
                        job_id, url, "ssrf_blocked", ssrf_reason, "network_guard"
                    )
                    await ctx.observability.metrics.record_policy_violation(ssrf_reason)
                    job.failed_pages += 1
                    job.total_pages += 1
                    continue

                # 2. Policy check (before fetch)
                policy_decision = await ctx.policy_engine.check_url_policy(url)
                if not policy_decision.allowed:
                    await ctx.audit_logger.log_policy_decision(
                        job_id, url, "blocked", policy_decision.reason, policy_decision.allowed_by
                    )
                    await ctx.observability.metrics.record_policy_violation(policy_decision.reason)
                    job.failed_pages += 1
                    job.total_pages += 1
                    continue

                # L1 lookup
                if policy.use_l1:
                    cached = await ctx.l1_cache.get(url, params, [])
                    if cached:
                        job.completed_pages += 1
                        job.total_pages += 1
                        # Still discover links from cached page
                        if cached.html:
                            await ctx.crawl_frontier.discover_and_enqueue(
                                job_id, url, cached, set()
                            )
                        await pace_before_next_request(pacing_from_request(body))
                        continue

                # Fetch via Crawl4AI
                doc = await ctx.crawl4ai.scrape(scrape_req)

                # 3. PII scrubbing (after fetch)
                doc_dict = {"markdown": doc.markdown, "html": doc.html, "metadata": doc.metadata} if hasattr(doc, 'markdown') else doc.model_dump()
                scrubbed_doc, pii_counts, gdpr_flag = ctx.pii_scrubber.scrub_dict(doc_dict)
                if gdpr_flag:
                    await ctx.audit_logger.log_pii_detection(job_id, pii_counts, "redacted", gdpr_flag)
                    await ctx.observability.metrics.record_pii_detection(sum(pii_counts.values()))

                # 4. Compute stable manifest hash for audit linkage.
                manifest_hash = StorageSecurity.compute_manifest_hash(scrubbed_doc)

                # 5. Audit crawl completion for this page
                await ctx.audit_logger.log_crawl_job(
                    job_id=job_id, user_id=user_id, username=username,
                    target_url=url, config_hash=manifest_hash,
                    pii_detection_count=sum(pii_counts.values()),
                    exit_status="page_completed",
                    page_number=current_page,
                )

                if policy.write_l1:
                    from shared.types import ExtractedDocument
                    await ctx.l1_cache.set(url, params, [], ExtractedDocument.model_validate(scrubbed_doc))

                # Discover and enqueue new links from this page
                await ctx.crawl_frontier.discover_and_enqueue(job_id, url, doc, set())

                job.completed_pages += 1
                job.total_pages += 1

            except TargetBlockedError as exc:
                # Anti-bot / rate-limit hard stop — halt crawl immediately.
                job.status = "blocked"
                detected = exc.block_reason or str(exc)
                job.error = f"{detected} at page {job.total_pages + 1} ({url}). Crawl halted."
                logger.warning(f"crawl_halted_429 job_id={job_id} domain={domain} url={url} page_num={job.total_pages + 1}")
                await ctx.job_store.update(job)

                # Fire webhook for blocked status (after SSRF check)
                if job.webhook_url:
                    webhook_allowed, webhook_reason = await ctx.network_guard.is_url_allowed(job.webhook_url)
                    if webhook_allowed:
                        payload = {
                            "event": "crawl.blocked",
                            "job_id": job_id,
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "error": job.error,
                            "result": {
                                "pages_fetched": job.completed_pages,
                                "pages_failed": job.failed_pages,
                                "total_pages": job.total_pages,
                            }
                        }
                        await ctx.webhook_handler.dispatch_webhook(
                            redis_client=ctx.redis,
                            job_id=job_id,
                            webhook_url=job.webhook_url,
                            webhook_secret=job.webhook_secret or None,
                            payload=payload,
                        )
                    else:
                        logger.warning(f"Webhook URL blocked by SSRF check: {job.webhook_url} ({webhook_reason})")

                # Locks released in finally
                return

            except PlatformError as exc:
                logger.warning(f"crawl_platform_error {job_id} {url}: {exc}")
                job.failed_pages += 1
                job.total_pages += 1

            except Exception as exc:
                logger.warning(f"crawl_scrape_error {job_id} {url}: {exc}")
                job.failed_pages += 1
                job.total_pages += 1

            finally:
                acq_ctx.tracker.record_active(time.monotonic() - page_started)
                await ctx.domain_lock.refresh(domain, job_id)
                await ctx.job_owner_lock.refresh("crawl", job_id)
                await ctx.job_store.update(job)

            await pace_before_next_request(pacing_from_request(body))

        # Crawl completed normally
        job.status = "completed" if job.status == "running" else job.status
        await ctx.job_store.update(job)
        logger.info(f"crawl_completed job_id={job_id} domain={domain} completed={job.completed_pages} failed={job.failed_pages}")

        # Fire webhook if configured (after SSRF check)
        if job.webhook_url:
            webhook_allowed, webhook_reason = await ctx.network_guard.is_url_allowed(job.webhook_url)
            if webhook_allowed:
                payload = {
                    "event": "crawl.completed",
                    "job_id": job_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "result": {
                        "pages_fetched": job.completed_pages,
                        "pages_failed": job.failed_pages,
                        "total_pages": job.total_pages,
                    }
                }
                await ctx.webhook_handler.dispatch_webhook(
                    redis_client=ctx.redis,
                    job_id=job_id,
                    webhook_url=job.webhook_url,
                    webhook_secret=job.webhook_secret or None,
                    payload=payload,
                )
            else:
                logger.warning(f"Webhook URL blocked by SSRF check: {job.webhook_url} ({webhook_reason})")

    finally:
        await _release_crawl_locks(ctx, job_id, domain, oem_username)


async def _run_crawl_streaming(
    job_id: str,
    body: CrawlRequest,
    domain: str,
    ctx,
    user_id: str,
    username: str,
    oem_username: str | None = None,
):
    """
    Streaming variant of _run_crawl. Yields NDJSON lines per page as results arrive.
    Final line is summary with completed/failed counts.
    """
    policy = CachePolicy(body.cache_mode)
    started_at = datetime.now(timezone.utc)

    job = await ctx.job_store.get(job_id)
    if not job:
        yield json.dumps({"error": "job not found"}) + "\n"
        return

    acq_ctx = create_crawl_acquisition_context(body, ctx.settings)

    try:
        while True:
            # Check for cancellation
            job = await ctx.job_store.get(job_id)
            if job and job.status == "cancelled":
                break

            # Pop next URL from frontier
            url = await ctx.crawl_frontier.pop_next(job_id)
            if not url:
                break

            if job.total_pages >= body.max_pages:
                break

            stream_lines: list[str] = []

            async def _stream_emit(event: dict) -> None:
                stream_lines.append(json.dumps(event) + "\n")

            stop_crawl, job = await maybe_enforce_crawl_break(
                acq_ctx, job_id, domain, job, ctx, stream_emit=_stream_emit
            )
            for line in stream_lines:
                yield line
            if stop_crawl:
                break

            current_page = job.total_pages + 1
            page_started = time.monotonic()
            scrape_req = ScrapeRequest(
                url=url,
                formats=["markdown", "html"],
                cache_mode=body.cache_mode,
            )
            params = {"formats": ["markdown", "html"]}

            try:
                # 1. SSRF check
                ssrf_allowed, ssrf_reason = await ctx.network_guard.is_url_allowed(url)
                if not ssrf_allowed:
                    await ctx.audit_logger.log_policy_decision(
                        job_id, url, "ssrf_blocked", ssrf_reason, "network_guard"
                    )
                    await ctx.observability.metrics.record_policy_violation(ssrf_reason)
                    job.failed_pages += 1
                    job.total_pages += 1
                    yield json.dumps({
                        "page": current_page,
                        "url": url,
                        "status": "ssrf_blocked",
                        "reason": ssrf_reason,
                    }) + "\n"
                    continue

                # 2. Policy check
                policy_decision = await ctx.policy_engine.check_url_policy(url)
                if not policy_decision.allowed:
                    await ctx.audit_logger.log_policy_decision(
                        job_id, url, "blocked", policy_decision.reason, policy_decision.allowed_by
                    )
                    await ctx.observability.metrics.record_policy_violation(policy_decision.reason)
                    job.failed_pages += 1
                    job.total_pages += 1
                    yield json.dumps({
                        "page": current_page,
                        "url": url,
                        "status": "blocked",
                        "reason": policy_decision.reason,
                    }) + "\n"
                    continue

                # L1 lookup
                cached = None
                if policy.use_l1:
                    cached = await ctx.l1_cache.get(url, params, [])
                    if cached:
                        job.completed_pages += 1
                        job.total_pages += 1
                        if cached.html:
                            await ctx.crawl_frontier.discover_and_enqueue(
                                job_id, url, cached, set()
                            )
                        yield json.dumps({
                            "page": current_page,
                            "url": url,
                            "status": "ok",
                            "cached": True,
                            "markdown": cached.markdown if hasattr(cached, 'markdown') else None,
                            "html": cached.html if hasattr(cached, 'html') else None,
                        }) + "\n"
                        await pace_before_next_request(pacing_from_request(body))
                        continue

                # Fetch via Crawl4AI
                doc = await ctx.crawl4ai.scrape(scrape_req)

                # 3. PII scrubbing
                doc_dict = {"markdown": doc.markdown, "html": doc.html, "metadata": doc.metadata} if hasattr(doc, 'markdown') else doc.model_dump()
                scrubbed_doc, pii_counts, gdpr_flag = ctx.pii_scrubber.scrub_dict(doc_dict)
                if gdpr_flag:
                    await ctx.audit_logger.log_pii_detection(job_id, pii_counts, "redacted", gdpr_flag)
                    await ctx.observability.metrics.record_pii_detection(sum(pii_counts.values()))

                # 4. Compute stable manifest hash for audit linkage.
                manifest_hash = StorageSecurity.compute_manifest_hash(scrubbed_doc)

                # 5. Audit
                await ctx.audit_logger.log_crawl_job(
                    job_id=job_id, user_id=user_id, username=username,
                    target_url=url, config_hash=manifest_hash,
                    pii_detection_count=sum(pii_counts.values()),
                    exit_status="page_completed",
                    page_number=current_page,
                )

                if policy.write_l1:
                    from shared.types import ExtractedDocument
                    await ctx.l1_cache.set(url, params, [], ExtractedDocument.model_validate(scrubbed_doc))

                # Discover links
                await ctx.crawl_frontier.discover_and_enqueue(job_id, url, doc, set())

                job.completed_pages += 1
                job.total_pages += 1

                # Yield result line
                yield json.dumps({
                    "page": current_page,
                    "url": url,
                    "status": "ok",
                    "cached": False,
                    "markdown": scrubbed_doc.get("markdown"),
                    "html": scrubbed_doc.get("html"),
                }) + "\n"

            except TargetBlockedError as exc:
                job.status = "blocked"
                detected = exc.block_reason or str(exc)
                job.error = f"{detected} at page {job.total_pages + 1} ({url}). Crawl halted."
                logger.warning(f"crawl_halted_429_streaming job_id={job_id} domain={domain} url={url} page_num={job.total_pages + 1}")
                await ctx.job_store.update(job)

                # Dispatch blocked webhook before breaking
                if job.webhook_url:
                    webhook_allowed, webhook_reason = await ctx.network_guard.is_url_allowed(job.webhook_url)
                    if webhook_allowed:
                        payload = {
                            "event": "crawl.blocked",
                            "job_id": job_id,
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "error": job.error,
                            "result": {
                                "pages_fetched": job.completed_pages,
                                "pages_failed": job.failed_pages,
                                "total_pages": job.total_pages,
                            }
                        }
                        await ctx.webhook_handler.dispatch_webhook(
                            redis_client=ctx.redis,
                            job_id=job_id,
                            webhook_url=job.webhook_url,
                            webhook_secret=job.webhook_secret or None,
                            payload=payload,
                        )
                    else:
                        logger.warning(f"Webhook URL blocked by SSRF check: {job.webhook_url} ({webhook_reason})")

                break

            except PlatformError as exc:
                logger.warning(f"crawl_platform_error {job_id} {url}: {exc}")
                job.failed_pages += 1
                job.total_pages += 1
                yield json.dumps({
                    "page": current_page,
                    "url": url,
                    "status": "error",
                    "error": str(exc),
                }) + "\n"

            except Exception as exc:
                logger.warning(f"crawl_scrape_error {job_id} {url}: {exc}")
                job.failed_pages += 1
                job.total_pages += 1
                yield json.dumps({
                    "page": current_page,
                    "url": url,
                    "status": "error",
                    "error": str(exc),
                }) + "\n"

            finally:
                acq_ctx.tracker.record_active(time.monotonic() - page_started)
                await ctx.domain_lock.refresh(domain, job_id)
                await ctx.job_owner_lock.refresh("crawl", job_id)
                await ctx.job_store.update(job)

            await pace_before_next_request(pacing_from_request(body))

        # Final summary
        job.status = "completed" if job.status == "running" else job.status
        await ctx.job_store.update(job)

        duration_seconds = (datetime.now(timezone.utc) - started_at).total_seconds()
        yield json.dumps({
            "completed": True,
            "job_id": job_id,
            "pages_fetched": job.completed_pages,
            "pages_failed": job.failed_pages,
            "total_pages": job.total_pages,
            "duration_seconds": duration_seconds,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }) + "\n"

        logger.info(f"crawl_completed_streaming job_id={job_id} domain={domain} completed={job.completed_pages} failed={job.failed_pages}")

        # Fire webhook if configured (after streaming completes)
        if job.webhook_url:
            webhook_allowed, webhook_reason = await ctx.network_guard.is_url_allowed(job.webhook_url)
            if webhook_allowed:
                payload = {
                    "event": "crawl.completed",
                    "job_id": job_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "result": {
                        "pages_fetched": job.completed_pages,
                        "pages_failed": job.failed_pages,
                        "total_pages": job.total_pages,
                    }
                }
                await ctx.webhook_handler.dispatch_webhook(
                    redis_client=ctx.redis,
                    job_id=job_id,
                    webhook_url=job.webhook_url,
                    webhook_secret=job.webhook_secret or None,
                    payload=payload,
                )
            else:
                logger.warning(f"Webhook URL blocked by SSRF check: {job.webhook_url} ({webhook_reason})")

    finally:
        await _release_crawl_locks(ctx, job_id, domain, oem_username)
