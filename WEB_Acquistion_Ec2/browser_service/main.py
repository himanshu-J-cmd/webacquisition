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
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from browser_service.config import BrowserServiceSettings, get_settings
from browser_service.services.session_manager import SessionManager
from browser_service.routers import sessions, actions, render
from shared.exceptions import PlatformError, SessionExpiredError
from shared import logging as slog


def create_app(settings: BrowserServiceSettings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    logger = slog.configure("browser-service", cfg.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        mgr = SessionManager(
            max_sessions=cfg.max_sessions,
            max_duration_s=cfg.session_max_duration_seconds,
            inactivity_timeout_s=cfg.session_inactivity_timeout_seconds,
            proxy_url=cfg.egress_proxy_url,
            browser_args=cfg.browser_args,
        )
        await mgr.start()
        app.state.session_manager = mgr
        app.state.settings = cfg
        logger.info("Browser Service started")
        yield
        await mgr.stop()
        logger.info("Browser Service stopped")

    app = FastAPI(title="Scraping Platform Browser Service", version="1.0.0", lifespan=lifespan)

    app.include_router(sessions.router)
    app.include_router(actions.router)
    app.include_router(render.router)

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "browser-service"}

    @app.exception_handler(PlatformError)
    async def platform_error_handler(request: Request, exc: PlatformError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"status": "error", "code": exc.status_code, "detail": exc.detail},
        )

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    cfg = get_settings()
    uvicorn.run("browser_service.main:app", host=cfg.host, port=cfg.port, reload=False)
