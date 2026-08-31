from fastapi import APIRouter, Request, HTTPException, Header
import httpx
from platform_api.services.upstream_errors import raise_upstream_http_error

router = APIRouter(prefix="/api/discover", tags=["discover"])


@router.post("")
async def start_discovery(request: Request):
    """Proxy to orchestrator POST /api/discover."""
    settings = request.app.state.settings
    body = await request.json()
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/api/discover",
                json=body,
                headers=headers,
            )
        if resp.status_code in (200, 202):
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")


@router.get("/{job_id}")
async def get_discovery_status(job_id: str, request: Request):
    """Proxy to orchestrator GET /api/discover/{job_id}."""
    settings = request.app.state.settings
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                f"{settings.orchestrator_url}/api/discover/{job_id}",
                headers=headers,
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")


@router.get("/{job_id}/results")
async def get_discovery_results(job_id: str, request: Request):
    """Proxy to orchestrator GET /api/discover/{job_id}/results."""
    settings = request.app.state.settings
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                f"{settings.orchestrator_url}/api/discover/{job_id}/results",
                headers=headers,
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")
