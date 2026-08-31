from fastapi import APIRouter, Depends, Request, HTTPException
from platform_api.dependencies import require_admin
from platform_api.models.responses import AdminKeyResponse, AdminUsageResponse, ErrorResponse

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/keys", response_model=AdminKeyResponse, dependencies=[Depends(require_admin)])
async def create_key(request: Request, quota: int | None = None):
    key_store = request.app.state.key_store
    settings = request.app.state.settings
    q = quota if quota is not None else settings.default_quota
    api_key = await key_store.create(quota=q)
    return AdminKeyResponse(api_key=api_key, quota=q)


@router.delete("/keys/{api_key}", status_code=204, dependencies=[Depends(require_admin)])
async def revoke_key(api_key: str, request: Request):
    key_store = request.app.state.key_store
    deleted = await key_store.revoke(api_key)
    if not deleted:
        raise HTTPException(status_code=404, detail="Key not found")


@router.get("/keys/{api_key}/usage", response_model=AdminUsageResponse, dependencies=[Depends(require_admin)])
async def key_usage(api_key: str, request: Request):
    key_store = request.app.state.key_store
    data = await key_store.get_quota(api_key)
    if not data:
        raise HTTPException(status_code=404, detail="Key not found")
    quota = data["quota"]
    used = data["used"]
    return AdminUsageResponse(api_key=api_key, used=used, limit=quota, remaining=max(0, quota - used))


@router.post("/locks/{domain}/release", status_code=204, dependencies=[Depends(require_admin)])
async def release_lock(domain: str, request: Request):
    settings = request.app.state.settings
    import httpx
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.delete(f"{settings.orchestrator_url}/admin/locks/{domain}", headers=headers)
    if resp.status_code not in (200, 204):
        raise HTTPException(status_code=resp.status_code, detail="Failed to release lock")
