from fastapi import APIRouter, Request, HTTPException, Header
import httpx
from platform_api.services.upstream_errors import raise_upstream_http_error

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("/logs")
async def get_audit_logs(
    request: Request,
    authorization: str = Header(None),
):
    """Proxy to orchestrator /api/v1/audit/logs."""
    settings = request.app.state.settings
    headers = {}
    if authorization:
        headers["Authorization"] = authorization

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{settings.orchestrator_url}/api/v1/audit/logs",
                headers=headers,
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")


@router.get("/verify")
async def verify_audit_chain(
    request: Request,
    authorization: str = Header(None),
):
    """Proxy to orchestrator /api/v1/audit/verify."""
    settings = request.app.state.settings
    headers = {}
    if authorization:
        headers["Authorization"] = authorization

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{settings.orchestrator_url}/api/v1/audit/verify",
                headers=headers,
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")
