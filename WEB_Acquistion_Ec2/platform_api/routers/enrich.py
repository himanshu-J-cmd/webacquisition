from fastapi import APIRouter, Request, HTTPException
import httpx
from shared.types import EnrichRequest, EnrichResponse
from platform_api.models.responses import ErrorResponse
from platform_api.services.upstream_errors import raise_upstream_http_error

router = APIRouter(prefix="/enrich", tags=["enrich"])


@router.post("", response_model=EnrichResponse, responses={
    401: {"model": ErrorResponse},
    430: {"model": ErrorResponse},
    502: {"model": ErrorResponse},
})
async def enrich(body: EnrichRequest, request: Request):
    settings = request.app.state.settings
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/enrich",
                json=body.model_dump(),
                headers=headers,
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")
