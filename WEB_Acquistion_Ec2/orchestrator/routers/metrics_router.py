from fastapi import APIRouter, Request, HTTPException, Header
from fastapi.responses import PlainTextResponse

router = APIRouter(prefix="/api/v1", tags=["observability"])


@router.get("/metrics")
async def get_metrics(
    request: Request,
    authorization: str | None = Header(None),
):
    """Get Prometheus-format metrics."""
    ctx = request.app.state
    if ctx.settings.metrics_auth_required:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
        token = authorization.removeprefix("Bearer ")
        try:
            payload = await ctx.auth_engine.verify_token(token)
        except Exception as e:
            raise HTTPException(status_code=401, detail=f"Invalid or expired token: {str(e)}")
        if "system:admin" not in payload.permissions:
            raise HTTPException(status_code=403, detail="Insufficient permissions. Required: system:admin")

    try:
        # Gather metrics from observability engine
        metrics_lines = []
        metrics_lines.append("# HELP crawl_jobs_total Total number of crawl jobs")
        metrics_lines.append("# TYPE crawl_jobs_total counter")

        # Query all metrics from Redis
        keys = await ctx.redis.keys("metrics:*")
        metric_data = {}
        for key in keys:
            val = await ctx.redis.get(key)
            key_str = key.decode() if isinstance(key, bytes) else key
            metric_name = key_str.replace("metrics:", "")
            try:
                metric_data[metric_name] = float(val) if val else 0
            except (ValueError, TypeError):
                metric_data[metric_name] = 0

        # Build Prometheus output
        for metric_name, value in sorted(metric_data.items()):
            metrics_lines.append(f"{metric_name} {value}")

        return PlainTextResponse("\n".join(metrics_lines) + "\n")

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to retrieve metrics: {str(e)}")
