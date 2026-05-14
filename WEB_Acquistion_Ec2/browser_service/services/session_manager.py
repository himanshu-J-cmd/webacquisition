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
import uuid
from datetime import datetime, timezone
from typing import Any

from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from playwright_stealth import Stealth

from browser_service.models.session import SessionInfo
from shared.exceptions import SessionExpiredError


_STEALTH_CONTEXT_OPTIONS: dict[str, Any] = {
    "viewport": {"width": 733, "height": 631},
    "locale": "en-US",
    "timezone_id": "America/New_York",
    "user_agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "extra_http_headers": {
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "sec-ch-ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    },
}

_STEALTH_BROWSER_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-infobars",
    "--disable-extensions",
]

_STEALTH = Stealth()


class SessionManager:
    def __init__(
        self,
        max_sessions: int,
        max_duration_s: int,
        inactivity_timeout_s: int,
        proxy_url: str | None = None,
        browser_args: list[str] | None = None,
    ):
        self._max_sessions = max_sessions
        self._max_duration_s = max_duration_s
        self._inactivity_s = inactivity_timeout_s
        self._proxy_url = (
            proxy_url
            if proxy_url and proxy_url.strip().lower() not in {"none", "null", "false", "0"}
            else None
        )
        self._browser_args = browser_args or ["--no-sandbox"]

        self._playwright = None
        self._browser: Browser | None = None
        self._sessions: dict[str, dict] = {}
        self._lock = asyncio.Lock()

    async def start(self):
        self._playwright = await async_playwright().start()
        launch_opts = {"args": self._browser_args, "headless": True}
        if self._proxy_url:
            launch_opts["proxy"] = {"server": self._proxy_url}
        self._browser = await self._playwright.chromium.launch(**launch_opts)
        asyncio.create_task(self._reap_loop())

    async def stop(self):
        for entry in list(self._sessions.values()):
            await entry["context"].close()
        self._sessions.clear()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    async def create_session(self, headed_browser: bool = False, stealth: bool = False) -> str:
        use_stealth = stealth or headed_browser
        async with self._lock:
            await self._evict_expired()
            if len(self._sessions) >= self._max_sessions:
                oldest = min(self._sessions.items(), key=lambda x: x[1]["created_at"])
                await self._close_session(oldest[0])

            session_id = str(uuid.uuid4())
            browser = self._browser
            owned_browser: Browser | None = None
            if headed_browser or use_stealth:
                browser_args = list(
                    dict.fromkeys(self._browser_args + (_STEALTH_BROWSER_ARGS if use_stealth else []))
                )
                launch_opts = {"args": browser_args, "headless": not headed_browser}
                if self._proxy_url:
                    launch_opts["proxy"] = {"server": self._proxy_url}
                owned_browser = await self._playwright.chromium.launch(**launch_opts)
                browser = owned_browser

            context_options: dict[str, Any] = {"ignore_https_errors": True}
            if use_stealth:
                context_options.update(_STEALTH_CONTEXT_OPTIONS)
            context = await browser.new_context(**context_options)
            if use_stealth:
                await self._apply_stealth(context)
            page = await context.new_page()
            now = datetime.now(timezone.utc)
            self._sessions[session_id] = {
                "context": context,
                "page": page,
                "browser": owned_browser,
                "created_at": now,
                "last_active": now,
                "stealth": use_stealth,
            }
            return session_id

    async def get_page(self, session_id: str) -> Page:
        self._check_alive(session_id)
        entry = self._sessions[session_id]
        entry["last_active"] = datetime.now(timezone.utc)
        return entry["page"]

    async def close_session(self, session_id: str) -> None:
        if session_id in self._sessions:
            await self._close_session(session_id)

    def _check_alive(self, session_id: str) -> None:
        if session_id not in self._sessions:
            raise SessionExpiredError(session_id)
        entry = self._sessions[session_id]
        now = datetime.now(timezone.utc)
        age = (now - entry["created_at"]).total_seconds()
        idle = (now - entry["last_active"]).total_seconds()
        if age > self._max_duration_s or idle > self._inactivity_s:
            raise SessionExpiredError(session_id)

    async def _close_session(self, session_id: str) -> None:
        entry = self._sessions.pop(session_id, None)
        if entry:
            await entry["context"].close()
            if entry.get("browser"):
                await entry["browser"].close()

    async def _apply_stealth(self, page_or_context: Page | BrowserContext) -> None:
        await _STEALTH.apply_stealth_async(page_or_context)

    async def _evict_expired(self) -> None:
        now = datetime.now(timezone.utc)
        expired = [
            sid for sid, entry in self._sessions.items()
            if (now - entry["created_at"]).total_seconds() > self._max_duration_s
            or (now - entry["last_active"]).total_seconds() > self._inactivity_s
        ]
        for sid in expired:
            await self._close_session(sid)

    async def _reap_loop(self) -> None:
        while True:
            await asyncio.sleep(60)
            async with self._lock:
                await self._evict_expired()

    def list_sessions(self) -> list[SessionInfo]:
        return [
            SessionInfo(
                session_id=sid,
                created_at=entry["created_at"],
                last_active=entry["last_active"],
            )
            for sid, entry in self._sessions.items()
        ]
