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
import redis.asyncio as aioredis
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from orchestrator.config import OrchestratorSettings, get_settings
from orchestrator.firecrawl_client import FirecrawlClient
from orchestrator.services.domain_lock import DomainLockService
from orchestrator.services.job_store import JobStore
from orchestrator.services.retry import TokenRefreshService
from orchestrator.cache.l1_cache import L1Cache
from orchestrator.cache.l2_cache import L2Cache
from orchestrator.cache.backends.local_fs import LocalFSBackend
from orchestrator.cache.backends.s3 import S3Backend
from orchestrator.routers import scrape, crawl, status
from orchestrator.routers.enrich_router import router as enrich_router
from orchestrator.routers.authenticate_router import router as auth_router
from shared.exceptions import PlatformError
from shared import logging as slog


def _make_backend(cfg: OrchestratorSettings, tier: str):
    if cfg.cache_backend == "s3":
        bucket = cfg.s3_l1_bucket if tier == "l1" else cfg.s3_l2_bucket
        return S3Backend(bucket=bucket, region=cfg.aws_region)
    base = f"{cfg.cache_local_dir}/{tier}"
    return LocalFSBackend(base_dir=base)


def create_app(settings: OrchestratorSettings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    logger = slog.configure("orchestrator", cfg.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        redis_client = aioredis.from_url(cfg.redis_url, decode_responses=False)

        app.state.settings = cfg
        app.state.redis = redis_client
        app.state.firecrawl = FirecrawlClient(base_url=cfg.firecrawl_url)
        app.state.domain_lock = DomainLockService(redis_client, cfg.domain_lock_ttl_seconds)
        app.state.job_store = JobStore(redis_client, cfg.job_state_ttl_seconds)
        app.state.token_refresh = TokenRefreshService(redis_client, secrets_loader=None)
        app.state.l1_cache = L1Cache(_make_backend(cfg, "l1"))
        app.state.l2_cache = L2Cache(_make_backend(cfg, "l2"))

        logger.info("Orchestrator started")
        yield
        await redis_client.aclose()
        logger.info("Orchestrator stopped")

    app = FastAPI(title="Scraping Platform Orchestrator", version="1.0.0", lifespan=lifespan)

    app.include_router(scrape.router)
    app.include_router(crawl.router)
    app.include_router(enrich_router)
    app.include_router(auth_router)
    app.include_router(status.router)

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "orchestrator"}

    @app.exception_handler(PlatformError)
    async def platform_error_handler(request: Request, exc: PlatformError):
        body = {"status": "error", "code": exc.status_code, "detail": exc.detail}
        if hasattr(exc, "holder_job_id"):
            body["holder_job_id"] = exc.holder_job_id
        return JSONResponse(status_code=exc.status_code, content=body)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    settings = get_settings()
    uvicorn.run("orchestrator.main:app", host=settings.host, port=settings.port, reload=False)
