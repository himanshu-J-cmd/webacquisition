from fastapi import APIRouter, Request, HTTPException
from browser_service.models.actions import RenderRequest, RenderResponse, AuthenticateRequest, AuthenticateResponse
from browser_service.services.action_executor import execute_sequence
from browser_service.services.page_renderer import render_page
from shared.exceptions import PlatformError

router = APIRouter(tags=["render"])


@router.post("/render", response_model=RenderResponse)
async def render(body: RenderRequest, request: Request):
    mgr = request.app.state.session_manager
    session_id = await mgr.create_session(
        headless=body.headless,
        browser_mode=body.browser_mode,
        enable_stealth=body.enable_stealth,
        acq_session_id=body.acq_session_id,
    )
    try:
        async with mgr.use_page(session_id) as page:
            await page.goto(body.url, timeout=body.timeout_ms, wait_until="domcontentloaded")

            if body.actions:
                try:
                    await execute_sequence(page, body.actions)
                except PlatformError as exc:
                    raise HTTPException(status_code=exc.status_code, detail=exc.detail)

            html, title = await render_page(page)
            return RenderResponse(html=html, url=page.url, title=title)
    finally:
        await mgr.close_session(session_id)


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
