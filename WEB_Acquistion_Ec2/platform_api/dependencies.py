from fastapi import Request, HTTPException


async def require_admin(request: Request) -> str:
    """Authorize admin-only routes.

    Checks two sources in order:
    1. Redis ``is_admin`` flag — set by both the Secrets Manager bootstrap
       (Fargate/production) and the configured-keys bootstrap (local/test).
    2. ``settings.admin_api_keys`` list — fallback for deployments that skip
       the bootstrap entirely and inject keys via plain env vars.

    This ensures a key fetched from Secrets Manager at startup and seeded into
    Redis is recognised as an admin key, fixing the split-brain where
    AuthMiddleware validated against Redis while this check only consulted
    settings (which is empty in the Secrets Manager path).
    """
    api_key = request.headers.get("X-API-Key", "")
    if not api_key:
        raise HTTPException(status_code=403, detail="Admin access required")

    # Primary: Redis flag written during bootstrap (covers Fargate + Secrets Manager).
    key_store = request.app.state.key_store
    if await key_store.is_admin(api_key):
        return api_key

    # Fallback: explicit list in settings (covers local/test without bootstrap).
    settings = request.app.state.settings
    if api_key in settings.admin_api_keys:
        return api_key

    raise HTTPException(status_code=403, detail="Admin access required")
