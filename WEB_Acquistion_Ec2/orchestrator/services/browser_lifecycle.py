"""Detect Playwright / Chromium session death vs target-site blocking."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.async_api import Page

_BROWSER_CLOSED_PHRASES = (
    "browser has been closed",
    "target page, context or browser has been closed",
    "target closed",
    "target crashed",
    "page crashed",
    "renderer process crashed",
    "context has been closed",
    "connection closed",
    "browser context has been closed",
    "page has been closed",
)

_PAGE_NAVIGATING_PHRASES = (
    "unable to retrieve content because the page is navigating",
    "page is navigating and changing the content",
)


def _error_blob(exc: BaseException) -> str:
    parts: list[str] = [str(exc).lower()]
    resp = getattr(exc, "response", None)
    if resp is not None:
        try:
            parts.append(str(getattr(resp, "text", "") or "").lower())
        except Exception:
            pass
    return " ".join(parts)


def is_browser_closed_error(exc: BaseException) -> bool:
    """True when the failure is a dead browser tab/process, not target blocking."""
    blob = _error_blob(exc)
    return any(phrase in blob for phrase in _BROWSER_CLOSED_PHRASES)


def is_page_navigating_error(exc: BaseException) -> bool:
    """True when page.content() raced an in-flight navigation (transient, retryable)."""
    blob = _error_blob(exc)
    return any(phrase in blob for phrase in _PAGE_NAVIGATING_PHRASES)


async def safe_page_content(page: Page, *, retries: int = 6, delay_s: float = 0.5) -> str:
    """
    Read page HTML with short retries when Playwright reports an active navigation.

    Avoids misclassifying transient timing races as target-site blocking (HTTP 531).
    """
    last_exc: BaseException | None = None
    for attempt in range(max(1, retries)):
        try:
            return await page.content()
        except Exception as exc:
            if not is_page_navigating_error(exc):
                raise
            last_exc = exc
            if attempt >= retries - 1:
                break
            await asyncio.sleep(delay_s)
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=int(delay_s * 4000))
            except Exception:
                pass
    assert last_exc is not None
    raise last_exc