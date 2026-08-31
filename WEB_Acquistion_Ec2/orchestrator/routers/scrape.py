import httpx
import hashlib
import logging
import time
import uuid
from urllib.parse import urlparse
from pydantic import BaseModel, Field
from fastapi import APIRouter, Request, HTTPException, Depends
from shared.types import ScrapeRequest, ExtractedDocument, ActionType, CacheMode
from shared.exceptions import (
    PlatformError,
    BrowserPoolFullError,
    FirecrawlUnavailableError,
    SessionAlreadyActiveError,
    TargetBlockedError,
)
from orchestrator.services.acquisition_window_guard import enforce_acquisition_window_open
from orchestrator.services.scrape_identity import (
    bind_scrape_identity,
    log_extra,
    owner_fields,
    resolve_owner_via_store,
    resolve_scrape_owner,
)
from shared.domain_block import (
    apex_domains_from_allowlist,
    clear_interactive_exempt,
    clear_session_active,
    get_block_reason,
    is_domain_blocked,
    mark_alert_sent,
    mark_interactive_exempt,
    mark_session_active,
    session_domain_aliases,
)
from shared.notifications import send_cloudflare_alert
from shared.status_codes import PlatformStatus
from orchestrator.cache.cache_policy import CachePolicy
from orchestrator.services.status_mapper import map_upstream_error
from orchestrator.enterprise import Permission
from orchestrator.enterprise.storage_security import StorageSecurity
from orchestrator.dependencies import require_permission
from orchestrator.browser_actions import scrape_request_needs_antibot_browser
from shared.cache_keys import l1_key, resolve_cache_context, action_hash

router = APIRouter(prefix="/scrape", tags=["scrape"])
logger = logging.getLogger(__name__)


def _apex_domains(settings) -> frozenset[str]:
    return apex_domains_from_allowlist(getattr(settings, "allowed_domains", None) or [])


async def _clear_interactive_family(redis, host: str | None, settings) -> None:
    if not host:
        return
    for alias in session_domain_aliases(host, apex_domains=_apex_domains(settings)):
        await clear_interactive_exempt(redis, alias)


class SessionCreateRequest(BaseModel):
    url: str = Field(..., min_length=1, description="Target site URL; domain is used as the owner key")
    username: str = Field(..., min_length=1, description="OEM login username; one live session per domain+username")
    browser_mode: str = "default"
    enable_stealth: bool = False
    headless: bool | None = None


@router.post("/sessions")
async def create_session(
    body: SessionCreateRequest,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
) -> dict:
    """Allocate a session_id for multi-call scrape flows (login, CAPTCHA, etc.).

    Reserves a pool slot and registers the session; Chrome starts lazily on the
    first POST /scrape with this session_id (via _ensure_session_crawler).

    Only one live session is allowed per target domain + OEM username. A second
    create returns 409 until the existing session is deleted.
    """
    del current_user
    store = request.app.state.browser_session_store
    domain, user = store.normalize_owner(body.url, body.username)
    bind_scrape_identity(request, domain, user)
    enforce_acquisition_window_open(request.app.state.settings, domain)
    if not domain or not user:
        raise HTTPException(
            status_code=400,
            detail="url must include a host and username must be non-empty",
        )
    session_id = str(uuid.uuid4())
    try:
        await store.claim_owner(session_id, url=body.url, username=body.username)
    except SessionAlreadyActiveError:
        raise
    try:
        await request.app.state.crawl4ai.reserve_browser_session(
            session_id,
            browser_mode=body.browser_mode,
            enable_stealth=body.enable_stealth,
            headless=body.headless,
        )
    except BrowserPoolFullError:
        await store.release_owner(session_id, url=body.url, username=body.username)
        raise
    try:
        logger.info(
            "reserved browser session %s mode=%s headless=%s owner=%s@%s (lazy spawn on first scrape)",
            session_id,
            body.browser_mode,
            body.headless,
            user,
            domain,
            extra=log_extra(domain, user, session_id=session_id, status="reserved"),
        )
        await store.create(
            session_id,
            browser_mode=body.browser_mode,
            enable_stealth=body.enable_stealth,
            headless=body.headless,
            url=body.url,
            username=body.username,
        )
        logger.info(
            "browser session registered %s",
            session_id,
            extra=log_extra(domain, user, session_id=session_id, status="ok", code=200),
        )
        return {"session_id": session_id, "domain": domain, "username": user}
    except Exception:
        logger.exception("browser session reserve failed %s", session_id)
        await request.app.state.crawl4ai.release_browser_session(session_id)
        await store.delete(session_id)
        await store.release_owner(session_id, url=body.url, username=body.username)
        raise


@router.get("/sessions/pool")
async def browser_pool_status(
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
) -> dict:
    """Report in-memory browser pool usage for this orchestrator instance."""
    del current_user
    status = request.app.state.crawl4ai.browser_pool_status()
    return {"status": "ok", **status}


@router.delete("/sessions")
async def purge_browser_sessions(
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
) -> dict:
    """Release all in-memory browser sessions (frees pool slots on this instance)."""
    del current_user
    released = await request.app.state.crawl4ai.purge_browser_sessions()
    await request.app.state.browser_session_store.purge_all()
    return {"status": "ok", "released": released, "count": len(released)}


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: str,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
) -> dict:
    del current_user
    record = await request.app.state.browser_session_store.get(session_id)
    browser_mode = record.browser_mode if record else "default"
    owner = owner_fields(
        record.domain if record else None,
        record.username if record else None,
    )
    if owner:
        bind_scrape_identity(request, owner.get("domain"), owner.get("username"))
    if record:
        await _clear_interactive_family(
            request.app.state.redis,
            urlparse(record.last_url or record.url or "").netloc or record.domain,
            request.app.state.settings,
        )
    await request.app.state.crawl4ai.release_browser_session(session_id)
    await request.app.state.browser_session_store.delete(session_id)
    return {"status": "ok", "session_id": session_id, **owner}


@router.post("/sessions/{session_id}/authenticated")
async def mark_session_authenticated(
    session_id: str,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
) -> dict:
    """Mark OEM login complete — re-enable full anti-bot detection for this session."""
    del current_user
    record = await request.app.state.browser_session_store.mark_authenticated(session_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Browser session '{session_id}' not found")
    owner = owner_fields(record.domain, record.username)
    bind_scrape_identity(request, record.domain, record.username)
    await _clear_interactive_family(
        request.app.state.redis,
        urlparse(record.last_url or record.url or "").netloc or record.domain,
        request.app.state.settings,
    )
    logger.info(
        "browser session authenticated %s",
        session_id,
        extra=log_extra(record.domain, record.username, session_id=session_id, status="ok"),
    )
    return {"status": "ok", "session_id": session_id, "authenticated": True, **owner}


@router.post("")
async def scrape(
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
) -> dict:
    raw_body = await request.json()
    body = ScrapeRequest.model_validate(raw_body)
    ctx = request.app.state
    user_payload, _ = current_user
    policy = CachePolicy(body.cache_mode)
    params = {"formats": body.formats, "schema": body.schema_}
    actions = [a.model_dump() for a in body.actions]
    cache_context = resolve_cache_context(raw_body, parsed_context=body.cache_context)

    session_record = None
    if body.session_id:
        session_record = await ctx.browser_session_store.get(body.session_id)
    url_host = urlparse(body.url).netloc
    if session_record:
        domain, oem_username = resolve_scrape_owner(
            url=body.url,
            username=body.username,
            session_domain=session_record.domain,
            session_username=session_record.username,
        )
    else:
        # Sessionless: same family-apex owner as session create (www/am share).
        domain, oem_username = resolve_owner_via_store(
            ctx.browser_session_store,
            url=body.url,
            username=body.username,
        )
    bind_scrape_identity(request, domain, oem_username)
    owner = owner_fields(domain, oem_username)

    if not oem_username:
        raise HTTPException(
            status_code=400,
            detail="username is required for scrape requests (pass username in request body or use an authenticated session)",
        )

    # Gate all scrapes (session + stateless). Session create already gates separately;
    # DELETE /sessions* and mark-authenticated stay ungated for cleanup.
    enforce_acquisition_window_open(ctx.settings, domain or url_host)

    login_phase = False
    if body.session_id:
        login_phase = session_record is not None and not session_record.authenticated
    body = body.model_copy(update={"login_phase": login_phase})
    if any(action.type == ActionType.js_eval for action in body.actions):
        if "system:admin" not in user_payload.permissions:
            raise HTTPException(status_code=403, detail="js_eval actions require system:admin permission")

    ssrf_allowed, ssrf_reason = await ctx.network_guard.is_url_allowed(body.url)
    if not ssrf_allowed:
        await ctx.audit_logger.log_policy_decision("scrape", body.url, "ssrf_blocked", ssrf_reason, "network_guard")
        raise HTTPException(status_code=403, detail=ssrf_reason)

    policy_decision = await ctx.policy_engine.check_url_policy(body.url)
    if not policy_decision.allowed:
        await ctx.audit_logger.log_policy_decision("scrape", body.url, "blocked", policy_decision.reason, policy_decision.allowed_by)
        raise HTTPException(status_code=403, detail=policy_decision.reason)

    if url_host and await is_domain_blocked(ctx.redis, url_host):
        if not login_phase:
            reason = await get_block_reason(ctx.redis, url_host) or "target-blocked (reason not recorded)"
            # Email once per block incident (dedup shared with detection-time alerts).
            if await mark_alert_sent(ctx.redis, url_host):
                await send_cloudflare_alert(
                    url_host,
                    reason,
                    status_code=int(PlatformStatus.TARGET_BLOCKED),
                    session_id=body.session_id,
                    service="orchestrator-scrape",
                )
            logger.warning(
                "scrape_blocked domain=%s username=%s reason=%s",
                domain or url_host,
                oem_username,
                reason,
                extra=log_extra(domain or url_host, oem_username, session_id=body.session_id, code=531, status="error"),
            )
            raise TargetBlockedError(reason, domain=domain or url_host, block_reason=reason)

    # Live session + actions must run in the browser (SPA clicks/nav). Returning an
    # L1 HIT would skip mutation and desync the tab — still WRITE after the live scrape.
    live_session_actions = bool(body.session_id and body.actions and body.skip_navigation)

    # L1 lookup (path/vehicle identity via cache_context when provided)
    if policy.use_l1:
        cached = await ctx.l1_cache.get(
            body.url, params, actions, cache_context=cache_context
        )
        if cached and live_session_actions:
            logger.info(
                "L1 cache HIT ignored (live session write-through) mode=%s context=%s",
                body.cache_mode,
                cache_context,
                extra=log_extra(domain, oem_username, session_id=body.session_id),
            )
        elif cached:
            logger.info(
                "L1 cache HIT mode=%s context=%s domain=%s username=%s",
                body.cache_mode,
                cache_context,
                domain,
                oem_username,
                extra=log_extra(domain, oem_username, session_id=body.session_id, code=200, status="ok"),
            )
            return {"status": "ok", "document": cached.model_dump(), **owner}
        else:
            logger.info(
                "L1 cache MISS mode=%s context=%s",
                body.cache_mode,
                cache_context,
                extra=log_extra(domain, oem_username, session_id=body.session_id),
            )
    elif body.cache_mode == CacheMode.write_only:
        logger.info(
            "L1 write_only (no read) context=%s",
            cache_context,
            extra=log_extra(domain, oem_username, session_id=body.session_id),
        )

    if policy.cache_only:
        await ctx.l1_cache.require(
            body.url, params, actions, cache_context=cache_context
        )

    if body.session_id:
        acq_config = ctx.browser_session_store.acquisition_config_from_request(body, ctx.settings)
        await ctx.browser_session_store.enforce_break_if_due(body.session_id, acq_config)
        if login_phase and url_host:
            for alias in session_domain_aliases(url_host, apex_domains=_apex_domains(ctx.settings)):
                await mark_interactive_exempt(
                    ctx.redis,
                    alias,
                    ttl_seconds=ctx.settings.scrape_session_ttl_seconds,
                )

    page_started = time.monotonic()
    # Let the egress proxy name this session in a target-block alert even when the
    # traffic carries no session header (shared crawler / browser-service render).
    if session_id:
        await mark_session_active(ctx.redis, body.session_id)
        if url_host:
            family_domain = session_family_domain(url_host, apex_domains=_apex_domains(ctx.settings)) or url_host
            await set_session_primary_domain(ctx.redis, body.session_id, family_domain)
    try:
        if body.session_id and body.skip_navigation:
            if not await ctx.browser_session_store.exists(body.session_id):
                raise HTTPException(
                    status_code=410,
                    detail=f"Browser session '{body.session_id}' not found or expired in registry",
                )
            record = session_record or await ctx.browser_session_store.get(body.session_id)
            browser_mode = (record.browser_mode if record else None) or body.browser_mode
            try:
                await ctx.crawl4ai.assert_skip_navigation_ready(body.session_id, browser_mode)
            except FirecrawlUnavailableError as exc:
                raise HTTPException(status_code=410, detail=exc.detail)

        if body.session_id:
            await ctx.browser_session_store.touch(body.session_id, url=body.url, active=True)

        # Route: browser actions needed?
        try:
            if body.actions:
                doc = await _scrape_with_browser(body, ctx)
            else:
                doc = await ctx.crawl4ai.scrape(body)
        except PlatformError:
            raise
        except Exception as exc:
            raise map_upstream_error(exc, url_host or domain)

        doc_dict = doc.model_dump()
        scrubbed_doc, pii_counts, gdpr_flag = ctx.pii_scrubber.scrub_dict(doc_dict)
        if gdpr_flag:
            await ctx.audit_logger.log_pii_detection("scrape", pii_counts, "redacted", gdpr_flag)
            await ctx.observability.metrics.record_pii_detection(sum(pii_counts.values()))

        manifest_hash = StorageSecurity.compute_manifest_hash(scrubbed_doc)
        scrubbed = ExtractedDocument.model_validate(scrubbed_doc)

        await ctx.audit_logger.log_user_action(
            action="scrape",
            user_id=user_payload.user_id,
            username=user_payload.username,
            resource=body.url,
            details={
                "manifest_hash": manifest_hash,
                "pii_detection_count": sum(pii_counts.values()),
                "url_hash": hashlib.sha256(body.url.encode()).hexdigest(),
                "oem_domain": domain,
                "oem_username": oem_username,
            },
        )

        if policy.write_l1:
            l1_storage_key = l1_key(
                body.url,
                params,
                action_hash(actions) if actions else "",
                cache_context=cache_context,
            )
            await ctx.l1_cache.set(
                body.url,
                params,
                actions,
                scrubbed,
                ttl=body.cache_ttl_seconds,
                cache_context=cache_context,
            )
            logger.info(
                "L1 cache SET mode=%s key=%s context=%s",
                body.cache_mode,
                l1_storage_key,
                cache_context,
                extra=log_extra(domain, oem_username, session_id=body.session_id),
            )

        if body.session_id:
            await ctx.browser_session_store.touch(body.session_id, url=body.url, active=True)

        logger.info(
            "scrape_ok domain=%s username=%s session_id=%s",
            domain,
            oem_username,
            body.session_id,
            extra=log_extra(domain, oem_username, session_id=body.session_id, code=200, status="ok"),
        )
        return {"status": "ok", "document": scrubbed.model_dump(), **owner}
    finally:
        if body.session_id:
            await ctx.browser_session_store.record_active(
                body.session_id, time.monotonic() - page_started
            )
            await clear_session_active(ctx.redis, body.session_id)


async def _scrape_with_browser(body: ScrapeRequest, ctx) -> ExtractedDocument:
    # Anti-bot modes must use Crawl4AI — browser-service is headless stock Playwright.
    if scrape_request_needs_antibot_browser(body):
        return await ctx.crawl4ai.scrape_with_actions(body)

    cfg = ctx.settings
    async with httpx.AsyncClient(timeout=body.timeout_ms / 1000 + 10) as client:
        resp = await client.post(
            f"{cfg.browser_service_url}/render",
            json={
                "url": body.url,
                "actions": [a.model_dump() for a in body.actions],
                "timeout_ms": body.timeout_ms,
                "browser_mode": body.browser_mode,
                "headless": body.headless,
                "enable_stealth": body.enable_stealth,
                "acq_session_id": body.session_id,
            },
        )
        resp.raise_for_status()
        rendered_html = resp.json()["html"]

    # Pass pre-rendered HTML to pluggable converter (no fetch)
    converted = await ctx.html_converter.convert(
        rendered_html,
        body.formats,
        body.schema_,
    )

    return ExtractedDocument(
        markdown=converted.get("markdown"),
        html=converted.get("html"),
        json_data=converted.get("json_data"),
        source_url=body.url,
        fetched_at="",
        cached=False,
        cache_tier=None,
    )
