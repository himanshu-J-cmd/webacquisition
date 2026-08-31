"""Liveness /health must not depend on Redis (ECS probe safety)."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient


def _mount_health_routes(app: FastAPI) -> None:
    """Mirror orchestrator main.py health/ready behavior for a focused unit test."""

    @app.get("/health")
    async def health(request: Request):
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "service": "orchestrator",
                "version": "2.4.0",
                "features": [],
                "checks": {"alive": True},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )

    @app.get("/ready")
    async def ready(request: Request):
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


@pytest.fixture
def app_with_failing_redis():
    app = FastAPI()
    health = SimpleNamespace(
        get_health=AsyncMock(
            return_value={
                "redis": False,
                "browser_pool": True,
                "kms": True,
                "egress_proxy": True,
                "timestamp": "2026-08-12T00:00:00+00:00",
            }
        )
    )
    app.state.observability = SimpleNamespace(health=health)
    app.state.settings = SimpleNamespace(
        app_envelope_encryption_enabled=False,
        kms_backend="local",
    )
    _mount_health_routes(app)
    return app


def test_health_stays_200_when_redis_check_would_fail(app_with_failing_redis):
    client = TestClient(app_with_failing_redis)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.json()["checks"]["alive"] is True
    # Liveness must not call dependency health
    app_with_failing_redis.state.observability.health.get_health.assert_not_called()


def test_ready_returns_503_when_redis_unhealthy(app_with_failing_redis):
    client = TestClient(app_with_failing_redis)
    resp = client.get("/ready")
    assert resp.status_code == 503
    assert resp.json()["status"] == "degraded"
    assert resp.json()["checks"]["redis"] is False
