"""Egress-proxy reachability probes and proxy-connection error detection."""

from __future__ import annotations

import asyncio
from typing import Iterable

import httpx

from shared import logging as slog

logger = slog.get_logger(__name__)

PROXY_ERROR_MARKERS = (
    "ERR_PROXY_CONNECTION_FAILED",
    "ERR_TUNNEL_CONNECTION_FAILED",
    "ERR_PROXY",
    "ERR_TUNNEL",
    "net::ERR_PROXY",
    "proxy connection failed",
    "proxy server",
)


def is_proxy_connection_error(message: str | Exception | None) -> bool:
    text = str(message or "").lower()
    if not text:
        return False
    return any(marker.lower() in text for marker in PROXY_ERROR_MARKERS)


async def probe_egress_proxy(url: str, timeout_seconds: float = 5.0) -> bool:
    """Return True when the proxy accepts HTTP connections."""
    target = (url or "").strip()
    if not target:
        return False
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.get(target)
            # mitmproxy returns 502 for bare GET (no upstream URL); that still means it is listening.
            return resp.status_code < 600
    except (httpx.ConnectError, httpx.TimeoutException):
        return False
    except Exception as exc:
        logger.debug("egress proxy probe failed for %s: %s", target, exc)
        return False


async def first_reachable_proxy(
    urls: Iterable[str],
    timeout_seconds: float = 5.0,
) -> str | None:
    for url in urls:
        candidate = (url or "").strip()
        if candidate and await probe_egress_proxy(candidate, timeout_seconds):
            return candidate
    return None


async def wait_for_any_proxy(
    urls: Iterable[str],
    *,
    max_wait_seconds: float,
    interval_seconds: float,
    timeout_seconds: float = 5.0,
) -> str | None:
    """Poll proxy URLs until one responds or max_wait_seconds elapses."""
    deadline = asyncio.get_running_loop().time() + max(0.0, max_wait_seconds)
    candidates = [(u or "").strip() for u in urls if (u or "").strip()]
    if not candidates:
        return None

    while True:
        reachable = await first_reachable_proxy(candidates, timeout_seconds)
        if reachable:
            return reachable
        if asyncio.get_running_loop().time() >= deadline:
            return None
        await asyncio.sleep(max(0.1, interval_seconds))
