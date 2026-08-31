from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import PlainTextResponse
import httpx

router = APIRouter(tags=["metrics"])


@router.get("/api/v1/metrics")
async def get_metrics(request: Request):
    """Proxy to orchestrator /api/v1/metrics."""
    settings = request.app.state.settings
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{settings.orchestrator_url}/api/v1/metrics",
                headers=headers,
            )
        if resp.status_code == 200:
            return PlainTextResponse(resp.text)
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")
