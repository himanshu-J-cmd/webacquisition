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
from shared.types import AuthRequest
from shared.exceptions import AuthRefreshError

router = APIRouter(prefix="/authenticate", tags=["authenticate"])


@router.post("")
async def authenticate(body: AuthRequest, request: Request) -> dict:
    ctx = request.app.state
    token_svc = ctx.token_refresh

    # Check if already have a valid token
    existing = await token_svc.get_token(body.site)
    if existing:
        return {"status": "ok", "site": body.site, "message": "Using cached token"}

    # Attempt authentication via Browser Service
    import httpx
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"{ctx.settings.browser_service_url}/authenticate",
                json={"site": body.site, "credentials": body.credentials},
            )
            resp.raise_for_status()
            data = resp.json()
            token = data.get("token", "authenticated")
            await token_svc.store_token(body.site, token)
            token_svc.reset_failures(body.site)
            return {"status": "ok", "site": body.site, "message": "Authentication successful"}
    except httpx.HTTPStatusError as exc:
        raise AuthRefreshError(body.site)
    except Exception as exc:
        raise AuthRefreshError(body.site)
