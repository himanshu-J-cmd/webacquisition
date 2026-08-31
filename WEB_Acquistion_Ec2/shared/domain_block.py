"""Anti-bot detection and egress domain block (domain_blocked:{domain} in Redis).

Blocks persist until explicitly released via the admin lock release API.
"""
from __future__ import annotations

import fnmatch
import json
import re
from typing import Any, Sequence
from urllib.parse import urlparse

BLOCKED_KEY_PREFIX = "domain_blocked:"
INTERACTIVE_EXEMPT_PREFIX = "interactive_exempt:"
ALERT_SENT_PREFIX = "alert_sent:"
ACTIVE_SESSION_PREFIX = "acq_active_session:"
SESSION_PRIMARY_PREFIX = "acq_session_primary:"
SHORT_BODY_THRESHOLD = 8192
SESSION_PRIMARY_TTL_SECONDS = 7200

# In-flight scrape registrations expire on their own so a crashed worker cannot
# leave a stale session id attached to later alerts.
ACTIVE_SESSION_TTL_SECONDS = 900

# Internal headers the orchestrator stamps on per-session browser traffic so the
# egress proxy can attribute a target block to the scrape session that caused it.
# The proxy strips these before forwarding upstream — the target site never sees them.
# The proxy strips these before forwarding upstream — the target site never sees them.
ACQ_SESSION_HEADER = "x-acq-session-id"
ACQ_PRIMARY_DOMAIN_HEADER = "x-acq-primary-domain"

# Cloudflare edge 5xx codes (web server returned an error / unreachable / timeout).
# These pages are served by Cloudflare itself, so any body size is a Cloudflare block.
_CLOUDFLARE_5XX_CODES = (520, 521, 522, 523, 524, 525, 526, 527, 530)
# Other 5xx that indicate a WAF/edge interstitial only when the body is short.
_SHORT_BODY_5XX_CODES = (500, 502, 503, 504)

# Cloudflare-only markers (used during OEM login / session navigation).
_CLOUDFLARE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r'id=["\']challenge-form["\']', re.I), "Cloudflare challenge form"),
    (re.compile(r"/cdn-cgi/challenge-platform/", re.I), "Cloudflare challenge platform"),
    (re.compile(r"cf-challenge|__cf_chl_", re.I), "Cloudflare challenge"),
    (re.compile(r"challenge\.cloudflare\.com", re.I), "Cloudflare challenge host"),
    (re.compile(r"cf-turnstile|challenges\.cloudflare\.com/turnstile", re.I), "Cloudflare Turnstile"),
)

# Other WAF vendors — not used during interactive login sessions.
_OTHER_WAF_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"akamai.?(?:ghost|block)|access denied.*akamai", re.I), "Akamai block"),
    (re.compile(r"perimeterx|_pxAppId|px-captcha", re.I), "PerimeterX block"),
    (re.compile(r"datadome\.co|geo\.captcha-delivery\.com", re.I), "DataDome block"),
    # Do not match _Incapsula_Resource — OEM sites embed that script on normal pages.
    (re.compile(r"incapsula incident|access denied.{0,120}incapsula", re.I), "Imperva/Incapsula block"),
    (re.compile(r"sucuri_cloudproxy|sucuri\.net", re.I), "Sucuri firewall"),
)

_ANTIBOT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    *_CLOUDFLARE_PATTERNS,
    *_OTHER_WAF_PATTERNS,
)

# Crawl4AI soft heuristics — not WAF blocks (login/CAPTCHA/slow pages).
_SOFT_BLOCK_MARKERS = (
    "structural:",
    "no_content_elements",
    "small page",
)


def is_hard_waf_block_reason(reason: str | None) -> bool:
    """True only for rate limits and vendor WAF interstitials — not login CAPTCHA widgets."""
    if not reason:
        return False
    lower = reason.lower()
    if any(marker in lower for marker in _SOFT_BLOCK_MARKERS):
        return False
    if lower.startswith("http 403") or lower.startswith("http 429") or lower.startswith("http 503"):
        return True
    if "possible waf block" in lower or "cloudflare edge error" in lower:
        return True
    if "rate-limited" in lower or "429 detected" in lower:
        return True
    waf_vendors = (
        "cloudflare",
        "akamai",
        "perimeterx",
        "datadome",
        "imperva",
        "incapsula",
        "sucuri",
        "target-blocked",
    )
    return any(v in lower for v in waf_vendors)


def is_cloudflare_block_reason(reason: str | None) -> bool:
    if not reason:
        return False
    return "cloudflare" in reason.lower()


def interactive_exempt_key(domain: str) -> str:
    return f"{INTERACTIVE_EXEMPT_PREFIX}{domain}"


def should_persist_domain_block(reason: str | None, *, interactive: bool = False) -> bool:
    """Whether to SET domain_blocked in Redis.

    Login phase only (CAPTCHA/credentials) — never lock. Post-login navigation uses full detection.
    """
    if interactive:
        return False
    return is_hard_waf_block_reason(reason)


def blocked_key(domain: str) -> str:
    return f"{BLOCKED_KEY_PREFIX}{domain}"


def session_primary_key(session_id: str) -> str:
    return f"{SESSION_PRIMARY_PREFIX}{session_id}"


def normalize_host(domain: str | None) -> str:
    """Lowercase hostname without port."""
    if not domain:
        return ""
    host = domain.strip().lower()
    if "://" in host:
        host = urlparse(host).netloc or host
    if host.endswith("."):
        host = host[:-1]
    if ":" in host and not host.startswith("["):
        host = host.rsplit(":", 1)[0]
    return host


# OEM portals where login and content live on sibling subdomains (e.g. Mazda
# www.mazdaserviceinfo.com login vs am.mazdaserviceinfo.com MGSS). Isolated
# sessions used to pin owner lock / cookies / primary-domain to the create-time
# host, which dropped parent-domain SSO cookies. These apexes (plus bare
# ALLOWED_DOMAINS entries) are the session family key.
DEFAULT_SESSION_APEX_DOMAINS: frozenset[str] = frozenset({
    "mazdaserviceinfo.com",
    "mitsubishitechinfo.com",
    "hyundaitechinfo.com",
    "genesistechinfo.com",
    "kiatechinfo.com",
    "partslink24.com",
    "dealerconnection.com",
    "superservice.com",
    "oempartsonline.com",
})


def apex_domains_from_allowlist(patterns: Sequence[str] | None) -> frozenset[str]:
    """Bare allowlist hosts (not wildcards) are session families.

    ``mazdaserviceinfo.com`` + ``*.mazdaserviceinfo.com`` → family apex.
    ``*.snapon.com`` without a bare ``snapon.com`` does **not** collapse Kia
    (``kiatechinfo.snapon.com`` stays an exact owner key).
    """
    if not patterns:
        return frozenset()
    exact: set[str] = set()
    for raw in patterns:
        pat = (raw or "").strip().lower()
        if not pat or pat.startswith("^") or pat in {"*", "*.*"} or pat.startswith("*."):
            continue
        host = normalize_host(pat)
        if host.startswith("www."):
            host = host[4:]
        if host:
            exact.add(host)
    return frozenset(exact)


def session_family_domain(
    host: str | None,
    *,
    apex_domains: Sequence[str] | None = None,
) -> str:
    """Registrable OEM family for owner lock, cookie share, and primary-domain.

    ``www.mazdaserviceinfo.com`` and ``am.mazdaserviceinfo.com`` → ``mazdaserviceinfo.com``.
    ``kiatechinfo.snapon.com`` stays itself unless ``snapon.com`` is a bare apex.
    """
    host = normalize_host(host)
    if not host:
        return ""
    if host.startswith("www."):
        host = host[4:]
    apexes = set(DEFAULT_SESSION_APEX_DOMAINS)
    if apex_domains:
        apexes.update(normalize_host(a) for a in apex_domains if a)
    matches = [a for a in apexes if a and (host == a or host.endswith("." + a))]
    if matches:
        return max(matches, key=len)
    return host


def session_domain_aliases(
    host: str | None,
    *,
    apex_domains: Sequence[str] | None = None,
) -> list[str]:
    """Exact host + family apex + www.apex — used for interactive-exempt keys."""
    host = normalize_host(host)
    if not host:
        return []
    apex = session_family_domain(host, apex_domains=apex_domains)
    aliases: list[str] = []
    for candidate in (host, apex, f"www.{apex}" if apex else ""):
        if candidate and candidate not in aliases:
            aliases.append(candidate)
    if host.startswith("www."):
        bare = host[4:]
        if bare and bare not in aliases:
            aliases.append(bare)
    return aliases


def cookies_promoted_to_apex(
    cookies: Sequence[dict[str, Any]],
    *,
    scrape_host: str,
    apex: str | None = None,
    apex_domains: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Rewrite host-only OEM cookies so sibling subdomains receive them.

    Playwright/Chrome treats ``Set-Cookie`` without ``Domain=`` as host-only.
    Mazda login on ``www`` therefore never sent SSO cookies to ``am`` until we
    re-add them as ``Domain=.mazdaserviceinfo.com`` (old-framework behaviour).
    Third-party cookies are left untouched.
    """
    scrape_host = normalize_host(scrape_host)
    apex = normalize_host(apex) or session_family_domain(
        scrape_host, apex_domains=apex_domains
    )
    if not cookies or not scrape_host or not apex:
        return []

    promoted: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for cookie in cookies:
        if not isinstance(cookie, dict):
            continue
        name = cookie.get("name")
        if not name:
            continue
        raw_domain = str(cookie.get("domain") or "").strip().lower()
        scoped = raw_domain.lstrip(".")
        already_apex = scoped == apex
        on_family = (
            not scoped
            or scoped == scrape_host
            or scoped == apex
            or scoped.endswith("." + apex)
            or scrape_host.endswith("." + scoped)
        )
        if not on_family or already_apex:
            continue
        item: dict[str, Any] = {
            "name": name,
            "value": cookie.get("value", ""),
            "domain": f".{apex}",
            "path": cookie.get("path") or "/",
        }
        for key in ("httpOnly", "secure", "sameSite"):
            if key in cookie and cookie[key] is not None:
                item[key] = cookie[key]
        expires = cookie.get("expires")
        if isinstance(expires, (int, float)) and expires > 0:
            item["expires"] = int(expires)
        dedupe = (str(item["name"]), str(item["domain"]), str(item["path"]))
        if dedupe in seen:
            continue
        seen.add(dedupe)
        promoted.append(item)
    return promoted


def domain_matches_allowed(host: str, patterns: Sequence[str]) -> bool:
    """True when host matches an OEM allowlist entry (exact or glob)."""
    host = normalize_host(host)
    if not host:
        return False
    for pattern in patterns:
        pat = normalize_host(pattern)
        if not pat:
            continue
        if pat.startswith("*."):
            suffix = pat[1:]
            if host == pat[2:] or host.endswith(suffix):
                return True
        if fnmatch.fnmatchcase(host, pat):
            return True
    return False


def is_acquisition_target_domain(
    domain: str | None,
    allowed_patterns: Sequence[str],
    *,
    rate_limit_domains: Sequence[str] | None = None,
) -> bool:
    """True for OEM sites we acquire — not third-party CDNs/analytics."""
    host = normalize_host(domain)
    if not host:
        return False
    if not allowed_patterns and not rate_limit_domains:
        return True
    if allowed_patterns and set(allowed_patterns) <= {"*", "*.*"}:
        return True
    if rate_limit_domains:
        rate_hosts = {normalize_host(d) for d in rate_limit_domains if d}
        if host in rate_hosts:
            return True
    return domain_matches_allowed(host, allowed_patterns)


def resolve_block_domain(
    upstream_domain: str,
    *,
    primary_domain: str | None = None,
    referer: str | None = None,
    session_id: str | None = None,
    redis_client: Any | None = None,
    allowed_domains: Sequence[str] | None = None,
) -> str | None:
    """Pick the Redis lock domain: always the primary target/OEM domain.

    Priority:
    1. Primary candidates: x-acq-primary-domain -> session Redis -> active session Redis -> Referer.
    2. If candidates exist, select the best candidate (preferring one matching OEM targets).
    3. If no candidate exists, only lock upstream if upstream is an OEM target domain.
       Third-party resources (analytics, tag managers, CDNs like googletagmanager.com)
       are never locked when unassociated with an OEM.
    """
    upstream = normalize_host(upstream_domain)
    if not upstream:
        return None

    # 1. Check primary candidates from explicit scrape headers, session Redis, active session, referer
    candidates = _primary_domain_candidates(
        primary_domain, session_id, referer, redis_client
    )
    if candidates:
        if allowed_domains:
            for c in candidates:
                if is_acquisition_target_domain(c, allowed_domains):
                    return c
        return candidates[0]

    # 2. When no scrape context exists, only lock upstream if it is an acquisition target / allowed OEM
    if allowed_domains is not None:
        if is_acquisition_target_domain(upstream, allowed_domains):
            return upstream
        return None

    return upstream


def enrich_block_reason(reason: str, upstream_domain: str, block_domain: str) -> str:
    """Note the upstream host when the lock is applied to the OEM site instead."""
    upstream = normalize_host(upstream_domain)
    block = normalize_host(block_domain)
    if not upstream or upstream == block:
        return reason
    return f"{reason} (via {upstream})"


def _primary_domain_candidates(
    primary_domain: str | None,
    session_id: str | None,
    referer: str | None,
    redis_client: Any | None,
) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []

    def _add(raw: str | None) -> None:
        host = normalize_host(raw)
        if host and host not in seen:
            seen.add(host)
            ordered.append(host)

    _add(primary_domain)
    effective_session_id = session_id
    if not effective_session_id and redis_client is not None:
        effective_session_id = resolve_active_session_sync(redis_client)
    if effective_session_id and redis_client is not None:
        _add(get_session_primary_domain_sync(redis_client, effective_session_id))
    if referer:
        _add(urlparse(referer).netloc)
    return ordered


def classify_block_reason(reason: str | None) -> str:
    """Coarse category for client handling: cloudflare, rate_limit, http_403, waf, unknown."""
    if not reason:
        return "unknown"
    lower = reason.lower()
    if "429" in lower or "rate-limited" in lower:
        return "rate_limit"
    if lower.startswith("http 403") or ("403" in lower and "short response" in lower):
        return "http_403"
    if "cloudflare" in lower:
        return "cloudflare"
    waf_markers = ("akamai", "perimeterx", "datadome", "imperva", "incapsula", "sucuri", "waf")
    if any(marker in lower for marker in waf_markers):
        return "waf"
    return "unknown"


def domain_blocked_payload(domain: str, reason: str | None) -> dict[str, str]:
    """Client-facing JSON body for HTTP 531 when a domain is blocked in Redis."""
    stored = (reason or "").strip() or "target-blocked (reason not recorded)"
    return {
        "error": stored,
        "domain": domain,
        "reason": stored,
        "block_type": classify_block_reason(stored),
    }


def parse_blocked_reason(source: str | bytes | dict | None) -> str | None:
    """Extract the detection reason from egress 531 JSON or orchestrator error bodies."""
    if source is None:
        return None
    if isinstance(source, dict):
        for key in ("block_reason", "reason", "error", "detail"):
            val = source.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return None
    text = source.decode("utf-8", errors="ignore") if isinstance(source, bytes) else str(source).strip()
    if not text:
        return None
    if text.startswith("{"):
        try:
            return parse_blocked_reason(json.loads(text))
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    return None


def alert_sent_key(domain: str) -> str:
    return f"{ALERT_SENT_PREFIX}{domain}"


def _html_text(html: str | bytes | None) -> str:
    if html is None:
        return ""
    if isinstance(html, bytes):
        return html.decode("utf-8", errors="ignore")
    return html


def detect_antibot(
    status_code: int | None,
    html: str | bytes | None,
    *,
    body_len: int | None = None,
    cloudflare_only: bool = False,
) -> str | None:
    """Return a human-readable block reason, or None if the response looks clean."""
    text = _html_text(html)
    length = body_len if body_len is not None else len(text.encode("utf-8", errors="ignore"))

    # Cloudflare edge 5xx (520-527, 530) are always served by Cloudflare — flag in any mode.
    if status_code in _CLOUDFLARE_5XX_CODES:
        return f"Cloudflare edge error (HTTP {status_code})"

    if not cloudflare_only:
        if status_code in (403, 429) and length < SHORT_BODY_THRESHOLD:
            return f"HTTP {status_code} with short response body"

        if status_code in _SHORT_BODY_5XX_CODES and length < SHORT_BODY_THRESHOLD:
            return f"HTTP {status_code} with short response body (possible WAF block)"

    if status_code == 429:
        return "Target site rate-limited (429 detected). Platform issued hard stop."

    if not text:
        return None

    patterns = _CLOUDFLARE_PATTERNS if cloudflare_only else _ANTIBOT_PATTERNS
    for pattern, reason in patterns:
        if pattern.search(text):
            return reason

    return None


def antibot_from_crawl_stats(crawl_stats: dict[str, Any] | None) -> str | None:
    if not crawl_stats:
        return None
    for attempt in crawl_stats.get("proxies_used") or []:
        if attempt.get("blocked"):
            reason = (attempt.get("reason") or "").strip()
            if reason and is_hard_waf_block_reason(reason):
                return reason
    return None


# ---------------------------------------------------------------------------
# Sync Redis (egress_proxy / mitmproxy)
# ---------------------------------------------------------------------------

def mark_interactive_exempt_sync(
    redis_client: Any,
    domain: str,
    *,
    ttl_seconds: int = 7200,
) -> None:
    """OEM login session active — egress defers WAF checks; domain locks stay in Redis."""
    if not domain:
        return
    redis_client.set(interactive_exempt_key(domain), b"1", ex=ttl_seconds)


def is_interactive_exempt_sync(redis_client: Any, domain: str) -> bool:
    host = normalize_host(domain)
    if not host:
        return False
    if redis_client.get(interactive_exempt_key(host)):
        return True
    apex = session_family_domain(host)
    if apex and apex != host and redis_client.get(interactive_exempt_key(apex)):
        return True
    return False


def clear_interactive_exempt_sync(redis_client: Any, domain: str) -> bool:
    if not domain:
        return False
    return bool(redis_client.delete(interactive_exempt_key(domain)))


def block_domain_sync(redis_client: Any, domain: str, reason: str) -> None:
    if not domain:
        return
    redis_client.set(blocked_key(domain), reason or "target-blocked")


def is_domain_blocked_sync(redis_client: Any, domain: str) -> bool:
    if not domain:
        return False
    return bool(redis_client.get(blocked_key(domain)))


def get_block_reason_sync(redis_client: Any, domain: str) -> str | None:
    if not domain:
        return None
    val = redis_client.get(blocked_key(domain))
    if not val:
        return None
    return val.decode() if isinstance(val, bytes) else str(val)


def mark_alert_sent_sync(redis_client: Any, domain: str) -> bool:
    """Return True only the first time (per block) an alert should be sent for this domain."""
    if not domain:
        return False
    return bool(redis_client.set(alert_sent_key(domain), b"1", nx=True))


def release_domain_block_sync(redis_client: Any, domain: str) -> bool:
    if not domain:
        return False
    redis_client.delete(alert_sent_key(domain))
    return bool(redis_client.delete(blocked_key(domain)))


def active_session_key(session_id: str) -> str:
    return f"{ACTIVE_SESSION_PREFIX}{session_id}"


def mark_session_active_sync(
    redis_client: Any,
    session_id: str,
    *,
    ttl_seconds: int = ACTIVE_SESSION_TTL_SECONDS,
) -> None:
    """Register a scrape as in-flight so a target block can name its session.

    Needed only for the shared crawler, whose browser is reused across sessions
    and so cannot carry a per-session request header.
    """
    if not session_id:
        return
    redis_client.set(active_session_key(session_id), b"1", ex=ttl_seconds)


def clear_session_active_sync(redis_client: Any, session_id: str) -> None:
    if not session_id:
        return
    redis_client.delete(active_session_key(session_id))


def resolve_active_session_sync(redis_client: Any) -> str | None:
    """Best-effort session attribution when the request carried no session header.

    Returns the session id only when exactly one scrape is in flight; with none or
    several the answer would be a guess, so report nothing rather than the wrong id.
    """
    try:
        keys = list(redis_client.scan_iter(match=f"{ACTIVE_SESSION_PREFIX}*", count=100))
    except Exception:
        return None
    if len(keys) != 1:
        return None
    key = keys[0]
    key = key.decode() if isinstance(key, bytes) else str(key)
    return key[len(ACTIVE_SESSION_PREFIX):] or None


def set_session_primary_domain_sync(
    redis_client: Any,
    session_id: str,
    domain: str,
    *,
    ttl_seconds: int = SESSION_PRIMARY_TTL_SECONDS,
) -> None:
    """Map a browser session to the OEM site being scraped (egress block attribution)."""
    host = normalize_host(domain)
    if not host or not session_id:
        return
    redis_client.set(session_primary_key(session_id), host, ex=ttl_seconds)


def get_session_primary_domain_sync(redis_client: Any, session_id: str) -> str | None:
    if not session_id:
        return None
    val = redis_client.get(session_primary_key(session_id))
    if not val:
        return None
    raw = val.decode() if isinstance(val, bytes) else str(val)
    return normalize_host(raw) or None


# ---------------------------------------------------------------------------
# Async Redis (orchestrator)
# ---------------------------------------------------------------------------

async def mark_interactive_exempt(
    redis_client: Any,
    domain: str,
    *,
    ttl_seconds: int = 7200,
) -> None:
    """Async twin of :func:`mark_interactive_exempt_sync`."""
    if not domain:
        return
    await redis_client.set(interactive_exempt_key(domain), b"1", ex=ttl_seconds)


async def is_interactive_exempt(redis_client: Any, domain: str) -> bool:
    host = normalize_host(domain)
    if not host:
        return False
    if await redis_client.get(interactive_exempt_key(host)):
        return True
    apex = session_family_domain(host)
    if apex and apex != host and await redis_client.get(interactive_exempt_key(apex)):
        return True
    return False


async def clear_interactive_exempt(redis_client: Any, domain: str) -> bool:
    if not domain:
        return False
    deleted = await redis_client.delete(interactive_exempt_key(domain))
    return bool(deleted)


async def block_domain(redis_client: Any, domain: str, reason: str) -> None:
    if not domain:
        return
    await redis_client.set(blocked_key(domain), reason or "target-blocked")


async def is_domain_blocked(redis_client: Any, domain: str) -> bool:
    if not domain:
        return False
    return bool(await redis_client.get(blocked_key(domain)))


async def get_block_reason(redis_client: Any, domain: str) -> str | None:
    if not domain:
        return None
    val = await redis_client.get(blocked_key(domain))
    if not val:
        return None
    return val.decode() if isinstance(val, bytes) else str(val)


async def mark_alert_sent(redis_client: Any, domain: str) -> bool:
    """Return True only the first time (per block) an alert should be sent for this domain."""
    if not domain:
        return False
    return bool(await redis_client.set(alert_sent_key(domain), b"1", nx=True))


async def release_domain_block(redis_client: Any, domain: str) -> bool:
    if not domain:
        return False
    await redis_client.delete(alert_sent_key(domain))
    deleted = await redis_client.delete(blocked_key(domain))
    return bool(deleted)


async def mark_session_active(
    redis_client: Any,
    session_id: str,
    *,
    ttl_seconds: int = ACTIVE_SESSION_TTL_SECONDS,
) -> None:
    """Async twin of :func:`mark_session_active_sync`."""
    if not session_id:
        return
    await redis_client.set(active_session_key(session_id), b"1", ex=ttl_seconds)


async def clear_session_active(redis_client: Any, session_id: str) -> None:
    if not session_id:
        return
    await redis_client.delete(active_session_key(session_id))


async def set_session_primary_domain(
    redis_client: Any,
    session_id: str,
    domain: str,
    *,
    ttl_seconds: int = SESSION_PRIMARY_TTL_SECONDS,
) -> None:
    host = normalize_host(domain)
    if not host or not session_id:
        return
    await redis_client.set(session_primary_key(session_id), host, ex=ttl_seconds)


async def get_session_primary_domain(redis_client: Any, session_id: str) -> str | None:
    if not session_id:
        return None
    val = await redis_client.get(session_primary_key(session_id))
    if not val:
        return None
    raw = val.decode() if isinstance(val, bytes) else str(val)
    return normalize_host(raw) or None
