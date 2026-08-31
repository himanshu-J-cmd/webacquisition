import asyncio
import json

from unittest.mock import MagicMock

from shared.domain_block import (
    alert_sent_key,
    antibot_from_crawl_stats,
    apex_domains_from_allowlist,
    block_domain,
    block_domain_sync,
    blocked_key,
    classify_block_reason,
    clear_interactive_exempt_sync,
    clear_session_active,
    clear_session_active_sync,
    cookies_promoted_to_apex,
    detect_antibot,
    domain_blocked_payload,
    enrich_block_reason,
    get_block_reason,
    get_block_reason_sync,
    interactive_exempt_key,
    is_domain_blocked,
    is_domain_blocked_sync,
    is_hard_waf_block_reason,
    is_interactive_exempt,
    is_interactive_exempt_sync,
    mark_alert_sent_sync,
    mark_interactive_exempt,
    mark_interactive_exempt_sync,
    mark_session_active,
    mark_session_active_sync,
    parse_blocked_reason,
    release_domain_block_sync,
    resolve_active_session_sync,
    resolve_block_domain,
    session_domain_aliases,
    session_family_domain,
    set_session_primary_domain_sync,
    should_persist_domain_block,
)


class _FakeRedis:
    """Minimal in-memory Redis stand-in for integration-style domain_block tests."""

    def __init__(self) -> None:
        self.store: dict[str, bytes | str] = {}

    @staticmethod
    def _key(key: str | bytes) -> str:
        return key.decode() if isinstance(key, bytes) else str(key)

    def set(self, key: str | bytes, val: bytes | str, ex: int | None = None, nx: bool = False) -> bool:
        k = self._key(key)
        if nx and k in self.store:
            return False
        self.store[k] = val
        return True

    def get(self, key: str | bytes):
        return self.store.get(self._key(key))

    def delete(self, *keys: str | bytes) -> int:
        removed = 0
        for key in keys:
            k = self._key(key)
            if k in self.store:
                del self.store[k]
                removed += 1
        return removed

    def scan_iter(self, match: str = "*", count: int | None = None):
        prefix = match.rstrip("*")
        return [k.encode() for k in self.store if k.startswith(prefix)]


class _AsyncFakeRedis(_FakeRedis):
    """Async wrapper for orchestrator mark_interactive_exempt tests."""

    async def set(self, key: str | bytes, val: bytes | str, ex: int | None = None, nx: bool = False) -> bool:
        return super().set(key, val, ex=ex, nx=nx)

    async def get(self, key: str | bytes):
        return super().get(key)

    async def delete(self, *keys: str | bytes) -> int:
        return super().delete(*keys)


def test_detect_cloudflare_challenge_platform():
    html = '<html><script src="/cdn-cgi/challenge-platform/h/b/scripts/main.js"></script></html>'
    assert detect_antibot(200, html) == "Cloudflare challenge platform"
    assert is_hard_waf_block_reason("Cloudflare challenge platform")


def test_detect_403_short_body():
    assert detect_antibot(403, b"denied") == "HTTP 403 with short response body"
    assert is_hard_waf_block_reason("HTTP 403 with short response body")


def test_detect_clean_page():
    html = "<html><body><h1>Welcome</h1></body></html>"
    assert detect_antibot(200, html) is None


def test_antibot_from_crawl_stats_waf_only():
    stats = {"proxies_used": [{"blocked": True, "reason": "PerimeterX block"}]}
    assert antibot_from_crawl_stats(stats) == "PerimeterX block"


def test_crawl_stats_structural_not_waf():
    stats = {
        "proxies_used": [
            {
                "blocked": True,
                "reason": "Structural: no_content_elements on small page (183 bytes)",
            }
        ]
    }
    assert antibot_from_crawl_stats(stats) is None
    assert not is_hard_waf_block_reason(
        "Structural: no_content_elements on small page (183 bytes)"
    )


def test_recaptcha_widget_not_waf_block():
    html = '<form><div class="g-recaptcha" data-sitekey="x"></div></form>'
    assert detect_antibot(200, html) is None


def test_interactive_scrape_never_persists_block():
    assert not should_persist_domain_block("Cloudflare challenge platform", interactive=True)
    assert should_persist_domain_block("Cloudflare challenge platform", interactive=False)


def test_incapsula_resource_script_not_block():
    html = '<html><script src="/_Incapsula_Resource?SWJIYLWA=1"></script></html>'
    assert detect_antibot(200, html) is None


def test_cloudflare_only_skips_imperva():
    html = '<html><p>incapsula incident id=123</p></html>'
    assert detect_antibot(200, html, cloudflare_only=True) is None
    assert detect_antibot(200, html) == "Imperva/Incapsula block"


def test_classify_block_reason():
    assert classify_block_reason("Target site rate-limited (429 detected). Platform issued hard stop.") == "rate_limit"
    assert classify_block_reason("HTTP 403 with short response body") == "http_403"
    assert classify_block_reason("Cloudflare challenge form") == "cloudflare"
    assert classify_block_reason("PerimeterX block") == "waf"


def test_domain_blocked_payload_uses_redis_reason():
    payload = domain_blocked_payload(
        "oem.example.com",
        "Cloudflare edge error (HTTP 524)",
    )
    assert payload["domain"] == "oem.example.com"
    assert payload["reason"] == "Cloudflare edge error (HTTP 524)"
    assert payload["error"] == "Cloudflare edge error (HTTP 524)"
    assert payload["block_type"] == "cloudflare"


def test_parse_blocked_reason_from_egress_json():
    body = json.dumps(domain_blocked_payload("oem.example.com", "Cloudflare challenge form"))
    assert parse_blocked_reason(body) == "Cloudflare challenge form"
    assert parse_blocked_reason(json.loads(body)) == "Cloudflare challenge form"


def test_mark_interactive_exempt_retains_hard_waf_block():
    redis = MagicMock()
    domain = "snaponepc.com"
    reason = "HTTP 502 with short response body (possible WAF block)"

    def _get(key):
        key_s = key.decode() if isinstance(key, bytes) else str(key)
        if key_s == blocked_key(domain):
            return reason.encode()
        return None

    redis.get.side_effect = _get
    mark_interactive_exempt_sync(redis, domain, ttl_seconds=60)
    redis.set.assert_called_once_with(interactive_exempt_key(domain), b"1", ex=60)
    redis.delete.assert_not_called()
    assert is_domain_blocked_sync(redis, domain)


def test_mark_interactive_exempt_retains_soft_block():
    redis = _FakeRedis()
    domain = "oem.example.com"
    reason = "Structural: no_content_elements on small page (183 bytes)"

    block_domain_sync(redis, domain, reason)
    mark_interactive_exempt_sync(redis, domain, ttl_seconds=60)
    assert is_interactive_exempt_sync(redis, domain)
    assert is_domain_blocked_sync(redis, domain)
    assert get_block_reason_sync(redis, domain) == reason


def test_snaponepc_rebootstrap_login_retains_hard_waf_block():
    """Simulate post-531 rebootstrap: login exempt on, domain_blocked stays set."""
    redis = _FakeRedis()
    domain = "snaponepc.com"
    reason = "HTTP 502 with short response body (possible WAF block)"

    block_domain_sync(redis, domain, reason)
    assert is_domain_blocked_sync(redis, domain)

    mark_interactive_exempt_sync(redis, domain, ttl_seconds=3600)
    assert is_interactive_exempt_sync(redis, domain)
    assert is_domain_blocked_sync(redis, domain)
    assert get_block_reason_sync(redis, domain) == reason

    clear_interactive_exempt_sync(redis, domain)
    assert not is_interactive_exempt_sync(redis, domain)
    assert is_domain_blocked_sync(redis, domain), "post-login preflight must still see block"


def test_admin_release_clears_hard_waf_block():
    redis = _FakeRedis()
    domain = "snaponepc.com"
    block_domain_sync(redis, domain, "HTTP 502 with short response body (possible WAF block)")
    mark_alert_sent_sync(redis, domain)

    assert release_domain_block_sync(redis, domain)
    assert not is_domain_blocked_sync(redis, domain)
    assert redis.get(alert_sent_key(domain)) is None


def test_egress_would_allow_login_while_hard_block_and_exempt():
    """Egress preflight: blocked + interactive_exempt → traffic allowed (no 531)."""
    redis = _FakeRedis()
    domain = "kiatechinfo.snapon.com"
    block_domain_sync(redis, domain, "Cloudflare challenge platform")
    mark_interactive_exempt_sync(redis, domain)

    blocked = is_domain_blocked_sync(redis, domain)
    exempt = is_interactive_exempt_sync(redis, domain)
    would_reject = blocked and not exempt
    assert blocked and exempt and not would_reject


def test_egress_would_reject_post_login_when_exempt_cleared():
    redis = _FakeRedis()
    domain = "snaponepc.com"
    block_domain_sync(redis, domain, "HTTP 502 with short response body (possible WAF block)")
    mark_interactive_exempt_sync(redis, domain)
    clear_interactive_exempt_sync(redis, domain)

    blocked = is_domain_blocked_sync(redis, domain)
    exempt = is_interactive_exempt_sync(redis, domain)
    would_reject = blocked and not exempt
    assert would_reject


def test_mark_interactive_exempt_async_retains_hard_waf_block():
    async def _run() -> None:
        redis = _AsyncFakeRedis()
        domain = "snaponepc.com"
        reason = "HTTP 502 with short response body (possible WAF block)"
        await block_domain(redis, domain, reason)

        await mark_interactive_exempt(redis, domain, ttl_seconds=60)

        assert await is_interactive_exempt(redis, domain)
        assert await is_domain_blocked(redis, domain)
        assert await get_block_reason(redis, domain) == reason

    asyncio.run(_run())


def test_resolve_active_session_names_the_single_in_flight_scrape():
    redis = _FakeRedis()
    assert resolve_active_session_sync(redis) is None

    mark_session_active_sync(redis, "sess-abc")
    assert resolve_active_session_sync(redis) == "sess-abc"

    clear_session_active_sync(redis, "sess-abc")
    assert resolve_active_session_sync(redis) is None


def test_resolve_active_session_refuses_to_guess_between_scrapes():
    """Two scrapes in flight — naming either one would be a coin flip, so name neither."""
    redis = _FakeRedis()
    mark_session_active_sync(redis, "sess-abc")
    mark_session_active_sync(redis, "sess-xyz")
    assert resolve_active_session_sync(redis) is None

    clear_session_active_sync(redis, "sess-xyz")
    assert resolve_active_session_sync(redis) == "sess-abc"


def test_resolve_active_session_survives_redis_failure():
    class _BrokenRedis:
        def scan_iter(self, match: str = "*", count: int | None = None):
            raise RuntimeError("redis unavailable")

    assert resolve_active_session_sync(_BrokenRedis()) is None


def test_mark_session_active_ignores_empty_session_id():
    redis = _FakeRedis()
    mark_session_active_sync(redis, "")
    assert redis.store == {}


def test_session_active_async_roundtrip():
    async def _run() -> None:
        redis = _AsyncFakeRedis()
        await mark_session_active(redis, "sess-async")
        assert resolve_active_session_sync(redis) == "sess-async"
        await clear_session_active(redis, "sess-async")
        assert resolve_active_session_sync(redis) is None

    asyncio.run(_run())


def test_session_family_domain_groups_mazda_subdomains():
    assert session_family_domain("www.mazdaserviceinfo.com") == "mazdaserviceinfo.com"
    assert session_family_domain("am.mazdaserviceinfo.com") == "mazdaserviceinfo.com"
    assert session_family_domain("https://am.mazdaserviceinfo.com/x") == "mazdaserviceinfo.com"


def test_session_family_domain_keeps_kia_exact_host():
    assert session_family_domain("kiatechinfo.snapon.com") == "kiatechinfo.snapon.com"
    allow = apex_domains_from_allowlist(
        ["kiatechinfo.snapon.com", "*.snapon.com", "mazdaserviceinfo.com", "*.mazdaserviceinfo.com"]
    )
    assert "snapon.com" not in allow
    assert "mazdaserviceinfo.com" in allow
    assert session_family_domain("kiatechinfo.snapon.com", apex_domains=allow) == "kiatechinfo.snapon.com"


def test_session_domain_aliases_include_apex_and_www():
    aliases = session_domain_aliases("www.mazdaserviceinfo.com")
    assert "www.mazdaserviceinfo.com" in aliases
    assert "mazdaserviceinfo.com" in aliases


def test_cookies_promoted_to_apex_rewrites_host_only_mazda_sso():
    cookies = [
        {"name": "JSESSIONID", "value": "abc", "domain": "www.mazdaserviceinfo.com", "path": "/", "httpOnly": True, "secure": True, "sameSite": "Lax", "expires": -1},
        {"name": "cf_clearance", "value": "x", "domain": ".cloudflare.com", "path": "/"},
        {"name": "already", "value": "y", "domain": ".mazdaserviceinfo.com", "path": "/"},
    ]
    promoted = cookies_promoted_to_apex(cookies, scrape_host="www.mazdaserviceinfo.com")
    assert len(promoted) == 1
    assert promoted[0]["name"] == "JSESSIONID"
    assert promoted[0]["domain"] == ".mazdaserviceinfo.com"
    assert promoted[0]["httpOnly"] is True
    assert "expires" not in promoted[0]


def test_interactive_exempt_apex_covers_sibling_subdomain():
    redis = _FakeRedis()
    mark_interactive_exempt_sync(redis, "mazdaserviceinfo.com", ttl_seconds=60)
    assert is_interactive_exempt_sync(redis, "am.mazdaserviceinfo.com")
    assert is_interactive_exempt_sync(redis, "www.mazdaserviceinfo.com")


def test_resolve_block_domain_direct_oem():
    assert resolve_block_domain("www.partslink24.com") == "www.partslink24.com"


def test_resolve_block_domain_third_party_via_referer():
    assert resolve_block_domain(
        "app.usercentrics.eu",
        referer="https://www.partslink24.com/pl24-app/mini_parts/0/0",
    ) == "www.partslink24.com"


def test_resolve_block_domain_third_party_via_session_primary():
    redis = _FakeRedis()
    set_session_primary_domain_sync(redis, "sess-1", "www.partslink24.com")
    assert resolve_block_domain(
        "app.usercentrics.eu",
        session_id="sess-1",
        redis_client=redis,
    ) == "www.partslink24.com"


def test_resolve_block_domain_prefers_scrape_api_header_over_referer():
    assert resolve_block_domain(
        "app.usercentrics.eu",
        primary_domain="www.partslink24.com",
        referer="https://other.example.com/page",
    ) == "www.partslink24.com"


def test_resolve_block_domain_no_scrape_context_blocks_upstream():
    assert resolve_block_domain("app.usercentrics.eu") == "app.usercentrics.eu"


def test_resolve_block_domain_filters_third_party_with_allowed_domains():
    allowed = ["mazdaserviceinfo.com", "*.mazdaserviceinfo.com", "partslink24.com", "*.partslink24.com"]
    # 1. Third party host without scrape context is ignored / not blocked
    assert resolve_block_domain("www.googletagmanager.com", allowed_domains=allowed) is None

    # 2. Third party host with session context resolves to OEM target domain
    redis = _FakeRedis()
    set_session_primary_domain_sync(redis, "sess-mazda", "mazdaserviceinfo.com")
    assert resolve_block_domain(
        "www.googletagmanager.com",
        session_id="sess-mazda",
        redis_client=redis,
        allowed_domains=allowed,
    ) == "mazdaserviceinfo.com"

    # 3. Third party host with active single session fallback resolves to OEM
    mark_session_active_sync(redis, "sess-mazda")
    assert resolve_block_domain(
        "www.googletagmanager.com",
        redis_client=redis,
        allowed_domains=allowed,
    ) == "mazdaserviceinfo.com"

    # 4. Direct OEM block works with allowed domains
    assert resolve_block_domain("am.mazdaserviceinfo.com", allowed_domains=allowed) == "am.mazdaserviceinfo.com"


def test_enrich_block_reason_notes_upstream():
    reason = enrich_block_reason(
        "HTTP 403 with short response body",
        "app.usercentrics.eu",
        "www.partslink24.com",
    )
    assert "via app.usercentrics.eu" in reason
