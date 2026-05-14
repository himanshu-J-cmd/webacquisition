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
from fastapi import APIRouter, Request
from shared.types import EnrichRequest, EnrichResponse
from shared.exceptions import PlatformError
from orchestrator.cache.cache_policy import CachePolicy
from orchestrator.llm.registry import get_provider

router = APIRouter(prefix="/enrich", tags=["enrich"])


@router.post("")
async def enrich(body: EnrichRequest, request: Request) -> dict:
    ctx = request.app.state
    policy = CachePolicy(body.cache_mode)

    if policy.use_l2:
        cached = await ctx.l2_cache.get(body.provider, body.model, body.version, body.prompt, body.content)
        if cached:
            return cached.model_dump()

    if policy.cache_only:
        await ctx.l2_cache.require(body.provider, body.model, body.version, body.prompt, body.content)

    try:
        provider = get_provider(body.provider, ctx.settings)
        result = await provider.complete(body)
    except PlatformError:
        raise
    except Exception as exc:
        raise PlatformError(status_code=502, detail=f"{body.provider} error: {exc}")

    resp = EnrichResponse(result=result, provider=body.provider, model=body.model)

    if policy.write_l2:
        await ctx.l2_cache.set(body.provider, body.model, body.version, body.prompt, body.content, resp)

    return resp.model_dump()
