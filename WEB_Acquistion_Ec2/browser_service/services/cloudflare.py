# Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
from __future__ import annotations

import time

from playwright.async_api import Page
from shared.exceptions import PlatformError

_CF_HTML_MARKERS = (
    "challenge-platform",
    "cf-browser-verification",
    "checking your browser",
    "enable javascript and cookies to continue",
    "cdn-cgi/challenge-platform",
    "cf-challenge",
    "turnstile",
)

_CF_TITLE_MARKERS = (
    "just a moment",
    "attention required",
    "please wait",
)


async def is_cloudflare_page(page: Page) -> bool:
    try:
        title = (await page.title() or "").lower()
        if any(marker in title for marker in _CF_TITLE_MARKERS):
            return True
        html = (await page.content() or "").lower()
        if "cdn-cgi/challenge-platform" in html or "cf-browser-verification" in html:
            return True
        if "challenge-platform" in html and "cloudflare" in html:
            return True
        if "just a moment" in html and "cloudflare" in html:
            return True
        return False
    except Exception:
        return False


async def wait_for_cloudflare(page: Page, timeout_ms: int = 45_000) -> None:
    """Wait until Cloudflare interstitial clears or raise if it never does."""
    if not await is_cloudflare_page(page):
        return

    deadline = time.monotonic() + (timeout_ms / 1000)
    while time.monotonic() < deadline:
        try:
            await page.wait_for_timeout(1000)
        except Exception as exc:
            if "closed" in str(exc).lower():
                raise PlatformError(
                    400,
                    "Browser closed during Cloudflare challenge. "
                    "Keep the headed browser window open until the scrape completes.",
                ) from exc
            raise
        if not await is_cloudflare_page(page):
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
            return

    raise PlatformError(
        504,
        "Cloudflare challenge did not complete before timeout. "
        "Use the full vehicle-picker click flow (not js_eval URL jumps), "
        "keep headed_browser open, and increase timeout_ms.",
    )
