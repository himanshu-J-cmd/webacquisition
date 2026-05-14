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
import asyncio

from fastapi import APIRouter, Request, HTTPException
from playwright.async_api import Error as PlaywrightError
from browser_service.models.actions import RenderRequest, RenderResponse, AuthenticateRequest, AuthenticateResponse
from browser_service.services.action_executor import execute_sequence, human_delay_after_navigation
from browser_service.services.cloudflare import wait_for_cloudflare
from browser_service.services.page_renderer import render_page
from shared.exceptions import PlatformError

router = APIRouter(tags=["render"])


@router.post("/render", response_model=RenderResponse)
async def render(body: RenderRequest, request: Request):
    mgr = request.app.state.session_manager
    session_id = None
    try:
        try:
            session_id = await mgr.create_session(
                headed_browser=body.headed_browser,
                stealth=body.stealth,
            )
        except PlaywrightError as exc:
            if "XServer" in str(exc) or "Missing X server" in str(exc):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "headed_browser requires a desktop display. Run browser-service on the host "
                        "machine, configure Docker with an X server, or set headed_browser=false."
                    ),
                ) from exc
            raise

        page = await mgr.get_page(session_id)
        use_stealth = body.stealth or body.headed_browser
        try:
            await _safe_goto(
                page,
                body.url,
                timeout_ms=body.timeout_ms,
                use_stealth=use_stealth,
                skip_cf_wait=bool(body.actions),
            )
        except PlatformError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

        if body.actions:
            try:
                await execute_sequence(page, body.actions, use_stealth=use_stealth)
            except PlatformError as exc:
                raise HTTPException(status_code=exc.status_code, detail=exc.detail)

        if use_stealth and not body.actions:
            try:
                await wait_for_cloudflare(page, min(90_000, body.timeout_ms))
            except PlatformError as exc:
                raise HTTPException(status_code=exc.status_code, detail=exc.detail)

        html, title = await render_page(page)
        return RenderResponse(html=html, url=page.url, title=title)
    finally:
        if session_id:
            await mgr.close_session(session_id)


async def _safe_goto(
    page,
    url: str,
    timeout_ms: int,
    retries: int = 3,
    use_stealth: bool = False,
    skip_cf_wait: bool = False,
) -> None:
    for attempt in range(1, retries + 1):
        try:
            await page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
            if use_stealth:
                await human_delay_after_navigation(page)
                if not skip_cf_wait:
                    await wait_for_cloudflare(page, min(90_000, timeout_ms))
            return
        except PlaywrightError as exc:
            if "ERR_CONNECTION_RESET" in str(exc) and attempt < retries:
                await asyncio.sleep(10 * attempt)
                continue
            raise
        except PlatformError:
            raise


@router.post("/authenticate", response_model=AuthenticateResponse)
async def authenticate(body: AuthenticateRequest, request: Request):
    mgr = request.app.state.session_manager
    session_id = await mgr.create_session()
    try:
        page = await mgr.get_page(session_id)
        await page.goto(body.site, timeout=30000, wait_until="domcontentloaded")

        username = body.credentials.get("username") or body.credentials.get("email", "")
        password = body.credentials.get("password", "")

        # Generic login heuristic — fill first username/email input and password input
        for sel in ["input[name='email']", "input[name='username']", "input[type='email']"]:
            try:
                await page.fill(sel, username, timeout=2000)
                break
            except Exception:
                continue

        for sel in ["input[name='password']", "input[type='password']"]:
            try:
                await page.fill(sel, password, timeout=2000)
                break
            except Exception:
                continue

        for sel in ["button[type='submit']", "input[type='submit']", "button:has-text('Login')", "button:has-text('Sign in')"]:
            try:
                await page.click(sel, timeout=3000)
                break
            except Exception:
                continue

        await page.wait_for_load_state("networkidle", timeout=15000)

        # Extract session cookies as token
        cookies = await page.context.cookies()
        token = ";".join(f"{c['name']}={c['value']}" for c in cookies[:5]) or "session-authenticated"
        return AuthenticateResponse(token=token, site=body.site)
    finally:
        await mgr.close_session(session_id)
