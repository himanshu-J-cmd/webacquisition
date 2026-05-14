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
from fastapi import APIRouter, Request, HTTPException
import httpx
from shared.types import ScrapeRequest
from platform_api.models.responses import ScrapeResponse, ErrorResponse

router = APIRouter(prefix="/scrape", tags=["scrape"])


@router.post("", response_model=ScrapeResponse, responses={
    401: {"model": ErrorResponse},
    430: {"model": ErrorResponse},
    531: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
})
async def scrape(body: ScrapeRequest, request: Request):
    settings = request.app.state.settings
    # Browser + optional Firecrawl JSON extract can exceed a single timeout_ms window.
    browser_heavy = bool(body.actions or body.headed_browser or body.stealth)
    client_timeout_s = (body.timeout_ms / 1000) * (2 if browser_heavy else 1) + 60
    try:
        async with httpx.AsyncClient(timeout=client_timeout_s) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/scrape",
                json=body.model_dump(by_alias=True),
            )
        if resp.status_code == 200:
            return resp.json()
        raise HTTPException(status_code=resp.status_code, detail=resp.json())
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Orchestrator timeout")
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")
    except httpx.RemoteProtocolError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Orchestrator disconnected: {exc}",
        )
