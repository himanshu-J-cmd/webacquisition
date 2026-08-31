# Blocker 1: Public API JWT Routing

**Effort:** 2-3 days  
**Complexity:** Medium  
**Risk:** Low (additive change, no breaking changes to v2.0 API key flow)  
**Priority:** CRITICAL (required for v2.2 production)

---

## Problem Statement

The v2.2 JWT authentication endpoints (`/auth/token`, `/auth/refresh`, `/auth/revoke`, `/api/v1/audit/*`, `/api/v1/metrics`) are mounted only on **orchestrator:8001** (internal service, not exposed to external clients).

External clients hit **platform-api:8000** (the public gateway), which:
1. Validates X-API-Key header (v2.0 legacy API key model)
2. Proxies to orchestrator via httpx (see `platform_api/routers/crawl.py` line 39)
3. **Does NOT forward Authorization headers** from the client
4. **Does NOT route JWT endpoints** at all (no `/auth`, `/api/v1/*` routes in platform_api)

**Current Request Flow:**
```
Client: curl -H "X-API-Key: sk_..." -H "Authorization: Bearer ..." http://localhost:8000/crawl
         ↓
platform_api (port 8000):
  - AuthMiddleware validates X-API-Key
  - Proxies to orchestrator/crawl
  - Does NOT forward Authorization header
  ↓
orchestrator (port 8001):
  - JWT middleware requires Authorization header
  - NOT FOUND: Authorization header missing
  - Returns 401 Unauthorized
```

**Result:** 
- JWT auth only works when hitting orchestrator directly (8001)
- Platform-api routes (8000) cannot use JWT
- External clients cannot authenticate with JWT through the public gateway

---

## Solution

### Phase 1: New platform_api Routes for v2.2 Auth (1 day)

Create **`platform_api/routers/auth_v22.py`** with these endpoints (proxy to orchestrator):

```python
from fastapi import APIRouter, Request, HTTPException
import httpx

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
        raise HTTPException(status_code=resp.status_code, detail=resp.json())
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")

@router.post("/refresh")
async def refresh_token(request: Request):
    """Proxy to orchestrator /auth/refresh."""
    settings = request.app.state.settings
    body = await request.json()
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            f"{settings.orchestrator_url}/auth/refresh",
            json=body,
        )
    if resp.status_code == 200:
        return resp.json()
    raise HTTPException(status_code=resp.status_code, detail=resp.json())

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
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            f"{settings.orchestrator_url}/auth/revoke",
            headers=headers,
        )
    if resp.status_code == 200:
        return resp.json()
    raise HTTPException(status_code=resp.status_code, detail=resp.json())
```

**Mount in `platform_api/main.py`:**
```python
from platform_api.routers import scrape, crawl, authenticate, enrich, admin, auth_v22

# Line ~95:
app.include_router(auth_v22.router)
```

**Update SKIP_PATHS in `platform_api/middleware/auth.py`:**
```python
SKIP_PATHS = {"/health", "/docs", "/openapi.json", "/redoc", "/auth"}
```
(Skip X-API-Key validation for `/auth/*` routes since they don't need platform-api auth)

---

### Phase 2: Forward Authorization Headers in Existing Proxies (1 day)

Modify **all existing platform_api routers** to forward the Authorization header if present. 

**Pattern for each router:**

In `platform_api/routers/crawl.py`, `platform_api/routers/discover.py`, etc.:

```python
async def start_crawl(body: CrawlRequest, request: Request):
    settings = request.app.state.settings
    
    # Build headers: forward Authorization if present
    headers = {}
    if "authorization" in request.headers:
        headers["Authorization"] = request.headers["authorization"]
    
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/crawl",
                json=body.model_dump(),
                headers=headers,  # Pass-through Authorization
            )
        # ... rest of logic
```

**Files to update:**
- `platform_api/routers/crawl.py` (3 endpoints: POST, GET, DELETE)
- `platform_api/routers/discover.py` (3 endpoints if it exists)
- Any other routers that proxy to orchestrator

**Action items:**
```
crawl.py:39     - Add headers dict with Authorization pass-through
discover.py:xxx - Same pattern
[other routers] - Same pattern
```

---

### Phase 3: Add Audit & Metrics Routers (0.5 days)

Create **`platform_api/routers/audit_v22.py`** and **`platform_api/routers/metrics_v22.py`**:

```python
# audit_v22.py
from fastapi import APIRouter, Request, Header
import httpx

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
    
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(
            f"{settings.orchestrator_url}/api/v1/audit/logs",
            headers=headers,
        )
    if resp.status_code == 200:
        return resp.json()
    raise HTTPException(status_code=resp.status_code, detail=resp.json())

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
    
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(
            f"{settings.orchestrator_url}/api/v1/audit/verify",
            headers=headers,
        )
    if resp.status_code == 200:
        return resp.json()
    raise HTTPException(status_code=resp.status_code, detail=resp.json())
```

```python
# metrics_v22.py
from fastapi import APIRouter, Request, Header
from fastapi.responses import PlainTextResponse
import httpx

router = APIRouter(tags=["metrics"])

@router.get("/api/v1/metrics")
async def get_metrics(request: Request):
    """Proxy to orchestrator /api/v1/metrics."""
    settings = request.app.state.settings
    
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(
            f"{settings.orchestrator_url}/api/v1/metrics",
        )
    if resp.status_code == 200:
        return PlainTextResponse(resp.text)
    raise HTTPException(status_code=resp.status_code, detail=resp.text)
```

**Mount in `platform_api/main.py`:**
```python
from platform_api.routers import ..., audit_v22, metrics_v22

app.include_router(audit_v22.router)
app.include_router(metrics_v22.router)
```

---

## Testing

### Manual Test (Docker)

```bash
# Start stack
docker-compose up

# 1. Get JWT via platform-api (8000)
TOKEN=$(curl -s -X POST http://localhost:8000/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username":"operator","password":"password"}' | jq -r '.access_token')

# 2. Start crawl with JWT via platform-api (8000)
JOB=$(curl -s -X POST http://localhost:8000/crawl \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"seed_url":"https://example.com","max_pages":1}' | jq -r '.job_id')

# 3. Get audit logs via platform-api (8000)
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/audit/logs

# 4. Get metrics via platform-api (8000)
curl http://localhost:8000/api/v1/metrics

# 5. Verify token still works with X-API-Key routes (backward compat)
curl -X POST http://localhost:8000/crawl \
  -H "X-API-Key: <admin-key>" \
  -H "Content-Type: application/json" \
  -d '{"seed_url":"https://example.com","max_pages":1}'
```

### Integration Tests

Add to `tests/integration/test_public_api_routing.py`:
```python
@pytest.mark.asyncio
async def test_jwt_auth_via_platform_api():
    """JWT auth works through platform-api gateway (8000)."""
    client = AsyncClient(app=platform_api_app, base_url="http://test")
    
    # Get token
    resp = await client.post("/auth/token", json={...})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    
    # Use token to start crawl
    resp = await client.post(
        "/crawl",
        headers={"Authorization": f"Bearer {token}"},
        json={...}
    )
    assert resp.status_code == 202

@pytest.mark.asyncio
async def test_backward_compat_api_key():
    """X-API-Key still works (v2.0 routes via platform-api)."""
    client = AsyncClient(app=platform_api_app, base_url="http://test")
    resp = await client.post(
        "/crawl",
        headers={"X-API-Key": "test-key"},
        json={...}
    )
    # Should work (X-API-Key flow unchanged)
    assert resp.status_code in [200, 202, 409]
```

---

## Backward Compatibility

✅ **No breaking changes:**
- X-API-Key authentication still works (AuthMiddleware validates it)
- Existing crawl/discover endpoints unchanged
- Only new v2.2 endpoints added

✅ **Dual-auth mode:**
- Clients can use X-API-Key (v2.0 model) OR JWT (v2.2 model)
- Both routed through platform-api:8000
- AuthMiddleware skips JWT validation (only checks X-API-Key if present)

---

## Files to Create/Modify

| File | Action | LOC |
|------|--------|-----|
| `platform_api/routers/auth_v22.py` | Create | 80 |
| `platform_api/routers/audit_v22.py` | Create | 60 |
| `platform_api/routers/metrics_v22.py` | Create | 45 |
| `platform_api/main.py` | Modify (add imports + mount) | 6 |
| `platform_api/middleware/auth.py` | Modify (update SKIP_PATHS) | 1 |
| `platform_api/routers/crawl.py` | Modify (add header forwarding) | 10 |
| `platform_api/routers/discover.py` | Modify (add header forwarding) | 10 |
| [other routers] | Modify (add header forwarding) | ~10 |
| `tests/integration/test_public_api_routing.py` | Create | 50 |

**Total:** ~270 LOC

---

## Risk Assessment

| Risk | Mitigation |
|------|-----------|
| Header forwarding breaks X-API-Key validation | Use `if "authorization" in request.headers` (only forward if present) |
| New routes conflict with existing ones | Use distinct prefixes (`/auth`, `/api/v1/audit`, `/api/v1/metrics`) |
| Orchestrator unreachable | Catch `httpx.ConnectError`, return 503 (same pattern as existing routers) |
| Platform-api doesn't understand JWT claims | Platform-api is transparent proxy; orchestrator validates all JWT |

---

## Success Criteria

✅ Client can get JWT token via `POST http://localhost:8000/auth/token`  
✅ Client can start crawl via `POST http://localhost:8000/crawl` with Bearer token  
✅ Client can view audit logs via `GET http://localhost:8000/api/v1/audit/logs` with Bearer token  
✅ Client can view metrics via `GET http://localhost:8000/api/v1/metrics`  
✅ X-API-Key authentication still works (backward compat)  
✅ All integration tests pass  
✅ No breaking changes to v2.0 API surface
