"""Scheduled daily browser-session purge at the acquisition window boundary."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from orchestrator.services.acquisition_window_guard import window_config_from_settings
from shared.acquisition_window import (
    is_scheduled_purge_moment,
    mark_window_closed,
    next_window_resume_at,
    purge_lock_key,
)


async def purge_all_browser_sessions(app_state: Any, logger: logging.Logger) -> dict:
    """Kill in-memory browser tabs and clear Redis session registry."""
    released = await app_state.crawl4ai.purge_browser_sessions()
    purged = await app_state.browser_session_store.purge_all()
    logger.info(
        "scheduled acquisition window purge: released=%d redis_purged=%d",
        len(released),
        len(purged),
    )
    return {"released": released, "redis_purged": purged}


async def run_scheduled_purge(app_state: Any, logger: logging.Logger) -> bool:
    """Purge sessions once per day; returns True when this instance ran the purge."""
    config = window_config_from_settings(app_state.settings)
    if not config.enabled:
        return False

    now_utc = datetime.now(timezone.utc)
    resume_at = next_window_resume_at(config, now_utc)
    ttl_seconds = max(60, int((resume_at - now_utc).total_seconds()) + 60)

    lock_key = purge_lock_key(config, now_utc)
    acquired = await app_state.redis.set(lock_key, b"1", nx=True, ex=300)
    if not acquired:
        return False

    await purge_all_browser_sessions(app_state, logger)
    await mark_window_closed(
        app_state.redis,
        resume_at.isoformat(),
        ttl_seconds=ttl_seconds,
    )
    logger.info(
        "acquisition window closed until %s (purged browser sessions)",
        resume_at.isoformat(),
    )
    return True


async def acquisition_window_scheduler_loop(app, logger: logging.Logger) -> None:
    """Background loop: fire daily purge at configured local time (default 01:30 IST)."""
    config = window_config_from_settings(app.state.settings)
    if not config.enabled:
        logger.info("acquisition window scheduler disabled")
        return

    logger.info(
        "acquisition window scheduler active purge=%02d:%02d %s resume=%02d:%02d",
        config.purge_hour,
        config.purge_minute,
        config.timezone,
        config.resume_hour,
        config.resume_minute,
    )
    last_purge_key: str | None = None

    while True:
        try:
            await asyncio.sleep(30)
            config = window_config_from_settings(app.state.settings)
            if not config.enabled:
                continue

            now_utc = datetime.now(timezone.utc)
            if not is_scheduled_purge_moment(config, now_utc):
                continue

            lock_key = purge_lock_key(config, now_utc)
            if lock_key == last_purge_key:
                continue

            if await run_scheduled_purge(app.state, logger):
                last_purge_key = lock_key
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("acquisition window scheduler error")
