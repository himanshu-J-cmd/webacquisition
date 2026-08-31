from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import StreamingResponse
import httpx
from shared.types import CrawlRequest
from platform_api.models.responses import CrawlStartResponse, CrawlStatusResponse, ErrorResponse
from platform_api.services.upstream_errors import raise_upstream_http_error

router = APIRouter(prefix="/crawl", tags=["crawl"])


async def _stream_response(resp: httpx.Response, client: httpx.AsyncClient):
    """Yield upstream bytes and close the response/client when the stream ends."""
    try:
        async for chunk in resp.aiter_bytes():
            yield chunk
    finally:
        await resp.aclose()
        await client.aclose()


async def _open_stream_from_orchestrator(settings, body: CrawlRequest, headers: dict) -> StreamingResponse:
    """Open and validate the upstream stream before returning a public response."""
    client = httpx.AsyncClient(timeout=None)
    try:
        request = client.build_request(
            "POST",
            f"{settings.orchestrator_url}/crawl",
            json=body.model_dump(),
            headers=headers,
        )
        resp = await client.send(request, stream=True)
    except httpx.ConnectError:
        await client.aclose()
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")
    except Exception:
        await client.aclose()
        raise

    content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
    if resp.status_code != 200 or content_type != "application/x-ndjson":
        body_text = (await resp.aread()).decode(errors="replace")
        await resp.aclose()
        await client.aclose()
        raise HTTPException(status_code=resp.status_code, detail=body_text)

    return StreamingResponse(
        _stream_response(resp, client),
        status_code=200,
        media_type="application/x-ndjson",
    )


@router.post("", status_code=202, responses={
    401: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    430: {"model": ErrorResponse},
})
async def start_crawl(body: CrawlRequest, request: Request):
    settings = request.app.state.settings
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]
    try:
        # For streaming requests, open the upstream stream before sending headers.
        if body.stream:
            return await _open_stream_from_orchestrator(settings, body, headers)

        # For non-streaming requests, use regular post with timeout
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/crawl",
                json=body.model_dump(),
                headers=headers,
            )

        if resp.status_code in (200, 202):
            return resp.json()

        raise_upstream_http_error(resp)
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")


@router.get("/{job_id}", response_model=CrawlStatusResponse)
async def get_crawl_status(job_id: str, request: Request):
    settings = request.app.state.settings
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(f"{settings.orchestrator_url}/crawl/{job_id}", headers=headers)
    if resp.status_code == 200:
        return resp.json()
    raise_upstream_http_error(resp)


@router.delete("/{job_id}", status_code=204)
async def cancel_crawl(job_id: str, request: Request):
    settings = request.app.state.settings
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.delete(f"{settings.orchestrator_url}/crawl/{job_id}", headers=headers)
    if resp.status_code not in (200, 204):
        raise_upstream_http_error(resp)
