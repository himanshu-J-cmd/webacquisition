"""
Browser Configuration — Expose Crawl4AI BrowserConfig options.

Provides typed configuration for browser behavior including headers, cookies,
user agents, viewport settings, and proxy configuration.
"""

import logging
import os
import sys
from typing import Optional, Any
from pydantic import BaseModel
from crawl4ai import BrowserConfig

from shared import logging as slog

logger = logging.getLogger(__name__)


def _proxy_chromium_bypass_args() -> list[str]:
    """Fallback when mitmproxy CA is not installed — scraping works but UI shows Not secure."""
    return [
        "--ignore-certificate-errors",
        "--ignore-certificate-errors-spki-list",
        "--allow-insecure-localhost",
    ]


def _mitmproxy_ca_cert_path() -> str | None:
    explicit = (os.environ.get("MITMPROXY_CA_CERT") or "").strip()
    if explicit and os.path.isfile(explicit):
        return explicit
    for candidate in (
        "/mitmproxy-certs/mitmproxy-ca-cert.pem",
        "/app/certs/mitmproxy-ca-cert.pem",
        os.path.join(
            (os.environ.get("ORCHESTRATOR_VENV") or r"C:\venvs\ldparts-orchestrator").strip(),
            "certs",
            "mitmproxy-ca-cert.pem",
        ),
    ):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _proxy_ca_trusted_locally() -> bool:
    if (os.environ.get("EGRESS_PROXY_CA_TRUSTED") or "").lower() in ("1", "true", "yes"):
        return True
    return _mitmproxy_ca_cert_path() is not None


def _apply_proxy_settings(kwargs: dict, proxy: str | None) -> None:
    """Route through mitmproxy; trust CA when present, else bypass TLS verification."""
    if not proxy:
        return
    kwargs["proxy"] = proxy
    existing = list(kwargs.get("extra_args") or [])
    ca_path = _mitmproxy_ca_cert_path()
    if _proxy_ca_trusted_locally() and ca_path:
        import_flag = f"--root-certs-import-path={ca_path}"
        if import_flag not in existing:
            existing.append(import_flag)
        kwargs["ignore_https_errors"] = False
        logger.info("egress_proxy_tls: trusted CA %s", ca_path)
    else:
        kwargs["ignore_https_errors"] = True
        for flag in _proxy_chromium_bypass_args():
            if flag not in existing:
                existing.append(flag)
        logger.warning(
            "egress_proxy_tls: no mitmproxy CA found; using ignore_https_errors "
            "(set MITMPROXY_CA_CERT or mount /mitmproxy-certs for trusted TLS)"
        )
    kwargs["extra_args"] = existing


def _display_available() -> bool:
    # Windows/macOS local dev always has a display; Linux/Docker uses DISPLAY.
    if sys.platform in ("win32", "darwin"):
        return True
    return bool(os.environ.get("DISPLAY"))


def resolve_headless(
    requested: bool | None,
    mode: str,
    *,
    enable_stealth: bool = False,
) -> bool:
    """Pick headless mode; force headless when no X display (e.g. bare Docker without Xvfb)."""
    normalized = (mode or "default").strip().lower()

    if requested is not None:
        if requested is False and not _display_available():
            logger.warning(
                "headless_forced_true: DISPLAY is unset; headed Chromium is unavailable"
            )
            return True
        return requested

    if normalized in ("undetected", "stealth") or enable_stealth:
        if not _display_available():
            logger.warning(
                "headless_default_true: no DISPLAY for stealth/undetected; using headless"
            )
            return True
        return False

    return True


class BrowserConfigRequest(BaseModel):
    """Browser configuration for Crawl4AI."""

    headless: bool = True
    viewport_width: int = 1920
    viewport_height: int = 1080
    user_agent: Optional[str] = None
    accept_language: Optional[str] = None
    extra_http_headers: Optional[dict[str, str]] = None
    cookies: Optional[list[dict[str, Any]]] = None
    proxy: Optional[str] = None
    proxy_bypass_list: Optional[list[str]] = None
    ignore_https_errors: bool = False
    java_script_enabled: bool = True
    locale: Optional[str] = None
    timezone: Optional[str] = None
    geolocation: Optional[dict[str, float]] = None
    permissions: Optional[list[str]] = None
    enable_stealth: bool = False
    browser_mode: str = "default"  # "default" | "stealth" | "undetected"


class BrowserConfigBuilder:
    """Helper to build BrowserConfig objects."""

    @staticmethod
    def default() -> BrowserConfig:
        """Default configuration (headless, 1920x1080, standard UA)."""
        return BrowserConfig(headless=True, viewport_width=1920, viewport_height=1080)

    @staticmethod
    def mobile() -> BrowserConfig:
        """Mobile browser configuration."""
        return BrowserConfig(
            headless=True,
            viewport_width=375,
            viewport_height=667,
            user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 14_0 like Mac OS X)",
        )

    @staticmethod
    def desktop_with_headers() -> BrowserConfig:
        """Desktop with comprehensive headers."""
        return BrowserConfig(
            headless=True,
            viewport_width=1920,
            viewport_height=1080,
            extra_http_headers={
                "Accept-Language": "en-US,en;q=0.9",
                "Accept-Encoding": "gzip, deflate, br",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "none",
                "Sec-Fetch-User": "?1",
                "Cache-Control": "max-age=0",
            },
        )

    @staticmethod
    def bot_detection_evasion() -> BrowserConfig:
        """Configuration to evade bot detection via UA/header spoofing."""
        return BrowserConfig(
            headless=True,
            viewport_width=1920,
            viewport_height=1080,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            extra_http_headers={
                "Accept-Language": "en-US,en;q=0.9",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "none",
            },
            ignore_https_errors=False,
        )

    @staticmethod
    def _with_stealth(
        headless: bool,
        extra_args: list[str] | None = None,
        *,
        user_data_dir: str | None = None,
        use_managed_browser: bool | None = None,
        use_persistent_context: bool | None = None,
        proxy: str | None = None,
    ) -> BrowserConfig:
        """Build BrowserConfig with stealth flags supported by the installed crawl4ai."""
        base_kwargs: dict = {
            "headless": headless,
            "viewport_width": 1920,
            "viewport_height":1080,
        }
        if user_data_dir:
            base_kwargs["user_data_dir"] = user_data_dir
        if use_managed_browser is not None:
            base_kwargs["use_managed_browser"] = use_managed_browser
        if use_persistent_context is not None:
            base_kwargs["use_persistent_context"] = use_persistent_context
        if extra_args:
            base_kwargs["extra_args"] = extra_args
        _apply_proxy_settings(base_kwargs, proxy)
        stealth_args = list(base_kwargs.pop("extra_args", None) or [])
        stealth_args.extend([
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--no-sandbox",
        ])
        if not headless:
            # Make headed Chromium visible on the interactive desktop (Windows/local dev).
            stealth_args.extend(["--start-maximized", "--window-position=0,0"])
        base_kwargs["extra_args"] = stealth_args

        for stealth_key in ("enable_stealth", "use_stealth"):
            try:
                return BrowserConfig(**base_kwargs, **{stealth_key: True})
            except TypeError:
                continue

        logger.warning("Stealth flags not supported; using bot_detection_evasion UA")
        cfg = BrowserConfigBuilder.bot_detection_evasion()
        fallback_kwargs: dict = {
            "headless": headless,
            "viewport_width": 1920,
            "viewport_height": 1080,
            "user_agent": cfg.user_agent if hasattr(cfg, "user_agent") else None,
            "extra_args": stealth_args,
        }
        _apply_proxy_settings(fallback_kwargs, proxy)
        try:
            return BrowserConfig(**fallback_kwargs)
        except TypeError:
            fallback_kwargs.pop("user_agent", None)
            _apply_proxy_settings(fallback_kwargs, proxy)
            return BrowserConfig(**fallback_kwargs)

    @staticmethod
    def stealth(
        headless: bool = False,
        *,
        user_data_dir: str | None = None,
        use_managed_browser: bool | None = None,
        use_persistent_context: bool | None = None,
        proxy: str | None = None,
    ) -> BrowserConfig:
        """Stealth mode — non-headless + stealth for anti-bot sites."""
        return BrowserConfigBuilder._with_stealth(
            headless=headless,
            user_data_dir=user_data_dir,
            use_managed_browser=use_managed_browser,
            use_persistent_context=use_persistent_context,
            proxy=proxy,
        )

    @staticmethod
    def undetected(
        headless: bool = False,
        *,
        user_data_dir: str | None = None,
        use_managed_browser: bool | None = None,
        use_persistent_context: bool | None = None,
        proxy: str | None = None,
    ) -> BrowserConfig:
        """Max evasion — non-headless + stealth for heavily bot-protected targets."""
        return BrowserConfigBuilder._with_stealth(
            headless=headless,
            user_data_dir=user_data_dir,
            use_managed_browser=use_managed_browser,
            use_persistent_context=use_persistent_context,
            proxy=proxy,
        )

    @staticmethod
    def for_scrape_request(
        mode: str,
        *,
        headless: bool | None = None,
        enable_stealth: bool = False,
        user_data_dir: str | None = None,
        use_managed_browser: bool | None = None,
        use_persistent_context: bool | None = None,
        proxy: str | None = None,
    ) -> BrowserConfig:
        """Resolve BrowserConfig from a scrape request's anti-bot settings."""
        normalized = (mode or "default").strip().lower()
        resolved_headless = resolve_headless(
            headless,
            normalized,
            enable_stealth=enable_stealth,
        )
        if normalized == "undetected":
            return BrowserConfigBuilder.undetected(
                headless=resolved_headless,
                user_data_dir=user_data_dir,
                use_managed_browser=use_managed_browser,
                use_persistent_context=use_persistent_context,
                proxy=proxy,
            )
        if normalized == "stealth" or enable_stealth:
            return BrowserConfigBuilder.stealth(
                headless=resolved_headless,
                user_data_dir=user_data_dir,
                use_managed_browser=use_managed_browser,
                use_persistent_context=use_persistent_context,
                proxy=proxy,
            )
        if enable_stealth:
            return BrowserConfigBuilder.stealth(
                headless=resolved_headless,
                user_data_dir=user_data_dir,
                use_managed_browser=use_managed_browser,
                use_persistent_context=use_persistent_context,
                proxy=proxy,
            )
        base_kwargs: dict = {
            "headless": resolved_headless,
            "viewport_width": 1920,
            "viewport_height": 1080,
        }
        if user_data_dir:
            base_kwargs["user_data_dir"] = user_data_dir
        if use_managed_browser is not None:
            base_kwargs["use_managed_browser"] = use_managed_browser
        if use_persistent_context is not None:
            base_kwargs["use_persistent_context"] = use_persistent_context
        _apply_proxy_settings(base_kwargs, proxy)
        try:
            return BrowserConfig(**base_kwargs)
        except TypeError:
            # Older crawl4ai builds may not support persistent profile args.
            base_kwargs.pop("user_data_dir", None)
            base_kwargs.pop("use_managed_browser", None)
            base_kwargs.pop("use_persistent_context", None)
            return BrowserConfig(**base_kwargs)

    @staticmethod
    def from_request(req: BrowserConfigRequest) -> BrowserConfig:
        """Build BrowserConfig from API request.

        Args:
            req: BrowserConfigRequest with user settings

        Returns:
            Configured BrowserConfig object
        """
        return BrowserConfig(
            headless=req.headless,
            viewport_width=req.viewport_width,
            viewport_height=req.viewport_height,
            user_agent=req.user_agent,
            accept_language=req.accept_language,
            extra_http_headers=req.extra_http_headers,
            cookies=req.cookies,
            proxy=req.proxy,
            proxy_bypass_list=req.proxy_bypass_list,
            ignore_https_errors=req.ignore_https_errors,
            java_script_enabled=req.java_script_enabled,
            locale=req.locale,
            timezone=req.timezone,
            geolocation=req.geolocation,
            permissions=req.permissions,
        )


def create_browser_config(
    headless: bool = True,
    viewport_width: int = 1920,
    viewport_height: int = 1080,
    user_agent: Optional[str] = None,
    proxy: Optional[str] = None,
    extra_headers: Optional[dict[str, str]] = None,
    cookies: Optional[list[dict[str, Any]]] = None,
) -> BrowserConfig:
    """Create BrowserConfig with common settings.

    Args:
        headless: Run browser in headless mode
        viewport_width: Browser window width
        viewport_height: Browser window height
        user_agent: Custom user agent
        proxy: HTTP proxy (e.g., http://proxy.example.com:8080)
        extra_headers: Additional HTTP headers
        cookies: Pre-set cookies

    Returns:
        Configured BrowserConfig
    """
    return BrowserConfig(
        headless=headless,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        user_agent=user_agent,
        extra_http_headers=extra_headers,
        cookies=cookies,
        proxy=proxy,
    )


def build_crawler_strategy(browser_config: BrowserConfig, mode: str):
    """Return an AsyncPlaywrightCrawlerStrategy for undetected mode, else None (default strategy).

    Falls back to None if crawl4ai does not expose UndetectedAdapter in this build,
    letting AsyncWebCrawler use its built-in Playwright strategy with the stealth BrowserConfig.
    """
    if mode == "undetected":
        try:
            from crawl4ai import UndetectedAdapter
            from crawl4ai.async_crawler_strategy import AsyncPlaywrightCrawlerStrategy
            return AsyncPlaywrightCrawlerStrategy(
                browser_config=browser_config,
                browser_adapter=UndetectedAdapter(),
            )
        except (ImportError, AttributeError, TypeError) as exc:
            logger.warning(
                f"UndetectedAdapter unavailable ({exc}); using stealth BrowserConfig without undetected strategy"
            )
    return None


# Preset configurations
BROWSER_PRESETS = {
    "default": lambda: BrowserConfigBuilder.default(),
    "mobile": lambda: BrowserConfigBuilder.mobile(),
    "desktop_with_headers": lambda: BrowserConfigBuilder.desktop_with_headers(),
    "bot_detection_evasion": lambda: BrowserConfigBuilder.bot_detection_evasion(),
    "stealth": lambda: BrowserConfigBuilder.stealth(),
    "undetected": lambda: BrowserConfigBuilder.undetected(),
}


def get_browser_preset(name: str) -> BrowserConfig:
    """Get a preset browser configuration.

    Available presets:
    - default: Standard headless, 1920x1080
    - mobile: Mobile device emulation (375x667)
    - desktop_with_headers: Desktop with full headers
    - bot_detection_evasion: UA/header evasion (headless)
    - stealth: headless=False + use_stealth
    - undetected: headless=False + use_stealth (max evasion)

    Args:
        name: Preset name

    Returns:
        Configured BrowserConfig

    Raises:
        ValueError: If preset not found
    """
    if name not in BROWSER_PRESETS:
        raise ValueError(
            f"Unknown preset: {name}. Available: {list(BROWSER_PRESETS.keys())}"
        )
    return BROWSER_PRESETS[name]()
