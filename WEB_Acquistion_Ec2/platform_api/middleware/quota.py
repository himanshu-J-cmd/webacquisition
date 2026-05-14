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
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

SKIP_PATHS = {"/health", "/docs", "/openapi.json", "/redoc", "/admin"}
QUOTA_PATHS = {"/scrape", "/crawl", "/authenticate", "/enrich"}


class QuotaMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not any(path.startswith(p) for p in QUOTA_PATHS):
            return await call_next(request)

        api_key = getattr(request.state, "api_key", None)
        if not api_key:
            return await call_next(request)

        try:
            await request.app.state.quota_store.check_and_increment(api_key)
        except Exception as exc:
            from shared.exceptions import QuotaExceededError
            if isinstance(exc, QuotaExceededError):
                return JSONResponse(
                    status_code=430,
                    content={
                        "status": "error",
                        "code": 430,
                        "detail": exc.detail,
                        "limit": exc.limit,
                        "used": exc.used,
                    },
                )
            raise

        return await call_next(request)
