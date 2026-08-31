from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware

SKIP_PATHS = {"/health", "/docs", "/openapi.json", "/redoc", "/admin"}
QUOTA_PATHS = {"/scrape", "/crawl", "/authenticate", "/enrich"}


class QuotaMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not any(path.startswith(p) for p in QUOTA_PATHS):
            return await call_next(request)

        api_key = getattr(request.state, "api_key", None)
        if not api_key:
            return await call_next(request)

        try:
            await request.app.state.quota_store.check_and_increment(api_key)
        except Exception as exc:
            from shared.exceptions import QuotaExceededError
            if isinstance(exc, QuotaExceededError):
                raise HTTPException(
                    status_code=430,
                    detail={"code": 430, "detail": exc.detail, "limit": exc.limit, "used": exc.used},
                )
            raise

        return await call_next(request)
