from fastapi import APIRouter, Request, HTTPException
import httpx
from shared.types import ScrapeRequest
from platform_api.models.responses import ScrapeResponse, ErrorResponse
from platform_api.services.upstream_errors import (
    raise_upstream_http_error,
    upstream_error_detail,
)

router = APIRouter(prefix="/scrape", tags=["scrape"])

# ECS browser spawn + first undetected navigation can exceed short httpx defaults.
_SESSION_CREATE_TIMEOUT_S = 180.0
_SESSION_DELETE_TIMEOUT_S = 120.0
_SESSION_PURGE_TIMEOUT_S = 180.0
_SESSION_POOL_TIMEOUT_S = 15.0
_SCRAPE_UPSTREAM_BUFFER_S = 90.0
_SCRAPE_UPSTREAM_MIN_S = 180.0


def _upstream_headers(request: Request) -> dict:
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]
    if "x-api-key" in request.headers:
        headers["X-API-Key"] = request.headers["x-api-key"]
    return headers


def _scrape_upstream_timeout_seconds(timeout_ms: int) -> float:
    """Platform-api must outlive orchestrator page_timeout plus browser startup."""
    return max(timeout_ms / 1000 + _SCRAPE_UPSTREAM_BUFFER_S, _SCRAPE_UPSTREAM_MIN_S)


def _raise_upstream_transport_error(exc: Exception) -> None:
    if isinstance(exc, httpx.TimeoutException):
        raise HTTPException(status_code=504, detail="Orchestrator timeout") from exc
    if isinstance(exc, httpx.ConnectError):
        raise HTTPException(status_code=503, detail="Orchestrator unreachable") from exc
    raise exc


@router.post("/sessions")
async def create_session(request: Request):
    """Proxy to orchestrator POST /scrape/sessions."""
    settings = request.app.state.settings
    body = await request.json()
    try:
        async with httpx.AsyncClient(timeout=_SESSION_CREATE_TIMEOUT_S) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/scrape/sessions",
                json=body,
                headers=_upstream_headers(request),
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except (httpx.TimeoutException, httpx.ConnectError) as exc:
        _raise_upstream_transport_error(exc)


@router.post("/sessions/{session_id}/authenticated")
async def mark_session_authenticated(session_id: str, request: Request):
    """Proxy to orchestrator POST /scrape/sessions/{session_id}/authenticated."""
    settings = request.app.state.settings
    try:
        async with httpx.AsyncClient(timeout=_SESSION_POOL_TIMEOUT_S) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/scrape/sessions/{session_id}/authenticated",
                headers=_upstream_headers(request),
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except (httpx.TimeoutException, httpx.ConnectError) as exc:
        _raise_upstream_transport_error(exc)


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str, request: Request):
    """Proxy to orchestrator DELETE /scrape/sessions/{session_id}."""
    settings = request.app.state.settings
    try:
        async with httpx.AsyncClient(timeout=_SESSION_DELETE_TIMEOUT_S) as client:
            resp = await client.delete(
                f"{settings.orchestrator_url}/scrape/sessions/{session_id}",
                headers=_upstream_headers(request),
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except (httpx.TimeoutException, httpx.ConnectError) as exc:
        _raise_upstream_transport_error(exc)


@router.get("/sessions/pool")
async def browser_pool_status(request: Request):
    """Proxy to orchestrator GET /scrape/sessions/pool."""
    settings = request.app.state.settings
    try:
        async with httpx.AsyncClient(timeout=_SESSION_POOL_TIMEOUT_S) as client:
            resp = await client.get(
                f"{settings.orchestrator_url}/scrape/sessions/pool",
                headers=_upstream_headers(request),
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except (httpx.TimeoutException, httpx.ConnectError) as exc:
        _raise_upstream_transport_error(exc)


@router.delete("/sessions")
async def purge_browser_sessions(request: Request):
    """Proxy to orchestrator DELETE /scrape/sessions (purge all pool slots)."""
    settings = request.app.state.settings
    try:
        async with httpx.AsyncClient(timeout=_SESSION_PURGE_TIMEOUT_S) as client:
            resp = await client.delete(
                f"{settings.orchestrator_url}/scrape/sessions",
                headers=_upstream_headers(request),
            )
        if resp.status_code == 200:
            return resp.json()
        raise_upstream_http_error(resp)
    except (httpx.TimeoutException, httpx.ConnectError) as exc:
        _raise_upstream_transport_error(exc)


def _scrape_upstream_payload(raw_body: dict, body: ScrapeRequest) -> dict:
    """Forward validated scrape body; never drop cache_context from the client."""
    payload = body.model_dump(by_alias=True, mode="json")
    raw_ctx = raw_body.get("cache_context")
    if isinstance(raw_ctx, dict) and raw_ctx:
        payload["cache_context"] = raw_ctx
    return payload


@router.post("", response_model=ScrapeResponse, responses={
    401: {"model": ErrorResponse},
    430: {"model": ErrorResponse},
    531: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
})
async def scrape(request: Request):
    settings = request.app.state.settings
    headers = _upstream_headers(request)
    raw_body = await request.json()
    body = ScrapeRequest.model_validate(raw_body)
    try:
        upstream_timeout = _scrape_upstream_timeout_seconds(body.timeout_ms)
        async with httpx.AsyncClient(timeout=upstream_timeout) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/scrape",
                json=_scrape_upstream_payload(raw_body, body),
                headers=headers,
            )
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code == 429:
            fwd_headers = {}
            retry_after = resp.headers.get("Retry-After")
            if retry_after:
                fwd_headers["Retry-After"] = retry_after
            raise HTTPException(
                status_code=429,
                detail=upstream_error_detail(resp),
                headers=fwd_headers or None,
            )
        raise_upstream_http_error(resp)
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Orchestrator timeout")
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")
