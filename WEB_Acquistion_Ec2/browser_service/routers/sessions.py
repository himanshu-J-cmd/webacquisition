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
from browser_service.models.session import SessionInfo

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("", status_code=201)
async def create_session(request: Request) -> dict:
    mgr = request.app.state.session_manager
    session_id = await mgr.create_session()
    return {"session_id": session_id}


@router.get("")
async def list_sessions(request: Request) -> dict:
    mgr = request.app.state.session_manager
    return {"sessions": [s.model_dump() for s in mgr.list_sessions()]}


@router.delete("/{session_id}", status_code=204)
async def close_session(session_id: str, request: Request):
    mgr = request.app.state.session_manager
    await mgr.close_session(session_id)
