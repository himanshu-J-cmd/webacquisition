from fastapi import APIRouter, Request, Depends, HTTPException
from datetime import datetime

from orchestrator.enterprise import Permission
from orchestrator.dependencies import require_permission

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("/logs")
async def get_audit_logs(
    request: Request,
    limit: int = 100,
    offset: int = 0,
    current_user: tuple = Depends(require_permission(Permission.AUDIT_READ)),
):
    """Get paginated audit logs in global sequence order."""
    ctx = request.app.state

    try:
        result = await ctx.audit_logger.get_all_logs(limit=limit, offset=offset)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to retrieve audit logs: {str(e)}")

    return {
        "records": result["logs"],
        "total": result["total"],
        "offset": offset,
        "limit": limit,
    }


@router.get("/verify")
async def verify_audit_chain(
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.AUDIT_READ)),
):
    """Verify audit trail chain integrity."""
    ctx = request.app.state

    try:
        integrity_ok = await ctx.audit_logger.verify_chain_integrity()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to verify chain: {str(e)}")

    return {
        "integrity": integrity_ok,
        "checked_at": datetime.utcnow().isoformat(),
    }
