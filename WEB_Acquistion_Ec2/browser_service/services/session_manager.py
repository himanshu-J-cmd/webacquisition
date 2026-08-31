import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from browser_service.models.session import SessionInfo
from shared.domain_block import ACQ_SESSION_HEADER
from shared.exceptions import SessionExpiredError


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
        self._proxy_url = proxy_url
        self._browser_args = list(browser_args or ["--no-sandbox", "--disable-dev-shm-usage"])

        self._playwright = None
        self._browser: Browser | None = None
        self._sessions: dict[str, dict] = {}
        self._lock = asyncio.Lock()

    async def start(self):
        self._playwright = await async_playwright().start()
        launch_opts = {
            "args": self._browser_args + ["--disable-blink-features=AutomationControlled"],
            "headless": True,
            "channel": "chrome",
        }
        if self._proxy_url:
            launch_opts["proxy"] = {"server": self._proxy_url}
            launch_opts["args"] = launch_opts["args"] + [
                "--ignore-certificate-errors",
                "--ignore-certificate-errors-spki-list",
            ]
        try:
            self._browser = await self._playwright.chromium.launch(**launch_opts)
        except Exception:
            launch_opts.pop("channel", None)
            self._browser = await self._playwright.chromium.launch(**launch_opts)
        asyncio.create_task(self._reap_loop())

    async def _new_context(
        self,
        *,
        headless: bool | None,
        browser_mode: str,
        enable_stealth: bool,
        session_id: str | None = None,
    ):
        mode = (browser_mode or "default").strip().lower()
        use_stealth = enable_stealth or mode in ("stealth", "undetected")
        context_args: dict = {
            "viewport": {"width": 1920, "height": 1080},
            "user_agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "locale": "en-US",
        }
        if self._proxy_url:
            context_args["ignore_https_errors"] = True
        extra_headers: dict[str, str] = {}
        if use_stealth:
            extra_headers.update({
                "Accept-Language": "en-US,en;q=0.9",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "none",
                "Sec-Fetch-User": "?1",
            })
        # Tag every request from this context — including third-party subresources —
        # so the egress proxy can name the session in a target-block alert. Context
        # headers are per-session here, so attribution is exact. The proxy strips the
        # header before it reaches the target site.
        if session_id:
            extra_headers[ACQ_SESSION_HEADER] = session_id
        if extra_headers:
            context_args["extra_http_headers"] = extra_headers
        return await self._browser.new_context(**context_args)

    async def stop(self):
        for entry in list(self._sessions.values()):
            await entry["context"].close()
        self._sessions.clear()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    async def create_session(
        self,
        *,
        headless: bool | None = None,
        browser_mode: str = "default",
        enable_stealth: bool = False,
        acq_session_id: str | None = None,
    ) -> str:
        async with self._lock:
            await self._evict_expired()
            if len(self._sessions) >= self._max_sessions:
                evictable = [
                    (sid, entry)
                    for sid, entry in self._sessions.items()
                    if int(entry.get("in_use", 0)) == 0
                ]
                if not evictable:
                    raise RuntimeError(
                        f"Browser service session pool full ({self._max_sessions}); "
                        "all sessions are in use"
                    )
                oldest = min(evictable, key=lambda x: x[1]["created_at"])
                await self._close_session(oldest[0])

            session_id = str(uuid.uuid4())
            context = await self._new_context(
                headless=headless,
                browser_mode=browser_mode,
                enable_stealth=enable_stealth,
                # Prefer the caller's acquisition session: an alert should name the
                # scrape that triggered it, not this service's internal session.
                session_id=acq_session_id or session_id,
            )
            page = await context.new_page()
            now = datetime.now(timezone.utc)
            self._sessions[session_id] = {
                "context": context,
                "page": page,
                "created_at": now,
                "last_active": now,
                "in_use": 0,
            }
            return session_id

    @asynccontextmanager
    async def scoped_session(
        self,
        *,
        headless: bool | None = None,
        browser_mode: str = "default",
        enable_stealth: bool = False,
        acq_session_id: str | None = None,
    ):
        session_id = await self.create_session(
            headless=headless,
            browser_mode=browser_mode,
            enable_stealth=enable_stealth,
            acq_session_id=acq_session_id,
        )
        try:
            yield session_id
        finally:
            await self.close_session(session_id)

    @asynccontextmanager
    async def use_page(self, session_id: str):
        async with self._lock:
            self._check_alive(session_id)
            entry = self._sessions[session_id]
            entry["in_use"] = int(entry.get("in_use", 0)) + 1
            entry["last_active"] = datetime.now(timezone.utc)
            page = entry["page"]
        try:
            yield page
        finally:
            async with self._lock:
                if session_id in self._sessions:
                    entry = self._sessions[session_id]
                    entry["in_use"] = max(0, int(entry.get("in_use", 0)) - 1)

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

    async def _evict_expired(self) -> None:
        now = datetime.now(timezone.utc)
        expired = [
            sid for sid, entry in self._sessions.items()
            if int(entry.get("in_use", 0)) == 0
            and (
                (now - entry["created_at"]).total_seconds() > self._max_duration_s
                or (now - entry["last_active"]).total_seconds() > self._inactivity_s
            )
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
