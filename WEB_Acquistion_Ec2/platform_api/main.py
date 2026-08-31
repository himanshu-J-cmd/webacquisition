import json
import redis.asyncio as aioredis
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from platform_api.config import PlatformAPISettings, get_settings
from platform_api.middleware.auth import AuthMiddleware
from platform_api.middleware.quota import QuotaMiddleware
from platform_api.services.key_store import KeyStore
from platform_api.services.quota_store import QuotaStore
from platform_api.routers import scrape, crawl, authenticate, enrich, admin, auth_v22, audit_v22, metrics_v22, discovery_v22
from platform_api.models.responses import HealthResponse
from shared.exceptions import PlatformError, TargetBlockedError
from shared.domain_block import classify_block_reason
from shared import logging as slog


async def _bootstrap_admin_key(key_store: KeyStore, secret_id: str, region: str, logger) -> None:
    """Fetch admin_api_key from Secrets Manager and seed it in Redis if absent."""
    try:
        import boto3
        sm = boto3.client("secretsmanager", region_name=region)
        resp = sm.get_secret_value(SecretId=secret_id)
        secret = json.loads(resp["SecretString"])
        admin_key = secret.get("admin_api_key", "")
        if not admin_key:
            logger.warning("admin_api_key not found in secret — skipping bootstrap")
            return
        seeded = await key_store.seed(admin_key, quota=10_000_000, is_admin=True)
        suffix = admin_key[-4:]
        if seeded:
            logger.info(f"admin key bootstrapped key_suffix={suffix}")
        else:
            logger.info(f"admin key ensured key_suffix={suffix}")
    except Exception as exc:
        logger.warning(f"Admin key bootstrap skipped: {exc}")


async def _bootstrap_configured_admin_keys(key_store: KeyStore, keys: list[str], logger) -> None:
    """Seed explicit admin keys for local/non-AWS deployments."""
    for admin_key in keys:
        if not admin_key:
            continue
        seeded = await key_store.seed(admin_key, quota=10_000_000, is_admin=True)
        suffix = admin_key[-4:]
        if seeded:
            logger.info(f"configured admin key bootstrapped key_suffix={suffix}")
        else:
            logger.info(f"configured admin key ensured key_suffix={suffix}")


def create_app(settings: PlatformAPISettings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    logger = slog.configure("platform-api", cfg.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        redis_client = aioredis.from_url(cfg.redis_url, decode_responses=False)
        app.state.settings = cfg
        app.state.redis = redis_client
        app.state.key_store = KeyStore(redis_client, cfg.default_quota)
        app.state.quota_store = QuotaStore(app.state.key_store)

        if cfg.use_secrets_manager and cfg.secrets_manager_secret_id:
            await _bootstrap_admin_key(
                app.state.key_store,
                cfg.secrets_manager_secret_id,
                cfg.aws_region,
                logger,
            )
        elif cfg.admin_api_keys:
            await _bootstrap_configured_admin_keys(app.state.key_store, cfg.admin_api_keys, logger)

        logger.info("Platform API started")
        yield
        await redis_client.aclose()
        logger.info("Platform API stopped")

    app = FastAPI(
        title="Scraping Platform API",
        version="2.4.0",
        lifespan=lifespan,
        docs_url="/docs",
    )

    app.add_middleware(QuotaMiddleware)
    app.add_middleware(AuthMiddleware)

    app.include_router(scrape.router)
    app.include_router(crawl.router)
    app.include_router(authenticate.router)
    app.include_router(enrich.router)
    app.include_router(admin.router)
    app.include_router(auth_v22.router)
    app.include_router(audit_v22.router)
    app.include_router(metrics_v22.router)
    app.include_router(discovery_v22.router)

    @app.get("/health", response_model=HealthResponse, tags=["health"])
    async def health():
        return HealthResponse()

    @app.exception_handler(PlatformError)
    async def platform_error_handler(request: Request, exc: PlatformError):
        body = {"status": "error", "code": exc.status_code, "detail": exc.detail}
        if hasattr(exc, "holder_job_id"):
            body["holder_job_id"] = exc.holder_job_id
        if hasattr(exc, "limit"):
            body["limit"] = exc.limit
            body["used"] = exc.used
        if isinstance(exc, TargetBlockedError):
            if exc.domain:
                body["domain"] = exc.domain
            body["block_reason"] = exc.block_reason
            body["block_type"] = classify_block_reason(exc.block_reason)
        return JSONResponse(status_code=exc.status_code, content=body)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    settings = get_settings()
    uvicorn.run("platform_api.main:app", host=settings.host, port=settings.port, reload=False)
