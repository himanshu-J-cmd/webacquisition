from fastapi import APIRouter, Request, HTTPException, Header
import httpx
from platform_api.services.upstream_errors import raise_upstream_http_error

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/token")
async def create_token(request: Request):
    """Proxy to orchestrator /auth/token."""
    settings = request.app.state.settings
    body = await request.json()
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/auth/token",
                json=body,
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")


@router.post("/refresh")
async def refresh_token(request: Request):
    """Proxy to orchestrator /auth/refresh."""
    settings = request.app.state.settings
    body = await request.json()
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/auth/refresh",
                json=body,
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")


@router.post("/revoke")
async def revoke_token(
    request: Request,
    authorization: str = Header(None),
):
    """Proxy to orchestrator /auth/revoke."""
    settings = request.app.state.settings
    headers = {}
    if authorization:
        headers["Authorization"] = authorization
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/auth/revoke",
                headers=headers,
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")
