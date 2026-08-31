from fastapi import APIRouter, WebSocket, WebSocketDisconnect, HTTPException
import asyncio
import json

router = APIRouter(prefix="/api/monitor", tags=["monitoring"])


@router.get("/health")
async def health_check(ctx):
    """Get current monitoring metrics snapshot."""
    metrics = ctx.monitoring_handler.get_current_metrics()
    return metrics


@router.get("/history")
async def metrics_history(ctx):
    """Get metric history for graphing."""
    history = ctx.monitoring_handler.get_history()
    return {"history": history}


@router.get("/errors")
async def error_summary(ctx):
    """Get error summary by type."""
    summary = ctx.monitoring_handler.get_error_summary()
    return {"error_summary": summary}


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, ctx):
    """WebSocket endpoint for real-time metric streaming to dashboard."""
    await websocket.accept()

    try:
        while True:
            # Get current metrics
            metrics = ctx.monitoring_handler.get_current_metrics()

            # Send to client
            await websocket.send_json(metrics)

            # Wait before next update (2.5 second interval)
            await asyncio.sleep(2.5)

    except WebSocketDisconnect:
        ctx.logger.info("Dashboard client disconnected")
    except Exception as e:
        ctx.logger.error(f"WebSocket error: {e}")
        try:
            await websocket.close(code=1011, reason=str(e))
        except:
            pass
