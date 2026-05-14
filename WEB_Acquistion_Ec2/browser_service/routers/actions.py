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
from browser_service.models.actions import SessionActionRequest, SessionActionResponse
from browser_service.services.action_executor import execute_action
from shared.exceptions import SessionExpiredError, PlatformError

router = APIRouter(prefix="/actions", tags=["actions"])


@router.post("")
async def run_action(body: SessionActionRequest, request: Request) -> SessionActionResponse:
    mgr = request.app.state.session_manager
    try:
        page = await mgr.get_page(body.session_id)
    except SessionExpiredError as exc:
        raise HTTPException(status_code=410, detail=exc.detail)

    try:
        result = await execute_action(page, body.action)
    except PlatformError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    html = await page.content() if body.action.type in ("click", "scroll", "type") else None
    return SessionActionResponse(session_id=body.session_id, result=result, html=html)
