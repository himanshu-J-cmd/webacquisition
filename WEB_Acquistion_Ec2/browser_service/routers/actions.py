from fastapi import APIRouter, Request, HTTPException
from browser_service.models.actions import SessionActionRequest, SessionActionResponse
from browser_service.services.action_executor import execute_action
from shared.exceptions import SessionExpiredError, PlatformError

router = APIRouter(prefix="/actions", tags=["actions"])


@router.post("")
async def run_action(body: SessionActionRequest, request: Request) -> SessionActionResponse:
    mgr = request.app.state.session_manager
    try:
        async with mgr.use_page(body.session_id) as page:
            try:
                result = await execute_action(page, body.action)
            except PlatformError as exc:
                raise HTTPException(status_code=exc.status_code, detail=exc.detail)

            html = await page.content() if body.action.type in ("click", "scroll", "type") else None
            return SessionActionResponse(session_id=body.session_id, result=result, html=html)
    except SessionExpiredError as exc:
        raise HTTPException(status_code=410, detail=exc.detail)
