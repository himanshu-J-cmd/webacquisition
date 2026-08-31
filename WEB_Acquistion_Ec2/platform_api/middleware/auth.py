from fastapi import Request, HTTPException
from fastapi.security import APIKeyHeader
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

_header_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)

SKIP_PATHS = {"/health", "/docs", "/openapi.json", "/redoc"}

def _should_skip_auth(path: str) -> bool:
    """Check if path should skip X-API-Key validation.

    Exact match: /health, /docs, /openapi.json, /redoc
    Prefix match: /auth/* (JWT bootstrap endpoints)
    """
    if path in SKIP_PATHS:
        return True
    if path.startswith("/auth/"):
        return True
    return False


def _has_bearer_token(request: Request) -> bool:
    authorization = request.headers.get("Authorization", "")
    return authorization.startswith("Bearer ")


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if _should_skip_auth(request.url.path):
            return await call_next(request)

        api_key = request.headers.get("X-API-Key")
        if not api_key and _has_bearer_token(request):
            return await call_next(request)

        if not api_key:
            return JSONResponse(status_code=401, content={"detail": "Missing API key"})

        key_store = request.app.state.key_store
        if not await key_store.validate(api_key):
            return JSONResponse(status_code=401, content={"detail": "Invalid API key"})

        request.state.api_key = api_key
        return await call_next(request)
