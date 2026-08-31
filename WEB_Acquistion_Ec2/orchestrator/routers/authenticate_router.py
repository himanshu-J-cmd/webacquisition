from fastapi import APIRouter, Request, Depends, HTTPException
from shared.types import AuthRequest
from shared.exceptions import AuthRefreshError
from orchestrator.enterprise import Permission
from orchestrator.dependencies import require_permission
from orchestrator.services.acquisition_window_guard import enforce_acquisition_window_open
from orchestrator.services.scrape_identity import (
    bind_scrape_identity,
    oem_username_from_credentials,
    owner_fields,
    resolve_owner_via_store,
)

router = APIRouter(prefix="/authenticate", tags=["authenticate"])


@router.post("")
async def authenticate(
    body: AuthRequest,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
) -> dict:
    ctx = request.app.state
    oem_username = oem_username_from_credentials(body.credentials)
    site_url = body.site if "://" in body.site else f"https://{body.site}"
    domain, oem_username = resolve_owner_via_store(
        getattr(ctx, "browser_session_store", None),
        url=site_url,
        username=oem_username,
    )
    bind_scrape_identity(request, domain, oem_username)
    owner = owner_fields(domain, oem_username)
    enforce_acquisition_window_open(ctx.settings, domain)
    user_payload, _ = current_user
    token_svc = ctx.token_refresh

    ssrf_allowed, ssrf_reason = await ctx.network_guard.is_url_allowed(body.site)
    if not ssrf_allowed:
        await ctx.audit_logger.log_policy_decision("authenticate", body.site, "ssrf_blocked", ssrf_reason, "network_guard")
        raise HTTPException(status_code=403, detail=ssrf_reason)

    policy_decision = await ctx.policy_engine.check_url_policy(body.site)
    if not policy_decision.allowed:
        await ctx.audit_logger.log_policy_decision("authenticate", body.site, "blocked", policy_decision.reason, policy_decision.allowed_by)
        raise HTTPException(status_code=403, detail=policy_decision.reason)

    # Check if already have a valid token
    existing = await token_svc.get_token(body.site)
    if existing:
        return {"status": "ok", "site": body.site, "message": "Using cached token", **owner}

    # Attempt authentication via Browser Service
    import httpx
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"{ctx.settings.browser_service_url}/authenticate",
                json={"site": body.site, "credentials": body.credentials},
            )
            resp.raise_for_status()
            data = resp.json()
            token = data.get("token", "authenticated")
            await token_svc.store_token(body.site, token)
            token_svc.reset_failures(body.site)
            await ctx.audit_logger.log_user_action(
                action="authenticate_site",
                user_id=user_payload.user_id,
                username=user_payload.username,
                resource=body.site,
                details={"credential_keys": sorted(body.credentials.keys())},
            )
            return {
                "status": "ok",
                "site": body.site,
                "message": "Authentication successful",
                **owner,
            }
    except httpx.HTTPStatusError as exc:
        raise AuthRefreshError(body.site)
    except Exception as exc:
        raise AuthRefreshError(body.site)
