"""Intercepts upstream responses.

On anti-bot / rate-limit signals: convert to HTTP 531 and set domain_blocked in Redis.
Released only via admin POST /admin/locks/{domain}/release.
"""
import json
import logging
import redis
from mitmproxy.http import HTTPFlow

from shared.domain_block import (
    BLOCKED_KEY_PREFIX,
    block_domain_sync,
    detect_antibot,
    domain_blocked_payload,
    enrich_block_reason,
    is_domain_blocked_sync,
    is_hard_waf_block_reason,
    is_interactive_exempt_sync,
    mark_alert_sent_sync,
    release_domain_block_sync,
    resolve_active_session_sync,
    resolve_block_domain,
)
from shared.notifications import send_cloudflare_alert_sync

logger = logging.getLogger("egress-proxy")

# Backward-compatible alias for tests and callers.
is_domain_blocked = is_domain_blocked_sync
release_domain_block = release_domain_block_sync


def handle_target_block(
    flow: HTTPFlow,
    redis_client: redis.Redis,
    domain: str,
    reason: str,
    *,
    status_code: int | None = None,
    session_id: str | None = None,
    upstream_domain: str | None = None,
) -> None:
    stored_reason = enrich_block_reason(reason, upstream_domain or domain, domain)
    block_domain_sync(redis_client, domain, stored_reason)
    if not session_id:
        # Shared-crawler traffic carries no session header (one browser serves many
        # sessions). Fall back to the in-flight registry, which answers only when a
        # single scrape is running and so cannot name the wrong session.
        session_id = resolve_active_session_sync(redis_client)
    flow.response.status_code = 531
    flow.response.headers["x-platform-status"] = "target-blocked"
    flow.response.content = json.dumps(domain_blocked_payload(domain, stored_reason)).encode()
    logger.critical(
        "Target domain blocked domain=%s upstream_status=%s reason=%s session=%s upstream=%s",
        domain,
        status_code,
        stored_reason,
        session_id or "none",
        upstream_domain or domain,
    )
    if mark_alert_sent_sync(redis_client, domain):
        send_cloudflare_alert_sync(
            domain,
            stored_reason,
            status_code=status_code,
            session_id=session_id,
            service="egress-proxy",
        )


def handle_429(
    flow: HTTPFlow,
    redis_client: redis.Redis,
    domain: str,
    *,
    session_id: str | None = None,
) -> None:
    """Legacy entry point — 429 upstream responses."""
    handle_target_block(
        flow,
        redis_client,
        domain,
        "Target site rate-limited (429 detected). Platform issued hard stop.",
        status_code=429,
        session_id=session_id,
    )


def inspect_upstream_response(
    flow: HTTPFlow,
    redis_client: redis.Redis,
    domain: str,
    *,
    inspect_body: bool = True,
    session_id: str | None = None,
    primary_domain: str | None = None,
    referer: str | None = None,
) -> bool:
    """Detect anti-bot signals; block OEM domain and rewrite to 531 when found."""
    if not domain or flow.response is None:
        return False

    status = flow.response.status_code
    body = flow.response.content or b""
    reason = None

    if status == 429:
        reason = "Target site rate-limited (429 detected). Platform issued hard stop."
    elif inspect_body:
        reason = detect_antibot(status, body, body_len=len(body))

    if not reason or not is_hard_waf_block_reason(reason):
        return False

    from egress_proxy.config import get_settings

    allowed_domains = get_settings().get_allowed_domains()
    block_domain = resolve_block_domain(
        domain,
        primary_domain=primary_domain,
        referer=referer,
        session_id=session_id,
        redis_client=redis_client,
        allowed_domains=allowed_domains,
    )
    if not block_domain:
        return False

    interactive = is_interactive_exempt_sync(redis_client, block_domain)
    if interactive:
        return False

    handle_target_block(
        flow,
        redis_client,
        block_domain,
        reason,
        status_code=status,
        session_id=session_id,
        upstream_domain=domain,
    )
    return True
