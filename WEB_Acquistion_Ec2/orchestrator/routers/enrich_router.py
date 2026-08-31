import hashlib
from fastapi import APIRouter, Request, Depends
from shared.types import EnrichRequest
from shared.exceptions import PlatformError
from orchestrator.cache.cache_policy import CachePolicy
from orchestrator.llm.registry import get_provider
from orchestrator.enterprise import Permission
from orchestrator.dependencies import require_permission
from orchestrator.services.token_usage_store import (
    build_token_usage_record,
    resolve_request_id,
)
from shared import logging as slog

logger = slog.get_logger(__name__)
router = APIRouter(prefix="/enrich", tags=["enrich"])


async def _record_token_usage(
    ctx,
    *,
    oem: str,
    user_id: str,
    username: str,
    input_tokens: int,
    output_tokens: int,
    provider: str,
    model: str,
    status: str,
    request_id: str,
) -> None:
    record = build_token_usage_record(
        oem=oem,
        user_id=user_id,
        username=username,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        provider=provider,
        model=model,
        operation="enrich",
        status=status,
        environment=ctx.settings.environment,
        service=ctx.settings.service_name,
        request_id=request_id,
        retention_days=ctx.settings.token_usage_retention_days,
    )
    try:
        await ctx.token_usage_store.record(record)
    except Exception as exc:
        logger.warning(f"Failed to record LLM token usage: {exc}")


@router.post("")
async def enrich(
    body: EnrichRequest,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.EXPORT_WRITE)),
) -> dict:
    ctx = request.app.state
    user_payload, _ = current_user
    request_id = resolve_request_id(request)
    policy = CachePolicy(body.cache_mode)
    scrubbed_input, pii_counts, gdpr_flag = ctx.pii_scrubber.scrub_dict(
        {"prompt": body.prompt, "content": body.content}
    )
    if gdpr_flag:
        await ctx.audit_logger.log_pii_detection("enrich", pii_counts, "redacted", gdpr_flag)
        await ctx.observability.metrics.record_pii_detection(sum(pii_counts.values()))
    safe_body = body.model_copy(
        update={
            "prompt": scrubbed_input["prompt"],
            "content": scrubbed_input["content"],
        }
    )

    if policy.use_l2:
        cached = await ctx.l2_cache.get(
            safe_body.provider,
            safe_body.model,
            safe_body.version,
            safe_body.prompt,
            safe_body.content,
        )
        if cached:
            await _record_token_usage(
                ctx,
                oem=safe_body.oem,
                user_id=user_payload.user_id,
                username=user_payload.username,
                input_tokens=0,
                output_tokens=0,
                provider=safe_body.provider,
                model=safe_body.model,
                status="success",
                request_id=request_id,
            )
            return cached.model_dump()

    if policy.cache_only:
        await ctx.l2_cache.require(
            safe_body.provider,
            safe_body.model,
            safe_body.version,
            safe_body.prompt,
            safe_body.content,
        )

    try:
        provider = get_provider(safe_body.provider, ctx.settings)
        completion = await provider.complete(safe_body)
    except PlatformError as exc:
        await _record_token_usage(
            ctx,
            oem=safe_body.oem,
            user_id=user_payload.user_id,
            username=user_payload.username,
            input_tokens=0,
            output_tokens=0,
            provider=safe_body.provider,
            model=safe_body.model,
            status="error",
            request_id=request_id,
        )
        raise exc
    except Exception as exc:
        await _record_token_usage(
            ctx,
            oem=safe_body.oem,
            user_id=user_payload.user_id,
            username=user_payload.username,
            input_tokens=0,
            output_tokens=0,
            provider=safe_body.provider,
            model=safe_body.model,
            status="error",
            request_id=request_id,
        )
        raise PlatformError(status_code=502, detail=f"{safe_body.provider} error: {exc}")

    resp = provider.build_response(safe_body, completion)

    if policy.write_l2:
        await ctx.l2_cache.set(
            safe_body.provider,
            safe_body.model,
            safe_body.version,
            safe_body.prompt,
            safe_body.content,
            resp,
        )

    await _record_token_usage(
        ctx,
        oem=safe_body.oem,
        user_id=user_payload.user_id,
        username=user_payload.username,
        input_tokens=resp.input_tokens,
        output_tokens=resp.output_tokens,
        provider=safe_body.provider,
        model=safe_body.model,
        status="success",
        request_id=request_id,
    )

    await ctx.audit_logger.log_user_action(
        action="enrich",
        user_id=user_payload.user_id,
        username=user_payload.username,
        resource=f"{safe_body.provider}:{safe_body.model}",
        details={
            "content_hash": hashlib.sha256(safe_body.content.encode()).hexdigest(),
            "prompt_hash": hashlib.sha256(safe_body.prompt.encode()).hexdigest(),
            "pii_detection_count": sum(pii_counts.values()),
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "total_tokens": resp.total_tokens,
            "oem": safe_body.oem,
            "request_id": request_id,
        },
    )

    return resp.model_dump()
