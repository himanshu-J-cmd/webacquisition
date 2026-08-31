"""Bridge platform BrowserAction sequences to Crawl4AI Playwright hooks."""
from __future__ import annotations

from typing import Any

from playwright.async_api import BrowserContext, Page

from shared import logging as slog
from shared.action_runner import execute_sequence
from shared.exceptions import PlatformError
from shared.types import BrowserAction, ScrapeRequest

logger = slog.get_logger(__name__)

_CF_WAIT_JS = """
() => {
    const t = (document.title || '').toLowerCase();
    const body = (document.body?.innerText || '').slice(0, 8000).toLowerCase();
    const blocked =
        t.includes('just a moment') ||
        t.includes('attention required') ||
        body.includes('checking your browser') ||
        body.includes('verify you are human') ||
        body.includes('cf-browser-verification');
    return !blocked;
}
"""


async def wait_out_of_cloudflare(page: Page, timeout_ms: int) -> None:
    """Wait until common Cloudflare interstitial text is gone."""
    try:
        await page.wait_for_function(_CF_WAIT_JS, timeout=timeout_ms)
    except Exception as exc:
        logger.warning(f"cloudflare_wait_timeout: {exc}")


def scrape_request_needs_antibot_browser(body: ScrapeRequest) -> bool:
    """True when actions should run via Crawl4AI (not headless browser-service)."""
    mode = (body.browser_mode or "default").strip().lower()
    return (
        mode in ("undetected", "stealth")
        or body.enable_stealth
        or body.headless is False
        or body.skip_navigation
    )


def attach_action_hooks(
    crawler: Any,
    actions: list[BrowserAction],
    page_timeout_ms: int,
    min_action_interval_seconds: float = 0.0,
    max_action_interval_seconds: float | None = None,
    last_start: float | None = None,
    last_start_out: list[float | None] | None = None,
) -> list[PlatformError]:
    """Register after_goto hook; returns a list that will hold any PlatformError raised by actions.

    ``last_start_out`` is a one-slot list updated with the monotonic start of
    the last action so the caller can persist session+domain pacing.
    """
    captured: list[PlatformError] = []

    async def after_goto(
        page: Page,
        context: BrowserContext,
        url: str,
        response: Any,
        **kwargs: Any,
    ) -> Page:
        del context, url, response, kwargs
        await wait_out_of_cloudflare(page, min(page_timeout_ms, 90000))
        if actions:
            try:
                _, started = await execute_sequence(
                    page,
                    actions,
                    min_interval_seconds=min_action_interval_seconds,
                    max_interval_seconds=max_action_interval_seconds,
                    last_start=last_start,
                )
                if last_start_out is not None:
                    last_start_out[0] = started
            except PlatformError as exc:
                captured.append(exc)
                raise
        return page

    crawler.crawler_strategy.set_hook("after_goto", after_goto)
    return captured


def clear_action_hooks(crawler: Any) -> None:
    """Remove action hooks so later scrapes on the shared crawler are unaffected."""

    async def _noop(page: Page, **kwargs: Any) -> Page:
        return page

    try:
        crawler.crawler_strategy.set_hook("after_goto", _noop)
    except Exception:
        pass
