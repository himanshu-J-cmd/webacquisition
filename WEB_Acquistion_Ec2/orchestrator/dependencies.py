from fastapi import Request, Depends, HTTPException, Header
from typing import Optional
from orchestrator.firecrawl_client import FirecrawlClient
from orchestrator.cache.l1_cache import L1Cache
from orchestrator.cache.l2_cache import L2Cache
from orchestrator.services.domain_lock import DomainLockService
from orchestrator.services.job_store import JobStore
from orchestrator.enterprise import Permission
from orchestrator.enterprise.auth_engine import TokenPayload


def get_firecrawl(request: Request) -> FirecrawlClient:
    return request.app.state.firecrawl


def get_l1(request: Request) -> L1Cache:
    return request.app.state.l1_cache


def get_l2(request: Request) -> L2Cache:
    return request.app.state.l2_cache


async def get_current_user(
    authorization: str = Header(None),
    request: Request = None,
) -> tuple[TokenPayload, str]:
    """Extract and validate JWT from Authorization header. Returns (payload, token_string)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")

    token = authorization.removeprefix("Bearer ")
    ctx = request.app.state

    try:
        payload = await ctx.auth_engine.verify_token(token)
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Invalid or expired token: {str(e)}")

    return payload, token


def require_permission(permission: Permission):
    """Dependency factory that checks for a specific permission."""
    async def checker(
        user_data: tuple = Depends(get_current_user),
        request: Request = None,
    ) -> tuple:
        payload, token = user_data
        ctx = request.app.state
        has = await ctx.auth_engine.has_permission(token, permission)
        if not has:
            raise HTTPException(
                status_code=403,
                detail=f"Insufficient permissions. Required: {permission.value}"
            )
        return payload, token

    return checker
