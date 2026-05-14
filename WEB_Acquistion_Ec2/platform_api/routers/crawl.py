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
from shared.types import CrawlRequest
from platform_api.models.responses import CrawlStartResponse, CrawlStatusResponse, ErrorResponse

router = APIRouter(prefix="/crawl", tags=["crawl"])


@router.post("", response_model=CrawlStartResponse, status_code=202, responses={
    401: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    430: {"model": ErrorResponse},
})
async def start_crawl(body: CrawlRequest, request: Request):
    settings = request.app.state.settings
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{settings.orchestrator_url}/crawl",
                json=body.model_dump(),
            )
        if resp.status_code in (200, 202):
            return resp.json()
        raise HTTPException(status_code=resp.status_code, detail=resp.json())
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Orchestrator unreachable")


@router.get("/{job_id}", response_model=CrawlStatusResponse)
async def get_crawl_status(job_id: str, request: Request):
    settings = request.app.state.settings
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(f"{settings.orchestrator_url}/crawl/{job_id}")
    if resp.status_code == 200:
        return resp.json()
    raise HTTPException(status_code=resp.status_code, detail=resp.json())


@router.delete("/{job_id}", status_code=204)
async def cancel_crawl(job_id: str, request: Request):
    settings = request.app.state.settings
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.delete(f"{settings.orchestrator_url}/crawl/{job_id}")
    if resp.status_code not in (200, 204):
        raise HTTPException(status_code=resp.status_code, detail=resp.json())
