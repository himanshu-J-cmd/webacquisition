"""Helpers for surfacing orchestrator error bodies through platform-api."""

from __future__ import annotations

import httpx
from fastapi import HTTPException


def upstream_error_detail(resp: httpx.Response, *, max_upstream_text: int = 2000) -> dict | list | str:
    """Parse orchestrator error JSON; preserve plain-text crash bodies as upstream_text."""
    try:
        return resp.json()
    except ValueError:
        text = (resp.text or "").strip()
        if text:
            return {
                "status": "error",
                "code": resp.status_code,
                "detail": "Upstream returned non-JSON error response",
                "upstream_text": text[:max_upstream_text],
            }
        return {
            "status": "error",
            "code": resp.status_code,
            "detail": "Upstream returned empty non-JSON error response",
        }


def raise_upstream_http_error(resp: httpx.Response) -> None:
    """Raise HTTPException with orchestrator status and parsed detail."""
    raise HTTPException(status_code=resp.status_code, detail=upstream_error_detail(resp))
