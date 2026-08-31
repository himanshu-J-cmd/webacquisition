from fastapi import APIRouter, Request, HTTPException
import httpx
from shared.types import AuthRequest
from platform_api.models.responses import AuthResponse, ErrorResponse
from platform_api.services.upstream_errors import raise_upstream_http_error

router = APIRouter(prefix="/authenticate", tags=["authenticate"])


@router.post("", response_model=AuthResponse, responses={
    401: {"model": ErrorResponse},
    502: {"model": ErrorResponse},
})
async def authenticate(body: AuthRequest, request: Request):
    settings = request.app.state.settings
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/authenticate",
                json=body.model_dump(),
                headers=headers,
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")
