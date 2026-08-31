import time
from typing import Optional, Dict, Callable
from datetime import datetime, timezone
import redis.asyncio as aioredis

from shared import logging as slog

logger = slog.get_logger(__name__)


class Metrics:
    """Prometheus-compatible metrics collection."""

    def __init__(self, redis_client: aioredis.Redis):
        self._redis = redis_client
        self._metrics = {
            "crawl_jobs_total": 0,
            "crawl_jobs_success": 0,
            "crawl_jobs_failed": 0,
            "crawl_duration_seconds_sum": 0,
            "crawl_duration_seconds_count": 0,
            "errors_total": 0,
            "queue_depth": 0,
            "auth_failures_total": 0,
            "policy_violations_total": 0,
            "pii_detections_total": 0,
        }

    async def record_crawl_job(
        self,
        job_id: str,
        duration_seconds: float,
        success: bool,
        error: Optional[str] = None,
    ) -> None:
        """Record crawl job metrics."""
        await self._redis.incr("metrics:crawl_jobs_total")

        if success:
            await self._redis.incr("metrics:crawl_jobs_success")
        else:
            await self._redis.incr("metrics:crawl_jobs_failed")

        await self._redis.incrby("metrics:crawl_duration_seconds_sum", int(duration_seconds))
        await self._redis.incr("metrics:crawl_duration_seconds_count")

        if error:
            await self._redis.incr("metrics:errors_total")

    async def record_auth_failure(self, username: str) -> None:
        """Record authentication failure."""
        await self._redis.incr("metrics:auth_failures_total")

    async def record_policy_violation(self, reason: str) -> None:
        """Record policy violation."""
        await self._redis.incr("metrics:policy_violations_total")

    async def record_pii_detection(self, entity_count: int) -> None:
        """Record PII detection."""
        await self._redis.incrby("metrics:pii_detections_total", entity_count)

    async def set_queue_depth(self, depth: int) -> None:
        """Set current job queue depth."""
        await self._redis.set("metrics:queue_depth", depth)

    async def get_metrics(self) -> Dict[str, int]:
        """Get current metrics snapshot."""
        metrics = {}
        for key in self._metrics.keys():
            value = await self._redis.get(f"metrics:{key}")
            metrics[key] = int(value or 0)
        return metrics

    async def export_prometheus(self) -> str:
        """Export metrics in Prometheus text format."""
        metrics = await self.get_metrics()
        lines = []

        for key, value in metrics.items():
            lines.append(f"crawl4ai_{key} {value}")

        return "\n".join(lines) + "\n"


class HealthCheck:
    """Service health status and dependencies."""

    def __init__(
        self,
        redis_client: aioredis.Redis,
        *,
        egress_proxy_urls: list[str] | None = None,
        egress_proxy_health_timeout_seconds: float = 5.0,
    ):
        self._redis = redis_client
        self._egress_proxy_urls = [u.strip() for u in (egress_proxy_urls or []) if u.strip()]
        self._egress_proxy_health_timeout_seconds = egress_proxy_health_timeout_seconds

    async def check_redis(self) -> bool:
        """Check Redis connectivity."""
        try:
            await self._redis.ping()
            return True
        except Exception as e:
            logger.warning(f"Redis health check failed: {e}")
            return False

    async def check_browser_pool(self) -> bool:
        """Check browser pool status (placeholder)."""
        # In production, query the browser pool service
        return True

    async def check_kms(self) -> bool:
        """Check KMS connectivity (placeholder)."""
        # In production, query the configured KMS backend
        return True

    async def check_egress_proxy(self) -> bool:
        """Check egress-proxy reachability when configured."""
        if not self._egress_proxy_urls:
            return True
        from orchestrator.services.egress_proxy import first_reachable_proxy

        reachable = await first_reachable_proxy(
            self._egress_proxy_urls,
            self._egress_proxy_health_timeout_seconds,
        )
        if not reachable:
            logger.warning(
                "Egress proxy health check failed for: %s",
                ", ".join(self._egress_proxy_urls),
            )
        return reachable is not None

    async def get_health(self) -> Dict[str, bool]:
        """Get overall health status."""
        return {
            "redis": await self.check_redis(),
            "browser_pool": await self.check_browser_pool(),
            "kms": await self.check_kms(),
            "egress_proxy": await self.check_egress_proxy(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


class Observability:
    """Complete observability stack: metrics + health + tracing hooks."""

    def __init__(
        self,
        redis_client: aioredis.Redis,
        *,
        egress_proxy_urls: list[str] | None = None,
        egress_proxy_health_timeout_seconds: float = 5.0,
    ):
        self.metrics = Metrics(redis_client)
        self.health = HealthCheck(
            redis_client,
            egress_proxy_urls=egress_proxy_urls,
            egress_proxy_health_timeout_seconds=egress_proxy_health_timeout_seconds,
        )
        self._alert_hooks: list[Callable] = []

    def register_alert_hook(self, hook: Callable) -> None:
        """Register callback for security/policy alerts."""
        self._alert_hooks.append(hook)

    async def trigger_alert(self, alert_type: str, details: Dict) -> None:
        """Trigger alert through registered hooks."""
        alert = {
            "type": alert_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "details": details,
        }

        for hook in self._alert_hooks:
            try:
                await hook(alert) if hasattr(hook, "__call__") else None
            except Exception as e:
                logger.error(f"Alert hook failed: {e}")

        logger.warning(f"Alert triggered: {alert_type}")

    def create_trace_span(self, operation: str, job_id: str) -> "TraceSpan":
        """Create OpenTelemetry trace span."""
        return TraceSpan(operation, job_id)


class TraceSpan:
    """OpenTelemetry compatible trace span."""

    def __init__(self, operation: str, job_id: str):
        self.operation = operation
        self.job_id = job_id
        self.start_time = time.time()
        self.end_time = None
        self.attributes = {}

    def set_attribute(self, key: str, value) -> None:
        """Set span attribute."""
        self.attributes[key] = value

    def end(self) -> None:
        """End span."""
        self.end_time = time.time()

    def duration_ms(self) -> int:
        """Get span duration in milliseconds."""
        end = self.end_time or time.time()
        return int((end - self.start_time) * 1000)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.end()
