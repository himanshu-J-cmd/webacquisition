from pydantic import BaseModel
from datetime import datetime


class SessionInfo(BaseModel):
    session_id: str
    created_at: datetime
    last_active: datetime
    url: str | None = None
    status: str = "active"
