# Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
#
# PROPRIETARY AND CONFIDENTIAL
# This software is the exclusive property of MOTOR Information Systems and its
# affiliates. It is protected by copyright law and international treaties.
# Unauthorized reproduction, distribution, disclosure, reverse engineering, or
# use of this software, in whole or in part, without the prior written consent
# of MOTOR Information Systems is strictly prohibited.
#
# PRIVACY NOTICE
# This software may process data about vehicles, dealers, and end users in
# connection with its operation. All data handling must comply with the MOTOR
# Information Systems Privacy Policy and applicable privacy laws including GDPR,
# CCPA, and any other regulations in force in the jurisdiction of use. This
# software must not be deployed to collect, store, or transmit personal data
# without appropriate authorisation, data-processing agreements, and security
# controls. Data subjects retain rights of access, correction, deletion, and
# portability as required by applicable law.
#
# For licensing or privacy inquiries: legal@motorinformationsystems.com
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
from platform_api.routers import scrape, crawl, authenticate, enrich, admin
from platform_api.models.responses import HealthResponse
from shared.exceptions import PlatformError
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
        seeded = await key_store.seed(admin_key, quota=10_000_000)
        if seeded:
            logger.info("admin key bootstrapped", key_suffix=admin_key[-4:])
        else:
            logger.info("admin key already present — no bootstrap needed")
    except Exception as exc:
        logger.warning(f"Admin key bootstrap skipped: {exc}")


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

        for admin_key in cfg.admin_api_keys:
            if admin_key:
                await app.state.key_store.seed(admin_key, quota=10_000_000)

        if cfg.use_secrets_manager and cfg.secrets_manager_secret_id:
            await _bootstrap_admin_key(
                app.state.key_store,
                cfg.secrets_manager_secret_id,
                cfg.aws_region,
                logger,
            )

        logger.info("Platform API started")
        yield
        await redis_client.aclose()
        logger.info("Platform API stopped")

    app = FastAPI(
        title="Scraping Platform API",
        version="1.0.0",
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
        return JSONResponse(status_code=exc.status_code, content=body)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    settings = get_settings()
    uvicorn.run("platform_api.main:app", host=settings.host, port=settings.port, reload=False)
