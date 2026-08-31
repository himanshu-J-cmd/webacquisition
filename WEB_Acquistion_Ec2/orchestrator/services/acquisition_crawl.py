from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Awaitable

from shared.acquisition_session import (
    AcquisitionSessionConfig,
    AcquisitionSessionTracker,
    acquisition_config_from_values,
    enforce_break_if_due,
)
from shared.types import CrawlRequest


@dataclass
class CrawlAcquisitionContext:
    config: AcquisitionSessionConfig
    tracker: AcquisitionSessionTracker


def create_crawl_acquisition_context(body: CrawlRequest, settings: Any) -> CrawlAcquisitionContext:
    config = acquisition_config_from_values(
        body.acquisition_session_max_seconds,
        body.acquisition_pause_min_seconds,
        body.acquisition_pause_max_seconds,
        default_max_seconds=settings.acquisition_session_max_seconds,
        default_pause_min_seconds=settings.acquisition_pause_min_seconds,
        default_pause_max_seconds=settings.acquisition_pause_max_seconds,
    )
    return CrawlAcquisitionContext(config=config, tracker=AcquisitionSessionTracker())


async def _dispatch_session_webhook(
    ctx: Any,
    job_id: str,
    job: Any,
    event: str,
    *,
    pause_seconds: float | None = None,
) -> None:
    if not job.webhook_url:
        return
    webhook_allowed, webhook_reason = await ctx.network_guard.is_url_allowed(job.webhook_url)
    if not webhook_allowed:
        return
    payload: dict[str, Any] = {
        "event": event,
        "job_id": job_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "acquisition_sessions_completed": job.acquisition_sessions_completed,
    }
    if pause_seconds is not None:
        payload["pause_seconds"] = pause_seconds
    await ctx.webhook_handler.dispatch_webhook(
        redis_client=ctx.redis,
        job_id=job_id,
        webhook_url=job.webhook_url,
        webhook_secret=job.webhook_secret or None,
        payload=payload,
    )


async def maybe_enforce_crawl_break(
    acq: CrawlAcquisitionContext,
    job_id: str,
    domain: str,
    job: Any,
    ctx: Any,
    *,
    stream_emit: Callable[[dict], Awaitable[None]] | None = None,
) -> tuple[bool, Any]:
    """Pause crawl when active time exceeds limit. Returns (stop_crawl, job)."""

    async def _is_cancelled() -> bool:
        current = await ctx.job_store.get(job_id)
        return bool(current and current.status == "cancelled")

    async def _refresh_lock() -> None:
        await ctx.domain_lock.refresh(domain, job_id)
        owner_lock = getattr(ctx, "job_owner_lock", None)
        if owner_lock is not None:
            await owner_lock.refresh("crawl", job_id)

    result = await enforce_break_if_due(
        acq.tracker,
        acq.config,
        is_cancelled=_is_cancelled,
        on_chunk=_refresh_lock,
    )
    if not result.paused:
        return False, job

    if await _is_cancelled():
        current = await ctx.job_store.get(job_id)
        return True, current or job

    now = datetime.now(timezone.utc).isoformat()
    job.status = "paused"
    job.last_paused_at = now
    job.last_pause_duration_seconds = result.pause_seconds
    await ctx.job_store.update(job)

    paused_event = {
        "event": "crawl.session_paused",
        "job_id": job_id,
        "pause_seconds": result.pause_seconds,
        "acquisition_sessions_completed": acq.tracker.sessions_completed,
        "timestamp": now,
    }
    if stream_emit is not None:
        await stream_emit(paused_event)
    await _dispatch_session_webhook(
        ctx, job_id, job, "crawl.session_paused", pause_seconds=result.pause_seconds
    )

    if result.cancelled:
        current = await ctx.job_store.get(job_id)
        return True, current or job

    job.status = "running"
    job.acquisition_sessions_completed = acq.tracker.sessions_completed
    job.last_pause_duration_seconds = result.pause_seconds
    await ctx.job_store.update(job)
    await _refresh_lock()

    resumed_event = {
        "event": "crawl.session_resumed",
        "job_id": job_id,
        "acquisition_sessions_completed": acq.tracker.sessions_completed,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if stream_emit is not None:
        await stream_emit(resumed_event)
    await _dispatch_session_webhook(ctx, job_id, job, "crawl.session_resumed")

    return False, job
