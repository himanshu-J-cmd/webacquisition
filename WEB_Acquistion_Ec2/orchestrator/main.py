import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import asyncio
import redis.asyncio as aioredis
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse

from orchestrator.config import OrchestratorSettings, get_settings
from orchestrator.crawl4ai_client import Crawl4AIClient
from orchestrator.converters.base import get_converter
from orchestrator.services.domain_lock import create_domain_lock_service
from orchestrator.services.job_owner_lock import JobOwnerLock
from orchestrator.services.job_store import create_job_store
from orchestrator.services.browser_session_store import BrowserSessionStore
from orchestrator.services.crawl_orchestrator import CrawlFrontier
from orchestrator.services.retry import TokenRefreshService
from orchestrator.services.scrape_identity import merge_identity, identity_from_request
from orchestrator.cache.l1_cache import L1Cache
from orchestrator.cache.l2_cache import L2Cache
from orchestrator.cache.backends.local_fs import LocalFSBackend
from orchestrator.cache.backends.s3 import S3Backend
from orchestrator.routers import scrape, crawl, status
from orchestrator.routers.enrich_router import router as enrich_router
from orchestrator.routers.authenticate_router import router as auth_router
from orchestrator.routers.auth_v22 import router as auth_v22_router
from orchestrator.routers.discovery_router import router as discovery_router
from orchestrator.routers.audit_router import router as audit_router
from orchestrator.routers.metrics_router import router as metrics_router
from orchestrator.services.webhook_handler import WebhookHandler
from orchestrator.services.stream_handler import StreamingCrawlResults
from orchestrator.services.result_store import ResultStore
from orchestrator.services.monitor_handler import MonitoringHandler
from orchestrator.services.token_usage_store import create_token_usage_store
from orchestrator.services.acquisition_window_scheduler import acquisition_window_scheduler_loop
from orchestrator.enterprise import (
    AuthEngine, PolicyEngine, NetworkGuard,
    PIIScrubber, StorageSecurity, AuditLogger, Observability
)
from orchestrator.kms import LocalKMSClient, AWSKMSClient
from shared.exceptions import PlatformError, SessionAlreadyActiveError, JobOwnerActiveError, TargetBlockedError
from shared.domain_block import classify_block_reason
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
        try:
            redis_client = aioredis.from_url(
                cfg.redis_url,
                decode_responses=False,
                socket_connect_timeout=3,
                socket_timeout=5,
            )
            await redis_client.ping()
        except Exception as e:
            logger.warning(f"Redis connection failed ({cfg.redis_url}): {e}. Using in-memory fallback for local development.")
            from orchestrator.services.in_memory_store import InMemoryRedisClient
            redis_client = InMemoryRedisClient()

        app.state.settings = cfg
        app.state.logger = logger
        app.state.redis = redis_client
        app.state.crawl4ai = Crawl4AIClient(settings=cfg, redis_client=redis_client)
        app.state.html_converter = get_converter(cfg.html_converter_backend, app.state.crawl4ai)
        app.state.domain_lock = create_domain_lock_service(cfg, redis_client)
        app.state.job_owner_lock = JobOwnerLock(
            redis_client,
            cfg.domain_lock_ttl_seconds,
            allowed_domains=cfg.allowed_domains or [],
        )
        app.state.job_store = create_job_store(cfg, redis_client)
        app.state.browser_session_store = BrowserSessionStore(
            redis_client,
            cfg.scrape_session_ttl_seconds,
            allowed_domains=cfg.allowed_domains or [],
        )
        app.state.crawl_frontier = CrawlFrontier(app.state.job_store)
        app.state.token_refresh = TokenRefreshService(redis_client, secrets_loader=None)

        # v.2.1 services
        app.state.webhook_handler = WebhookHandler(logger=logger)
        app.state.stream_handler = StreamingCrawlResults(logger=logger)
        app.state.result_store = None
        if cfg.cache_backend == "s3":
            try:
                import aioboto3
                session = aioboto3.Session()
                async with session.client('s3', region_name=cfg.aws_region) as s3:
                    app.state.result_store = ResultStore(s3, cfg.s3_l2_bucket, logger)
            except Exception as e:
                logger.warning(f"ResultStore S3 setup failed: {e}. Results will not be stored.")
        app.state.monitoring_handler = MonitoringHandler(logger=logger)

        # v.2.2 enterprise modules
        app.state.auth_engine = AuthEngine(
            redis_client=redis_client,
            secret_key=cfg.jwt_secret_key,
            access_token_ttl_minutes=cfg.jwt_access_ttl_minutes,
            refresh_token_ttl_days=cfg.jwt_refresh_ttl_days,
            issuer=cfg.jwt_issuer,
            audience=cfg.jwt_audience,
            key_id=cfg.jwt_key_id,
        )
        app.state.network_guard = NetworkGuard(
            redis_client=redis_client,
            hostname_allowlist=cfg.allowed_domains or [],
            allowed_schemes=cfg.allowed_url_schemes,
            allowed_ports=cfg.allowed_url_ports,
        )
        app.state.policy_engine = PolicyEngine(
            redis_client=redis_client,
            allowed_domains=cfg.allowed_domains or [],
            network_guard=app.state.network_guard,
        )
        app.state.pii_scrubber = PIIScrubber()

        # Optional app-level envelope encryption for L2/enrich payloads only.
        # L1 action/HTML snapshot cache is always plaintext JSON (no storage_security).
        storage_security = None
        if cfg.app_envelope_encryption_enabled:
            if cfg.kms_backend.lower() == "aws_kms" and cfg.kms_key_id:
                kms_client = AWSKMSClient(key_id=cfg.kms_key_id, region=cfg.kms_region)
            else:
                kms_client = LocalKMSClient(encryption_key=cfg.encryption_key)
            storage_security = StorageSecurity(kms_client=kms_client)
        app.state.storage_security = storage_security
        l1_backend = _make_backend(cfg, "l1")
        app.state.l1_cache = L1Cache(
            l1_backend,
            default_ttl_seconds=cfg.l1_cache_ttl_seconds,
        )
        app.state.l2_cache = L2Cache(_make_backend(cfg, "l2"), storage_security=storage_security)
        # Audit bodies under audit/ on L1 only (90d retention). Redis: seq/indexes only.
        app.state.audit_logger = AuditLogger(
            redis_client=redis_client,
            hmac_secret=cfg.hmac_secret,
            durable_store=l1_backend,
            siem_endpoint=cfg.siem_endpoint or None,
            retention_days=cfg.audit_retention_days,
        )
        app.state.observability = Observability(
            redis_client,
            egress_proxy_urls=[
                u for u in (cfg.egress_proxy_url, cfg.egress_proxy_url_fallback) if u.strip()
            ],
            egress_proxy_health_timeout_seconds=cfg.egress_proxy_health_timeout_seconds,
        )
        app.state.token_usage_store = create_token_usage_store(cfg)

        logger.info("Orchestrator started with v2.4 enterprise hardening")
        purge_task = asyncio.create_task(acquisition_window_scheduler_loop(app, logger))
        yield
        purge_task.cancel()
        try:
            await purge_task
        except asyncio.CancelledError:
            pass
        await app.state.crawl4ai.close()
        await redis_client.aclose()
        logger.info("Orchestrator stopped")

    app = FastAPI(
        title="Scraping Platform Orchestrator",
        version="2.4.0",
        description="v2.4 enterprise web crawling with uniform auth controls, policy enforcement, SSRF protection, encrypted cache persistence, PII scrubbing, audit trail, streaming, webhooks, and KMS integration",
        lifespan=lifespan,
    )

    app.include_router(scrape.router)
    app.include_router(crawl.router)
    app.include_router(discovery_router)
    app.include_router(enrich_router)
    app.include_router(auth_router)
    app.include_router(auth_v22_router)
    app.include_router(audit_router)
    app.include_router(metrics_router)
    app.include_router(status.router)

    @app.get("/health")
    async def health(request: Request):
        """ECS/ALB liveness probe.

        Intentionally does **not** ping Redis or egress-proxy. Dependency timeouts
        were returning 503 here and causing ECS to replace the sole orchestrator
        task (wiping in-memory browser sessions). Use GET /ready for dependency status.
        """
        ctx = request.app.state
        features = [
            "v2.0-crawl4ai",
            "v2.1-async-jobs",
            "v2.1-discovery",
            "v2.2-jwt-auth",
            "v2.2-policy-engine",
            "v2.2-ssrf-guard",
            "v2.2-pii-scrubber",
            "v2.2-audit-trail",
            "v2.3-streaming",
            "v2.3-webhooks",
            "v2.4-uniform-route-controls",
            "v2.4-production-config-validation",
            "l1-path-keys",
        ]
        if ctx.settings.app_envelope_encryption_enabled:
            features.append("v2.4-encrypted-cache")
            if ctx.settings.kms_backend.lower() == "aws_kms":
                features.append("v2.3-kms")
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "service": "orchestrator",
                "version": "2.4.0",
                "features": features,
                "checks": {"alive": True},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )

    @app.get("/ready")
    async def ready(request: Request):
        """Dependency readiness (Redis, egress, etc.) — not used by ECS container probes."""
        ctx = request.app.state
        health_status = await ctx.observability.health.get_health()
        checks = {k: v for k, v in health_status.items() if isinstance(v, bool)}
        all_ok = all(checks.values())
        return JSONResponse(
            status_code=200 if all_ok else 503,
            content={
                "status": "ok" if all_ok else "degraded",
                "service": "orchestrator",
                "checks": checks,
                "timestamp": health_status.get("timestamp"),
            },
        )

    @app.get("/")
    async def root():
        return {
            "name": "Scraping Platform Orchestrator",
            "version": "2.4.0",
            "endpoints": {
                "api": "/docs",
                "health": "/health",
                "ready": "/ready",
            },
        }

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        identity = identity_from_request(request)
        if not identity:
            return JSONResponse(
                status_code=exc.status_code,
                content={"detail": exc.detail},
                headers=getattr(exc, "headers", None),
            )
        body = {"status": "error", "code": exc.status_code, "detail": exc.detail, **identity}
        logger.info(
            "scrape_http_error code=%s domain=%s username=%s detail=%s",
            exc.status_code,
            identity.get("domain"),
            identity.get("username"),
            exc.detail,
            extra={**identity, "code": exc.status_code, "status": "error"},
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=body,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(PlatformError)
    async def platform_error_handler(request: Request, exc: PlatformError):
        body = {"status": "error", "code": exc.status_code, "detail": exc.detail}
        merge_identity(body, request)
        if hasattr(exc, "holder_job_id"):
            body["holder_job_id"] = exc.holder_job_id
        upstream = getattr(exc, "upstream_detail", "")
        if upstream:
            body["upstream_detail"] = upstream
        if getattr(exc, "proxy_url", ""):
            body["proxy_url"] = exc.proxy_url
        if getattr(exc, "session_lost", False):
            body["session_lost"] = True
        if getattr(exc, "acquisition_paused", False):
            body["acquisition_paused"] = True
            body["retry_after_seconds"] = exc.retry_after_seconds
            if getattr(exc, "session_id", ""):
                body["session_id"] = exc.session_id
            body["acquisition_sessions_completed"] = getattr(
                exc, "acquisition_sessions_completed", 0
            )
            if body.get("domain") or body.get("username"):
                logger.info(
                    "scrape_platform_error code=%s domain=%s username=%s detail=%s",
                    exc.status_code,
                    body.get("domain"),
                    body.get("username"),
                    exc.detail,
                    extra={
                        "domain": body.get("domain"),
                        "username": body.get("username"),
                        "session_id": body.get("session_id"),
                        "code": exc.status_code,
                        "status": "error",
                    },
                )
            return JSONResponse(
                status_code=exc.status_code,
                content=body,
                headers={"Retry-After": str(int(exc.retry_after_seconds + 0.999))},
            )
        if isinstance(exc, TargetBlockedError):
            if exc.domain:
                body["domain"] = exc.domain
            body["block_reason"] = exc.block_reason
            body["block_type"] = classify_block_reason(exc.block_reason)
        if isinstance(exc, SessionAlreadyActiveError):
            body["session_id"] = exc.session_id
            body["domain"] = exc.domain
            body["username"] = exc.username
        if isinstance(exc, JobOwnerActiveError):
            body["job_id"] = exc.job_id
            body["holder_job_id"] = exc.holder_job_id
            body["domain"] = exc.domain
            body["username"] = exc.username
        if getattr(exc, "acquisition_window_closed", False):
            body["acquisition_window_closed"] = True
            if getattr(exc, "window_resume_at", ""):
                body["window_resume_at"] = exc.window_resume_at
        if body.get("domain") or body.get("username"):
            logger.info(
                "scrape_platform_error code=%s domain=%s username=%s detail=%s",
                exc.status_code,
                body.get("domain"),
                body.get("username"),
                exc.detail,
                extra={
                    "domain": body.get("domain"),
                    "username": body.get("username"),
                    "session_id": body.get("session_id"),
                    "code": exc.status_code,
                    "status": "error",
                },
            )
        return JSONResponse(status_code=exc.status_code, content=body)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    settings = get_settings()
    uvicorn.run(
        "orchestrator.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        server_header=False,
        ssl_keyfile=None,
        ssl_certfile=None,
        access_log=False,
    )
