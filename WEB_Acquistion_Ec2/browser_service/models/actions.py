from pydantic import BaseModel
from shared.types import BrowserAction


class RenderRequest(BaseModel):
    url: str
    actions: list[BrowserAction] = []
    timeout_ms: int = 30000
    browser_mode: str = "default"
    headless: bool | None = None
    enable_stealth: bool = False
    # Caller's scrape session, stamped on outbound traffic so an egress-proxy
    # target block names the acquisition session rather than this ephemeral render.
    acq_session_id: str | None = None


class RenderResponse(BaseModel):
    html: str
    url: str
    title: str | None = None


class SessionActionRequest(BaseModel):
    session_id: str
    action: BrowserAction


class SessionActionResponse(BaseModel):
    session_id: str
    result: str | None = None
    html: str | None = None


class AuthenticateRequest(BaseModel):
    site: str
    credentials: dict[str, str]


class AuthenticateResponse(BaseModel):
    token: str
    site: str
