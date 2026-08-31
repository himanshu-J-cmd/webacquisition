#
# ─────────────────────────────────────────────────────────────────────────────
# Crawl4AI Client — Apache-2.0 Containment Module
#
# This is the ONLY module that imports Crawl4AI SDK types, constructs Crawl4AI
# URLs, or references Crawl4AI response shapes. All callers pass and receive
# platform-native types (ScrapeRequest, ExtractedDocument).
# ─────────────────────────────────────────────────────────────────────────────

import asyncio
import json
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Optional
from urllib.parse import urlparse
from crawl4ai import AsyncWebCrawler, CrawlResult, BrowserConfig
from crawl4ai.async_logger import AsyncLoggerBase
from pydantic import ValidationError

from shared.types import CacheMode, ScrapeRequest, ExtractedDocument
from shared.exceptions import (
    FirecrawlUnavailableError,
    PlatformError,
    EgressProxyUnavailableError,
    BrowserPoolFullError,
    TargetBlockedError,
)
from shared.domain_block import (
    ACQ_PRIMARY_DOMAIN_HEADER,
    ACQ_SESSION_HEADER,
    antibot_from_crawl_stats,
    apex_domains_from_allowlist,
    block_domain,
    cookies_promoted_to_apex,
    detect_antibot,
    is_hard_waf_block_reason,
    mark_alert_sent,
    parse_blocked_reason,
    session_family_domain,
    set_session_primary_domain,
    should_persist_domain_block,
)
from shared.notifications import send_cloudflare_alert
from shared.status_codes import PlatformStatus
from orchestrator.services.browser_lifecycle import (
    is_browser_closed_error,
    is_page_navigating_error,
    safe_page_content,
)
from orchestrator.services.egress_proxy import is_proxy_connection_error
from orchestrator.services.scrape_identity import log_extra
from shared.domain_policy import resolve_action_pacing
from shared import logging as slog

if TYPE_CHECKING:
    from orchestrator.config import OrchestratorSettings
    import redis.asyncio as aioredis

logger = slog.get_logger(__name__)


@dataclass
class _SessionSlot:
    browser_mode: str = "default"
    enable_stealth: bool = False
    headless: bool | None = None


@dataclass
class _SessionBrowserEntry:
    crawler: AsyncWebCrawler
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    mode: str = "default"


def _is_css_extraction_schema(schema: dict) -> bool:
    return "baseSelector" in schema and "fields" in schema


def _is_json_schema_extraction(schema: dict) -> bool:
    return "properties" in schema or schema.get("type") == "object"


def _build_extraction_strategy(
    schema: Optional[dict],
    settings: "Optional[OrchestratorSettings]" = None,
):
    """Map platform schema to Crawl4AI 0.8.x extraction_strategy (not extraction_config)."""
    if not schema:
        return None

    if _is_css_extraction_schema(schema):
        from crawl4ai.extraction_strategy import JsonCssExtractionStrategy

        return JsonCssExtractionStrategy(schema=schema)

    if _is_json_schema_extraction(schema) and settings:
        api_token = settings.openai_api_key or settings.anthropic_api_key
        if api_token:
            from crawl4ai.extraction_strategy import LLMExtractionStrategy
            from crawl4ai import LLMConfig

            provider = (
                "openai/gpt-4o"
                if settings.openai_api_key
                else "anthropic/claude-3-5-sonnet-20241022"
            )
            return LLMExtractionStrategy(
                schema=schema,
                llm_config=LLMConfig(
                    provider=provider,
                    api_token=api_token,
                ),
            )
        logger.info(
            "json_schema_extraction_skipped: no OPENAI_API_KEY or ANTHROPIC_API_KEY; "
            "using markdown/json-ld fallbacks"
        )

    return None


def _crawl4ai_cache_mode(_cache_mode) -> str:
    """Crawl4AI browser cache; platform L1/L2 cache is handled separately."""
    return "bypass"


def _uses_antibot_browser(request: ScrapeRequest) -> bool:
    mode = (request.browser_mode or "default").strip().lower()
    return mode in ("undetected", "stealth") or bool(request.enable_stealth)


def _post_action_wait_for(request: ScrapeRequest) -> str | None:
    """Crawl4AI wait after goto + action hooks. Empty string disables wait."""
    if request.wait_for is not None:
        value = request.wait_for.strip()
        return value or None
    return "css:body"


def _build_run_config(
    request: ScrapeRequest,
    settings: "Optional[OrchestratorSettings]" = None,
    *,
    wait_for: str | None = "css:body",
    delay_before_return_html: float = 0.0,
    **extra,
):
    from crawl4ai import CrawlerRunConfig

    # Crawl4AI "magic" enables simulate_user mouse/scroll hooks that break
    # patchright/undetected navigations (net::ERR_NAME_NOT_RESOLVED). Use explicit
    # BrowserAction sequences for human-like interaction on anti-bot targets.
    use_magic = not _uses_antibot_browser(request)

    config_kwargs: dict = {
        "cache_mode": _crawl4ai_cache_mode(request.cache_mode),
        "page_timeout": request.timeout_ms,
        "delay_before_return_html": delay_before_return_html,
        "magic": use_magic,
        "word_count_threshold": 10,
        "max_retries": 0,
    }
    if _uses_antibot_browser(request):
        config_kwargs["wait_until"] = "load"
    if request.session_id:
        config_kwargs["session_id"] = request.session_id
    if request.skip_navigation:
        config_kwargs["js_only"] = True

    if wait_for:
        config_kwargs["wait_for"] = wait_for
        config_kwargs["wait_for_timeout"] = request.timeout_ms

    if "json" in request.formats and request.schema_:
        strategy = _build_extraction_strategy(request.schema_, settings)
        if strategy is not None:
            config_kwargs["extraction_strategy"] = strategy

    config_kwargs.update(extra)
    try:
        return CrawlerRunConfig(**config_kwargs)
    except (TypeError, ValidationError):
        config_kwargs.pop("max_retries", None)
        config_kwargs.pop("wait_until", None)
        return CrawlerRunConfig(**config_kwargs)


def _document_from_result(
    result: CrawlResult,
    request: ScrapeRequest,
) -> ExtractedDocument:
    json_data = None
    if "json" in request.formats:
        html = result.html or getattr(result, "cleaned_html", None)
        json_data = (
            _parse_json(result.extracted_content)
            or _extract_json_ld(html)
            or _extract_from_markdown(result.markdown)
        )
        if isinstance(json_data, list):
            json_data = {"@graph": json_data} if json_data else None

    return ExtractedDocument(
        markdown=result.markdown if "markdown" in request.formats else None,
        html=result.html if "html" in request.formats else None,
        json_data=json_data,
        source_url=request.url,
        fetched_at=getattr(result, "fetched_at", ""),
        cached=False,
        cache_tier=None,
    )


def _antibot_reason_from_result(result: CrawlResult) -> str | None:
    stats = getattr(result, "crawl_stats", None)
    reason = antibot_from_crawl_stats(stats if isinstance(stats, dict) else None)
    if reason:
        return reason
    status_code = getattr(result, "status_code", None)
    html = result.html or getattr(result, "cleaned_html", None)
    msg = result.error_message or ""
    if status_code == 531:
        parsed = parse_blocked_reason(msg) or parse_blocked_reason(html)
        if parsed:
            return parsed
    reason = detect_antibot(status_code, html)
    if reason:
        return reason
    if not result.success:
        parsed = parse_blocked_reason(msg)
        if parsed:
            return parsed
        lowered = msg.lower()
        if "target-blocked" in lowered or "531" in msg:
            return msg or "Target blocked by egress proxy"
    return None


def _is_interactive_scrape(request: ScrapeRequest | None) -> bool:
    """Defer anti-bot only during OEM login (CAPTCHA/credentials), not post-login navigation."""
    if not request:
        return False
    if request.login_phase:
        return True
    # Action-only probes without a persistent session.
    return bool(request.actions and not request.session_id)


async def _handle_cloudflare_block(
    client,
    redis_client,
    domain: str,
    reason: str,
    request: ScrapeRequest | None,
) -> None:
    """Critical-log, SNS-alert on Cloudflare (once per block), and release the live tab."""
    session_id = getattr(request, "session_id", None)
    logger.critical(
        "Anti-bot hard block domain=%s session_id=%s reason=%s",
        domain, session_id, reason,
    )
    if redis_client is not None:
        should_email = await mark_alert_sent(redis_client, domain)
    else:
        should_email = True
    if should_email:
        await send_cloudflare_alert(
            domain,
            reason,
            status_code=int(PlatformStatus.TARGET_BLOCKED),
            session_id=session_id,
            service="orchestrator",
        )
    # Tear down the live browser tab so the program stops on this session
    # (Redis session record is intentionally retained).
    if client is not None and session_id:
        try:
            await client.release_browser_session(session_id)
        except Exception:
            logger.exception("Failed releasing live tab for session %s", session_id)


async def _raise_if_antibot(
    redis_client,
    result: CrawlResult,
    domain: str,
    request: ScrapeRequest | None = None,
    client=None,
) -> None:
    reason = _antibot_reason_from_result(result)
    if not reason or not domain:
        return
    interactive = _is_interactive_scrape(request)
    if not is_hard_waf_block_reason(reason):
        return
    if should_persist_domain_block(reason, interactive=interactive):
        if redis_client is not None:
            await block_domain(redis_client, domain, reason)
    if interactive:
        return
    await _handle_cloudflare_block(client, redis_client, domain, reason, request)
    raise TargetBlockedError(reason, domain=domain, block_reason=reason)


def _noop(*args, **kwargs):
    """No-op function that accepts any arguments."""
    pass


class SilentLogger(AsyncLoggerBase):
    """No-op logger to suppress Crawl4AI's Rich console output on Windows."""

    async def alog(self, message, level="INFO", **kwargs):
        pass

    def log(self, message, level="INFO", **kwargs):
        pass

    async def adebug(self, message, **kwargs):
        pass

    async def ainfo(self, message, **kwargs):
        pass

    async def awarning(self, message, **kwargs):
        pass

    async def aerror(self, message, **kwargs):
        pass

    def debug(self, message, **kwargs):
        pass

    def info(self, message, **kwargs):
        pass

    def warning(self, message, **kwargs):
        pass

    def error(self, message, **kwargs):
        pass

    @property
    def success(self):
        return _noop

    @property
    def error_status(self):
        return _noop

    @property
    def url_status(self):
        return _noop


class Crawl4AIClient:
    """Thin wrapper around Crawl4AI. Translates platform types to/from Crawl4AI SDK."""

    def __init__(
        self,
        settings: "Optional[OrchestratorSettings]" = None,
        redis_client: "Optional[aioredis.Redis]" = None,
    ):
        self._regular_crawler: Optional[AsyncWebCrawler] = None
        self._stealth_crawler: Optional[AsyncWebCrawler] = None
        self._undetected_crawler: Optional[AsyncWebCrawler] = None
        self._regular_lock = asyncio.Lock()
        self._stealth_lock = asyncio.Lock()
        self._undetected_lock = asyncio.Lock()
        self._regular_sig: tuple | None = None
        self._stealth_sig: tuple | None = None
        self._undetected_sig: tuple | None = None

        # Global defaults from service settings
        self._default_browser_mode: str = "default"
        self._default_headless: bool = True
        self._default_enable_stealth: bool = False
        self._user_data_dir: str | None = None
        self._use_managed_browser: bool | None = None
        self._use_persistent_context: bool | None = None
        self._egress_proxy_url: str | None = None
        self._egress_proxy_fallback_url: str | None = None
        self._proxy_retry_attempts: int = 2
        self._proxy_retry_delay: float = 2.0
        self._proxy_health_timeout: float = 5.0
        self._isolated_sessions_enabled: bool = True
        self._max_browser_sessions: int = 25
        self._scrape_semaphore: asyncio.Semaphore | None = None
        self._session_slots: dict[str, _SessionSlot] = {}
        self._session_entries: dict[str, _SessionBrowserEntry] = {}
        self._session_registry_lock = asyncio.Lock()
        # Last action start (monotonic) keyed by (session_id, family domain).
        self._action_last_start: dict[tuple[str, str], float] = {}
        self._settings = settings
        self._redis = redis_client
        if settings is not None:
            self._default_browser_mode = settings.crawl4ai_browser_mode
            self._default_headless = settings.crawl4ai_headless
            self._default_enable_stealth = settings.crawl4ai_enable_stealth
            self._user_data_dir = settings.crawl4ai_user_data_dir or None
            self._egress_proxy_url = settings.egress_proxy_url or None
            fallback = (settings.egress_proxy_url_fallback or "").strip()
            self._egress_proxy_fallback_url = fallback or None
            self._proxy_retry_attempts = max(0, settings.egress_proxy_retry_attempts)
            self._proxy_retry_delay = settings.egress_proxy_retry_delay_seconds
            self._proxy_health_timeout = settings.egress_proxy_health_timeout_seconds
            self._isolated_sessions_enabled = settings.crawl4ai_isolated_sessions
            self._max_browser_sessions = max(1, settings.crawl4ai_max_browser_sessions)
            max_scrapes = max(1, settings.crawl4ai_max_concurrent_scrapes)
            self._scrape_semaphore = asyncio.Semaphore(max_scrapes)
            # Only enable persistent profile args when a profile dir is set
            if self._user_data_dir:
                self._use_managed_browser = settings.crawl4ai_use_managed_browser
                self._use_persistent_context = settings.crawl4ai_use_persistent_context

    def _browser_config_for_mode(self, mode: str) -> BrowserConfig:
        """Return the appropriate BrowserConfig for the given mode."""
        from orchestrator.browser_config import BrowserConfigBuilder
        if mode == "undetected":
            return BrowserConfigBuilder.undetected(
                headless=self._default_headless,
                user_data_dir=self._user_data_dir,
                use_managed_browser=self._use_managed_browser,
                use_persistent_context=self._use_persistent_context,
                proxy=self._egress_proxy_url,
            )
        if mode == "stealth":
            return BrowserConfigBuilder.stealth(
                headless=self._default_headless,
                user_data_dir=self._user_data_dir,
                use_managed_browser=self._use_managed_browser,
                use_persistent_context=self._use_persistent_context,
                proxy=self._egress_proxy_url,
            )
        if self._default_enable_stealth:
            return BrowserConfigBuilder.stealth(
                headless=self._default_headless,
                user_data_dir=self._user_data_dir,
                use_managed_browser=self._use_managed_browser,
                use_persistent_context=self._use_persistent_context,
                proxy=self._egress_proxy_url,
            )
        try:
            kwargs: dict = {
                "headless": self._default_headless,
                "viewport_width": 1920,
                "viewport_height": 1080,
            }
            if self._user_data_dir:
                kwargs["user_data_dir"] = self._user_data_dir
                kwargs["use_managed_browser"] = self._use_managed_browser
                kwargs["use_persistent_context"] = self._use_persistent_context
            from orchestrator.browser_config import _apply_proxy_settings
            _apply_proxy_settings(kwargs, self._egress_proxy_url)
            return BrowserConfig(**kwargs)
        except TypeError:
            return BrowserConfig(
                headless=self._default_headless,
                viewport_width=1920,
                viewport_height=1080,
            )

    def _proxy_url_candidates(self) -> list[str]:
        urls: list[str] = []
        for candidate in (self._egress_proxy_url, self._egress_proxy_fallback_url):
            value = (candidate or "").strip()
            if value and value not in urls:
                urls.append(value)
        return urls

    def _uses_egress_proxy(self) -> bool:
        return bool(self._proxy_url_candidates())

    def _uses_isolated_session(self, request: ScrapeRequest | None) -> bool:
        """One session_id → dedicated AsyncWebCrawler → separate Chrome process."""
        return bool(
            self._isolated_sessions_enabled
            and request
            and request.session_id
        )

    def _session_profile_dir(self, session_id: str) -> str:
        base = Path(self._user_data_dir or "/tmp/crawl4ai-sessions")
        path = base / "sessions" / session_id
        path.mkdir(parents=True, exist_ok=True)
        return str(path)

    def _apex_domains(self) -> frozenset[str]:
        allowed = getattr(self._settings, "allowed_domains", None) if self._settings else None
        return apex_domains_from_allowlist(allowed or [])

    def _family_domain(self, host: str | None) -> str:
        return session_family_domain(host or "", apex_domains=self._apex_domains())

    def _action_intervals(self, url: str) -> tuple[float, float]:
        policies_json = getattr(self._settings, "domain_policies", "") or ""
        return resolve_action_pacing(
            urlparse(url).netloc,
            policies_json=policies_json,
            default_min=self._settings.min_action_interval_seconds,
            default_max=self._settings.max_action_interval_seconds,
        )

    def _action_pacing_key(self, session_id: str | None, url: str) -> tuple[str, str] | None:
        sid = (session_id or "").strip()
        if not sid:
            return None
        host = urlparse(url).netloc
        family = self._family_domain(host) or host
        if not family:
            return None
        return (sid, family)

    def _take_action_last_start(self, session_id: str | None, url: str) -> float | None:
        key = self._action_pacing_key(session_id, url)
        if key is None:
            return None
        return self._action_last_start.get(key)

    def _store_action_last_start(
        self, session_id: str | None, url: str, last_start: float | None
    ) -> None:
        key = self._action_pacing_key(session_id, url)
        if key is None or last_start is None:
            return
        self._action_last_start[key] = last_start

    def _clear_action_last_start(self, session_id: str) -> None:
        sid = (session_id or "").strip()
        if not sid:
            return
        for key in [k for k in self._action_last_start if k[0] == sid]:
            self._action_last_start.pop(key, None)

    async def _share_subdomain_cookies(self, page, url: str) -> None:
        """Re-add host-only OEM cookies on the family apex so sibling hosts stay authenticated."""
        host = urlparse(url).netloc
        apex = self._family_domain(host)
        if not host or not apex:
            return
        try:
            cookies = await page.context.cookies()
        except Exception as exc:
            logger.debug("cookie read failed host=%s: %s", host, exc)
            return
        promoted = cookies_promoted_to_apex(
            cookies or [], scrape_host=host, apex=apex
        )
        if not promoted:
            return
        try:
            await page.context.add_cookies(promoted)
            logger.info(
                "shared %s host-only cookie(s) onto .%s (from %s)",
                len(promoted),
                apex,
                host,
            )
        except Exception as exc:
            logger.warning("cookie share onto .%s failed: %s", apex, exc)

    async def _share_session_cookies(
        self, crawler: AsyncWebCrawler, session_id: str | None, url: str
    ) -> None:
        if not session_id:
            return
        try:
            bm = crawler.crawler_strategy.browser_manager
            if session_id not in bm.sessions:
                return
            _, page, _ = bm.sessions[session_id]
            if page.is_closed():
                return
            await self._share_subdomain_cookies(page, url)
        except Exception as exc:
            logger.debug("cookie share skipped session=%s: %s", session_id, exc)

    async def _run_with_concurrency_limit(self, operation):
        if self._scrape_semaphore is None:
            return await operation()
        async with self._scrape_semaphore:
            return await operation()

    def _reserve_slot_unlocked(
        self,
        session_id: str,
        *,
        browser_mode: str = "default",
        enable_stealth: bool = False,
        headless: bool | None = None,
    ) -> None:
        """Reserve a pool slot. Caller must already hold ``_session_registry_lock``."""
        if session_id in self._session_slots:
            return
        active = len(self._session_slots)
        if active >= self._max_browser_sessions:
            raise BrowserPoolFullError(self._max_browser_sessions)
        self._session_slots[session_id] = _SessionSlot(
            browser_mode=browser_mode,
            enable_stealth=enable_stealth,
            headless=headless,
        )

    async def reserve_browser_session(
        self,
        session_id: str,
        *,
        browser_mode: str = "default",
        enable_stealth: bool = False,
        headless: bool | None = None,
    ) -> None:
        """Reserve a browser pool slot (one dedicated Chrome per OEM session)."""
        async with self._session_registry_lock:
            self._reserve_slot_unlocked(
                session_id,
                browser_mode=browser_mode,
                enable_stealth=enable_stealth,
                headless=headless,
            )

    async def spawn_isolated_browser(
        self,
        session_id: str,
        *,
        browser_mode: str = "default",
        enable_stealth: bool = False,
        headless: bool | None = None,
    ) -> None:
        """Create the dedicated Chrome process when the session is allocated."""
        if not self._isolated_sessions_enabled:
            return
        request = ScrapeRequest(
            url="about:blank",
            formats=["html"],
            session_id=session_id,
            browser_mode=browser_mode,
            enable_stealth=enable_stealth,
            headless=headless,
            cache_mode=CacheMode.skip_all,
        )
        if not self._uses_isolated_session(request):
            return
        await self._ensure_session_crawler(session_id, request)

    async def release_browser_session(self, session_id: str) -> None:
        await self._close_session_crawler(session_id)
        async with self._session_registry_lock:
            self._session_slots.pop(session_id, None)

    def browser_pool_status(self) -> dict:
        """In-memory OEM browser pool snapshot (this orchestrator instance)."""
        return {
            "active": len(self._session_slots),
            "capacity": self._max_browser_sessions,
            "session_ids": sorted(self._session_slots.keys()),
            "live_entries": sorted(self._session_entries.keys()),
        }

    async def purge_browser_sessions(self) -> list[str]:
        """Release every reserved browser session slot on this instance."""
        async with self._session_registry_lock:
            session_ids = list(self._session_slots.keys())
        released: list[str] = []
        for session_id in session_ids:
            await self.release_browser_session(session_id)
            released.append(session_id)
        return released

    async def session_has_live_tab(
        self,
        session_id: str,
        browser_mode: str = "default",
    ) -> bool:
        entry = self._session_entries.get(session_id)
        if entry is None:
            return False
        try:
            bm = entry.crawler.crawler_strategy.browser_manager
            if session_id not in bm.sessions:
                return False
            _, page, _ = bm.sessions[session_id]
            if page.is_closed():
                return False
            return True
        except Exception:
            return False

    def _browser_config_for_isolated_session(
        self,
        session_id: str,
        request: ScrapeRequest,
    ) -> BrowserConfig:
        from orchestrator.browser_config import BrowserConfigBuilder

        mode = (request.browser_mode or self._default_browser_mode).strip().lower()
        headless = request.headless if request.headless is not None else None
        enable_stealth = request.enable_stealth or self._default_enable_stealth
        config = BrowserConfigBuilder.for_scrape_request(
            mode,
            headless=headless,
            enable_stealth=enable_stealth,
            user_data_dir=self._session_profile_dir(session_id),
            use_managed_browser=False,
            use_persistent_context=True,
            proxy=self._egress_proxy_url,
        )
        # Offset headed windows so concurrent OEM sessions are visually distinct.
        extra = list(getattr(config, "extra_args", None) or [])
        offset = zlib.crc32(session_id.encode()) % 240
        pos_flag = f"--window-position={offset},{offset}"
        if pos_flag not in extra:
            extra.append(pos_flag)
        # Tag outbound traffic with session + OEM family apex so egress can lock the
        # acquisition domain when a third-party CDN returns anti-bot signals. Use the
        # family (mazdaserviceinfo.com), not the create-time host (www vs am).
        headers = dict(getattr(config, "extra_http_headers", None) or {})
        headers[ACQ_SESSION_HEADER] = session_id
        primary_domain = self._family_domain(urlparse(request.url).netloc)
        if primary_domain:
            headers[ACQ_PRIMARY_DOMAIN_HEADER] = primary_domain
        update = {"extra_args": extra, "extra_http_headers": headers}
        try:
            return config.model_copy(update=update)
        except AttributeError:
            config.extra_args = extra
            config.extra_http_headers = headers
            return config

    async def assert_skip_navigation_ready(
        self,
        session_id: str,
        browser_mode: str = "default",
    ) -> None:
        """Raise when an established isolated session lost its live browser tab."""
        if session_id not in self._session_entries:
            return
        if not await self.session_has_live_tab(session_id, browser_mode):
            raise FirecrawlUnavailableError(
                f"Browser session '{session_id}' tab is closed.",
                session_lost=True,
            )

    async def _create_isolated_crawler(
        self,
        session_id: str,
        request: ScrapeRequest,
        mode: str,
    ) -> AsyncWebCrawler:
        from orchestrator.browser_config import build_crawler_strategy

        config = self._browser_config_for_isolated_session(session_id, request)
        try:
            if mode == "undetected":
                strategy = build_crawler_strategy(config, "undetected")
                if strategy is not None:
                    try:
                        return AsyncWebCrawler(
                            crawler_strategy=strategy,
                            config=config,
                            logger=SilentLogger(),
                        )
                    except TypeError:
                        pass
            return AsyncWebCrawler(config=config, logger=SilentLogger())
        except Exception as exc:
            logger.error(
                "isolated crawler init failed session=%s: %s", session_id, exc
            )
            raise FirecrawlUnavailableError(
                f"Failed to initialize isolated browser for session {session_id!r}: {exc}"
            ) from exc

    async def _ensure_session_crawler(
        self,
        session_id: str,
        request: ScrapeRequest,
    ) -> _SessionBrowserEntry:
        existing = self._session_entries.get(session_id)
        if existing is not None:
            return existing

        mode = (request.browser_mode or self._default_browser_mode).strip().lower()
        async with self._session_registry_lock:
            existing = self._session_entries.get(session_id)
            if existing is not None:
                return existing
            if session_id not in self._session_slots:
                self._reserve_slot_unlocked(
                    session_id,
                    browser_mode=request.browser_mode or self._default_browser_mode,
                    enable_stealth=request.enable_stealth,
                    headless=request.headless,
                )

        # Do not hold the registry lock during Chrome startup — it blocks
        # POST /scrape/sessions for every other OEM pipeline.
        crawler = await self._create_isolated_crawler(session_id, request, mode)
        entry = _SessionBrowserEntry(crawler=crawler, mode=mode)

        async with self._session_registry_lock:
            existing = self._session_entries.get(session_id)
            if existing is not None:
                try:
                    await crawler.close()
                except Exception as exc:
                    logger.warning(
                        "close duplicate isolated crawler session=%r: %s",
                        session_id,
                        exc,
                    )
                return existing
            self._session_entries[session_id] = entry
            logger.info(
                "isolated_browser session=%s mode=%s profile=%s",
                session_id,
                mode,
                self._session_profile_dir(session_id),
            )
            return entry

    async def _close_session_crawler(self, session_id: str) -> None:
        self._clear_action_last_start(session_id)
        entry = self._session_entries.pop(session_id, None)
        if entry is None:
            return
        try:
            await entry.crawler.crawler_strategy.kill_session(session_id)
        except Exception as exc:
            logger.warning("kill_session(%r) in isolated crawler: %s", session_id, exc)
        try:
            await entry.crawler.close()
        except Exception as exc:
            logger.warning("close isolated crawler session=%r: %s", session_id, exc)

    async def _resolve_crawler(
        self,
        mode: str,
        request: ScrapeRequest | None,
    ) -> AsyncWebCrawler:
        if request and self._uses_isolated_session(request):
            entry = await self._ensure_session_crawler(request.session_id, request)
            return entry.crawler
        return await self._ensure_crawler(mode, request)

    async def _reset_browser_after_proxy_failure(
        self,
        mode: str,
        request: ScrapeRequest | None,
    ) -> None:
        if request and request.session_id and self._uses_isolated_session(request):
            await self._close_session_crawler(request.session_id)
            async with self._session_registry_lock:
                self._session_slots.pop(request.session_id, None)
            return
        if request and request.session_id:
            await self.kill_session(request.session_id, mode)
        await self._close_crawler(mode)

    async def _select_reachable_proxy(self) -> str | None:
        from orchestrator.services.egress_proxy import first_reachable_proxy

        return await first_reachable_proxy(
            self._proxy_url_candidates(),
            self._proxy_health_timeout,
        )

    async def _run_with_proxy_recovery(
        self,
        mode: str,
        request: ScrapeRequest | None,
        operation,
        *,
        session_lost_on_failure: bool = False,
    ):
        max_attempts = max(1, self._proxy_retry_attempts + 1)
        last_exc: FirecrawlUnavailableError | None = None

        for attempt in range(max_attempts):
            try:
                return await operation()
            except FirecrawlUnavailableError as exc:
                detail = exc.upstream_detail or str(exc)
                if not is_proxy_connection_error(detail):
                    raise
                last_exc = exc
                logger.warning(
                    "Egress proxy connection error (attempt %s/%s): %s",
                    attempt + 1,
                    max_attempts,
                    detail[:240],
                )
                if attempt >= max_attempts - 1:
                    break

                await self._reset_browser_after_proxy_failure(mode, request)
                await asyncio.sleep(self._proxy_retry_delay * (attempt + 1))

                reachable = await self._select_reachable_proxy()
                if reachable:
                    self._egress_proxy_url = reachable
                    continue

                from orchestrator.services.egress_proxy import wait_for_any_proxy

                recovered = await wait_for_any_proxy(
                    self._proxy_url_candidates(),
                    max_wait_seconds=self._proxy_retry_delay * 3,
                    interval_seconds=self._proxy_retry_delay,
                    timeout_seconds=self._proxy_health_timeout,
                )
                if recovered:
                    self._egress_proxy_url = recovered
                    continue
                break

        raise EgressProxyUnavailableError(
            upstream_detail=(last_exc.upstream_detail if last_exc else "Egress proxy unreachable"),
            proxy_url=self._egress_proxy_url or "",
            session_lost=session_lost_on_failure or bool(request and request.session_id),
        )

    def _browser_config_for_request(self, request: ScrapeRequest) -> BrowserConfig:
        from orchestrator.browser_config import BrowserConfigBuilder
        mode = request.browser_mode or self._default_browser_mode
        headless = request.headless if request.headless is not None else None
        enable_stealth = request.enable_stealth or self._default_enable_stealth
        return BrowserConfigBuilder.for_scrape_request(
            mode,
            headless=headless,
            enable_stealth=enable_stealth,
            user_data_dir=self._user_data_dir,
            use_managed_browser=self._use_managed_browser,
            use_persistent_context=self._use_persistent_context,
            proxy=self._egress_proxy_url,
        )

    def _browser_signature(
        self, request: ScrapeRequest | None, mode: str
    ) -> tuple:
        if request is None:
            return (mode, self._default_headless, self._default_enable_stealth)
        cfg = self._browser_config_for_request(request)
        return (mode, cfg.headless, bool(request.enable_stealth))

    async def _close_crawler(self, mode: str) -> None:
        normalized = (mode or "default").strip().lower()
        attr = {
            "undetected": "_undetected_crawler",
            "stealth": "_stealth_crawler",
            "default": "_regular_crawler",
        }.get(normalized, "_regular_crawler")
        lock_attr = {
            "undetected": "_undetected_lock",
            "stealth": "_stealth_lock",
            "default": "_regular_lock",
        }.get(normalized, "_regular_lock")
        async with getattr(self, lock_attr):
            crawler = getattr(self, attr)
            if crawler is not None:
                try:
                    await crawler.close()
                except Exception as exc:
                    logger.warning(f"close_crawler_{normalized}: {exc}")
                setattr(self, attr, None)

    async def _sync_crawler_for_request(
        self, mode: str, request: ScrapeRequest | None
    ) -> None:
        """Recycle cached crawler when headless/stealth settings change (headed needs fresh browser)."""
        normalized = (mode or "default").strip().lower()
        sig = self._browser_signature(request, normalized)
        sig_attr = {
            "undetected": "_undetected_sig",
            "stealth": "_stealth_sig",
            "default": "_regular_sig",
        }.get(normalized, "_regular_sig")
        if getattr(self, sig_attr) != sig:
            await self._close_crawler(normalized)
            setattr(self, sig_attr, sig)

    async def _ensure_crawler(
        self,
        mode: str = "default",
        request: Optional[ScrapeRequest] = None,
    ) -> AsyncWebCrawler:
        """Dispatch to the correct lazy-initialised crawler by mode."""
        normalized = (mode or self._default_browser_mode).strip().lower()
        if normalized == "undetected":
            return await self._ensure_undetected_crawler(request)
        if normalized == "stealth":
            return await self._ensure_stealth_crawler(request)
        return await self._ensure_regular_crawler(request)

    async def _ensure_regular_crawler(
        self, request: Optional[ScrapeRequest] = None
    ) -> AsyncWebCrawler:
        await self._sync_crawler_for_request("default", request)
        if self._regular_crawler is not None:
            return self._regular_crawler
        async with self._regular_lock:
            if self._regular_crawler is not None:
                return self._regular_crawler
            try:
                config = (
                    self._browser_config_for_request(request)
                    if request
                    else self._browser_config_for_mode("default")
                )
                self._regular_crawler = AsyncWebCrawler(config=config, logger=SilentLogger())
                return self._regular_crawler
            except Exception as e:
                logger.error(f"Crawl4AI regular crawler init failed: {e}")
                raise FirecrawlUnavailableError(f"Failed to initialize Crawl4AI: {e}") from e

    async def _ensure_stealth_crawler(
        self, request: Optional[ScrapeRequest] = None
    ) -> AsyncWebCrawler:
        await self._sync_crawler_for_request("stealth", request)
        if self._stealth_crawler is not None:
            return self._stealth_crawler
        async with self._stealth_lock:
            if self._stealth_crawler is not None:
                return self._stealth_crawler
            try:
                config = (
                    self._browser_config_for_request(request)
                    if request
                    else self._browser_config_for_mode("stealth")
                )
                self._stealth_crawler = AsyncWebCrawler(config=config, logger=SilentLogger())
                return self._stealth_crawler
            except Exception as e:
                logger.error(f"Crawl4AI stealth crawler init failed: {e}")
                raise FirecrawlUnavailableError(f"Failed to initialize stealth Crawl4AI: {e}") from e

    async def _ensure_undetected_crawler(
        self, request: Optional[ScrapeRequest] = None
    ) -> AsyncWebCrawler:
        await self._sync_crawler_for_request("undetected", request)
        if self._undetected_crawler is not None:
            return self._undetected_crawler
        async with self._undetected_lock:
            if self._undetected_crawler is not None:
                return self._undetected_crawler
            try:
                from orchestrator.browser_config import build_crawler_strategy
                config = (
                    self._browser_config_for_request(request)
                    if request
                    else self._browser_config_for_mode("undetected")
                )
                strategy = build_crawler_strategy(config, "undetected")
                if strategy is not None:
                    try:
                        self._undetected_crawler = AsyncWebCrawler(
                            crawler_strategy=strategy,
                            config=config,
                            logger=SilentLogger(),
                        )
                    except TypeError:
                        # crawler_strategy kwarg not supported in this crawl4ai version
                        self._undetected_crawler = AsyncWebCrawler(config=config, logger=SilentLogger())
                else:
                    self._undetected_crawler = AsyncWebCrawler(config=config, logger=SilentLogger())
                return self._undetected_crawler
            except Exception as e:
                logger.error(f"Crawl4AI undetected crawler init failed: {e}")
                raise FirecrawlUnavailableError(
                    f"Failed to initialize undetected Crawl4AI crawler: {e}"
                ) from e

    async def scrape(self, request: ScrapeRequest, **kwargs) -> ExtractedDocument:
        """
        Scrape a single URL and extract content in the requested formats.

        Args:
            request: ScrapeRequest with url, formats (markdown/html/json), optional schema,
                     and optional browser_mode ("default" | "stealth" | "undetected")

        Returns:
            ExtractedDocument with extracted content in requested formats

        Raises:
            FirecrawlUnavailableError if Crawl4AI fails
        """
        mode = request.browser_mode or self._default_browser_mode

        async def _do_scrape() -> ExtractedDocument:
            crawler = await self._resolve_crawler(mode, request)

            delay_before_return = 2.0 if mode in ("undetected", "stealth") else 0.0
            run_config = _build_run_config(
                request,
                self._settings,
                wait_for=kwargs.get("wait_for", _post_action_wait_for(request)),
                delay_before_return_html=delay_before_return,
            )
            if kwargs.get("js_code"):
                run_config.js_code = kwargs["js_code"]
            if kwargs.get("page_timeout"):
                run_config.page_timeout = kwargs["page_timeout"]

            result = await crawler.arun(url=request.url, config=run_config)
            await self._share_session_cookies(crawler, request.session_id, request.url)

            domain = urlparse(request.url).netloc
            await _raise_if_antibot(self._redis, result, domain, request, client=self)

            if not result.success:
                logger.warning(f"Crawl4AI scrape failed for {request.url}: {result.error_message}")
                raise FirecrawlUnavailableError(
                    "Crawl4AI extraction failed: " + (result.error_message or "unknown error")
                )

            return _document_from_result(result, request)

        async def _guarded_scrape() -> ExtractedDocument:
            return await self._run_with_concurrency_limit(_do_scrape)

        try:
            if self._uses_egress_proxy():
                return await self._run_with_proxy_recovery(mode, request, _guarded_scrape)
            return await _guarded_scrape()
        except PlatformError:
            raise
        except ValidationError as exc:
            logger.error(f"Response schema error for {request.url}: {str(exc)}")
            raise FirecrawlUnavailableError(f"Response schema validation failed: {exc}") from exc
        except Exception as exc:
            logger.error(f"Crawl4AI error for {request.url}: {str(exc)}")
            if is_browser_closed_error(exc):
                raise FirecrawlUnavailableError(str(exc), session_lost=True) from exc
            raise FirecrawlUnavailableError(f"Crawl4AI error: {exc}") from exc

    async def scrape_with_actions(self, request: ScrapeRequest) -> ExtractedDocument:
        """
        Scrape with a BrowserAction sequence using Crawl4AI (undetected/stealth).

        Used when actions are combined with anti-bot browser settings. The legacy
        browser-service path uses plain headless Playwright and is blocked by Cloudflare.

        When skip_navigation=True, reuses the live tab for session_id and runs actions
        without page.goto() so CAPTCHA/login state is preserved between API calls.
        """
        from orchestrator.browser_actions import (
            attach_action_hooks,
            clear_action_hooks,
        )
        from shared.action_runner import execute_sequence

        mode = (request.browser_mode or self._default_browser_mode).strip().lower()
        browser_cfg = self._browser_config_for_request(request)
        scrape_domain = urlparse(request.url).netloc
        family_domain = self._family_domain(scrape_domain) or scrape_domain
        if self._redis and request.session_id and family_domain:
            await set_session_primary_domain(self._redis, request.session_id, family_domain)
        logger.info(
            "scrape_with_actions mode=%s headless=%s skip_navigation=%s session_id=%s "
            "wait_for=%r requested_headless=%s url=%s",
            mode,
            browser_cfg.headless,
            request.skip_navigation,
            request.session_id,
            _post_action_wait_for(request),
            request.headless,
            request.url,
            extra=log_extra(
                family_domain,
                request.username,
                session_id=request.session_id,
            ),
        )

        if request.skip_navigation:
            return await self._scrape_with_actions_skip_navigation(request, mode, execute_sequence)

        async def _do_scrape_with_actions() -> ExtractedDocument:
            crawler = await self._resolve_crawler(mode, request)
            delay_before_return = (
                5.0 if mode in ("undetected", "stealth") or request.enable_stealth else 2.0
            )
            run_config = _build_run_config(
                request,
                self._settings,
                wait_for=_post_action_wait_for(request),
                delay_before_return_html=delay_before_return,
            )
            last_start_out: list[float | None] = [
                self._take_action_last_start(request.session_id, request.url)
            ]
            captured_errors = attach_action_hooks(
                crawler,
                request.actions,
                request.timeout_ms,
                *self._action_intervals(request.url),
                last_start=last_start_out[0],
                last_start_out=last_start_out,
            )
            try:
                result = await crawler.arun(url=request.url, config=run_config)
                await self._share_session_cookies(crawler, request.session_id, request.url)
                self._store_action_last_start(
                    request.session_id, request.url, last_start_out[0]
                )
            finally:
                clear_action_hooks(crawler)

            if captured_errors:
                raise captured_errors[0]

            domain = urlparse(request.url).netloc
            await _raise_if_antibot(self._redis, result, domain, request, client=self)

            if not result.success:
                logger.warning(
                    f"Crawl4AI scrape_with_actions failed for {request.url}: {result.error_message}"
                )
                raise FirecrawlUnavailableError(
                    "Crawl4AI extraction failed: " + (result.error_message or "unknown error")
                )

            return _document_from_result(result, request)

        async def _guarded_actions() -> ExtractedDocument:
            return await self._run_with_concurrency_limit(_do_scrape_with_actions)

        if self._uses_egress_proxy():
            return await self._run_with_proxy_recovery(mode, request, _guarded_actions)
        return await _guarded_actions()

    async def _scrape_with_actions_skip_navigation(
        self,
        request: ScrapeRequest,
        mode: str,
        execute_sequence,
    ) -> ExtractedDocument:
        if not request.session_id:
            raise PlatformError(400, "skip_navigation requires session_id")

        entry = await self._ensure_session_crawler(request.session_id, request)
        crawler = entry.crawler

        async def _run_on_live_tab() -> ExtractedDocument:
            bm = crawler.crawler_strategy.browser_manager
            if request.session_id not in bm.sessions:
                raise FirecrawlUnavailableError(
                    f"Session {request.session_id!r} not found. "
                    "Run an initial /scrape with the same session_id first.",
                    session_lost=True,
                )
            _, page, _ = bm.sessions[request.session_id]
            if page.is_closed():
                raise FirecrawlUnavailableError(
                    f"Session {request.session_id!r} browser tab is closed.",
                    session_lost=True,
                )
            try:
                min_interval, max_interval = self._action_intervals(request.url)
                action_results, last_start = await execute_sequence(
                    page,
                    request.actions,
                    min_interval_seconds=min_interval,
                    max_interval_seconds=max_interval,
                    last_start=self._take_action_last_start(
                        request.session_id, request.url
                    ),
                    pace_first=True,
                )
                self._store_action_last_start(
                    request.session_id, request.url, last_start
                )
                await self._share_subdomain_cookies(page, request.url or page.url)
                session_cookies = None
                cookie_header = None
                if request.export_cookies:
                    session_cookies = await page.context.cookies()
                    cookie_header = "; ".join(
                        f"{c['name']}={c['value']}" for c in session_cookies
                    )
                html = await safe_page_content(page)
                source_url = page.url
                domain = urlparse(request.url).netloc
                reason = detect_antibot(None, html)
                if (
                    reason
                    and is_hard_waf_block_reason(reason)
                    and not _is_interactive_scrape(request)
                ):
                    if self._redis is not None:
                        await block_domain(self._redis, domain, reason)
                    await _handle_cloudflare_block(self, self._redis, domain, reason, request)
                    raise TargetBlockedError(reason, domain=domain, block_reason=reason)
            except FirecrawlUnavailableError as exc:
                if is_proxy_connection_error(exc.upstream_detail or str(exc)):
                    raise EgressProxyUnavailableError(
                        upstream_detail=exc.upstream_detail or str(exc),
                        proxy_url=self._egress_proxy_url or "",
                        session_lost=True,
                    ) from exc
                raise
            except Exception as exc:
                if is_proxy_connection_error(exc):
                    raise EgressProxyUnavailableError(
                        upstream_detail=str(exc),
                        proxy_url=self._egress_proxy_url or "",
                        session_lost=True,
                    ) from exc
                if is_browser_closed_error(exc):
                    raise FirecrawlUnavailableError(str(exc), session_lost=True) from exc
                if is_page_navigating_error(exc):
                    raise FirecrawlUnavailableError(
                        f"Page still navigating after actions; retry the scrape: {exc}"
                    ) from exc
                raise

            return ExtractedDocument(
                markdown=None,
                html=html if "html" in request.formats else None,
                json_data=None,
                source_url=source_url,
                fetched_at="",
                cached=False,
                cache_tier=None,
                action_results=action_results,
                session_cookies=session_cookies,
                cookie_header=cookie_header,
            )

        async def _guarded_skip_nav() -> ExtractedDocument:
            async with entry.lock:
                return await self._run_with_concurrency_limit(_run_on_live_tab)

        if self._uses_egress_proxy():
            return await self._run_with_proxy_recovery(
                mode, request, _guarded_skip_nav, session_lost_on_failure=True
            )
        return await _guarded_skip_nav()

    async def kill_session(self, session_id: str, browser_mode: str = "default") -> None:
        """Release a browser session — closes isolated Chrome or tab on shared crawler."""
        self._clear_action_last_start(session_id)
        if session_id in self._session_entries or session_id in self._session_slots:
            await self.release_browser_session(session_id)
            return
        mode = (browser_mode or self._default_browser_mode).strip().lower()
        try:
            crawler = await self._ensure_crawler(mode)
            await crawler.crawler_strategy.kill_session(session_id)
        except Exception as exc:
            logger.warning(f"kill_session({session_id!r}): {exc}")

    async def extract_html(
        self, html: str, formats: list[str], schema: Optional[dict] = None
    ) -> dict:
        """
        Extract content from pre-rendered HTML (used in Flow B with Browser Service).
        Always uses the regular crawler — session_html does not need undetected navigation.

        Args:
            html: Raw HTML string
            formats: List of requested output formats
            schema: Optional JSON schema for structured extraction

        Returns:
            Dictionary with keys 'markdown', 'html', 'json_data' populated per formats

        Raises:
            FirecrawlUnavailableError if extraction fails
        """
        try:
            from urllib.parse import quote

            crawler = await self._ensure_regular_crawler()

            pseudo_request = ScrapeRequest(
                url="about:blank",
                formats=formats,
                schema=schema,
                timeout_ms=30000,
            )
            run_config = _build_run_config(
                pseudo_request,
                self._settings,
                wait_for=None,
                delay_before_return_html=0.0,
            )

            # Crawl4AI 0.8.x has no session_html; load pre-rendered HTML via data URL.
            data_url = "data:text/html;charset=utf-8," + quote(html[:500_000])
            result = await crawler.arun(url=data_url, config=run_config)

            if not result.success:
                logger.warning(f"Crawl4AI HTML extraction failed: {result.error_message}")
                raise FirecrawlUnavailableError("HTML extraction failed")

            doc = _document_from_result(result, pseudo_request)
            return {
                "markdown": doc.markdown,
                "html": doc.html if "html" in formats else html,
                "json_data": doc.json_data,
            }

        except ValidationError as exc:
            logger.error(f"HTML extraction schema error: {str(exc)}")
            raise FirecrawlUnavailableError(f"Response schema validation failed: {exc}") from exc
        except Exception as exc:
            logger.error(f"Crawl4AI HTML extraction error: {str(exc)}")
            raise FirecrawlUnavailableError(f"Crawl4AI extraction error: {exc}") from exc

    async def discover_links(self, html: str, url: str) -> list[str]:
        """
        Extract all absolute href URLs from HTML for crawl frontier discovery.

        Args:
            html: Source HTML
            url: Base URL for resolving relative links

        Returns:
            List of absolute URLs found in <a> tags
        """
        from urllib.parse import urljoin, urlparse
        import re

        links = []
        # Extract href attributes
        pattern = r'href=(["\'])([^"\']*)\1'
        for match in re.finditer(pattern, html):
            href = match.group(2)
            if href.startswith(("http://", "https://", "/")):
                absolute_url = urljoin(url, href)
                # Only same-domain
                if urlparse(absolute_url).netloc == urlparse(url).netloc:
                    links.append(absolute_url)
        return links

    async def close(self):
        """Clean up all Crawl4AI crawler instances."""
        for session_id in list(self._session_entries.keys()):
            await self._close_session_crawler(session_id)
        self._session_slots.clear()
        self._action_last_start.clear()
        for attr in ("_regular_crawler", "_stealth_crawler", "_undetected_crawler"):
            crawler = getattr(self, attr)
            if crawler:
                await crawler.close()
                setattr(self, attr, None)


def _parse_json(extracted_content: Optional[str]) -> Optional[dict | list]:
    """Safely parse Crawl4AI's extracted_content as JSON."""
    if not extracted_content:
        return None
    try:
        return json.loads(extracted_content)
    except (json.JSONDecodeError, TypeError):
        return None


def _extract_json_ld(html: Optional[str]) -> Optional[dict]:
    """Extract JSON-LD structured data from <script type="application/ld+json"> tags."""
    if not html:
        return None
    import re
    pattern = r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>'
    matches = re.findall(pattern, html, re.DOTALL | re.IGNORECASE)
    results = []
    for raw in matches:
        try:
            results.append(json.loads(raw.strip()))
        except (json.JSONDecodeError, TypeError):
            continue
    if not results:
        return None
    # Always return a dict — multiple blocks are wrapped in standard JSON-LD @graph envelope
    return results[0] if len(results) == 1 else {"@graph": results}


def _md_key(raw: str) -> str:
    import re
    return re.sub(r'[^a-z0-9]+', '_', raw.strip().lower()).strip('_')


def _extract_from_markdown(markdown: Optional[str]) -> Optional[dict]:
    """Extract structured key-value data from rendered markdown as last-resort fallback.

    Handles three patterns common in e-commerce product pages:
      **Key:** Value          (bold inline key-value)
      * Key: Value            (list item inline)
      * Key:\\n## Value       (label + h2 on next line)
      * Key:\\nValue          (label + plain text on next line)
    """
    if not markdown:
        return None
    import re

    result: dict = {}

    # h1 → name
    m = re.search(r'^# (.+)$', markdown, re.MULTILINE)
    if m:
        result['name'] = m.group(1).strip()

    # **Key:** Value  or  **Key:** **Value**
    for m in re.finditer(
        r'\*\*([^*:\n]{1,40}):\*\*\s+\*?\*?([^*\n]{1,300}?)\*?\*?\s*$',
        markdown,
        re.MULTILINE,
    ):
        k = _md_key(m.group(1))
        v = m.group(2).strip().strip('*').strip()
        if k and v:
            result[k] = v

    # * Key: Value  (inline, no leading **)
    for m in re.finditer(
        r'^\s+\*\s+(?!\*\*)([^*:\[\n]{1,40}):\s+([^\[\n]{1,300})$',
        markdown,
        re.MULTILINE,
    ):
        k = _md_key(m.group(1))
        v = m.group(2).strip()
        if k and v:
            result[k] = v

    # * Key:\n## Value  (label then h2 value)
    for m in re.finditer(
        r'^\s+\*\s+([^*:\[\n]{1,40}):\s*$\n(?:[ \t]*\n)*[ \t]*##\s+([^!\n][^\n]{0,300})$',
        markdown,
        re.MULTILINE,
    ):
        k = _md_key(m.group(1))
        v = m.group(2).strip()
        if k and v:
            result[k] = v

    # * Key:\nValue  (label then plain-text value, no ## prefix)
    for m in re.finditer(
        r'^\s+\*\s+([^*:\[\n]{1,40}):\s*$\n(?:[ \t]*\n)*([^#\s*\[\n][^\n]{0,300})$',
        markdown,
        re.MULTILINE,
    ):
        k = _md_key(m.group(1))
        v = m.group(2).strip()
        if k and v:
            result[k] = v

    return result if result else None
