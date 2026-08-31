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
