from pydantic import BaseModel
from shared.types import ExtractedDocument, EnrichResponse, CrawlJob


class ScrapeResponse(BaseModel):
    status: str = "ok"
    document: ExtractedDocument
    # OEM owner identity (orchestrator attaches these on every scrape)
    domain: str | None = None
    username: str | None = None


class CrawlStartResponse(BaseModel):
    status: str = "accepted"
    job_id: str
    domain: str | None = None
    username: str | None = None


class CrawlStatusResponse(BaseModel):
    job: CrawlJob


class AuthResponse(BaseModel):
    status: str = "ok"
    site: str
    message: str = "Authentication successful"
    domain: str | None = None
    username: str | None = None


class ErrorResponse(BaseModel):
    status: str = "error"
    code: int
    detail: str
    holder_job_id: str | None = None
    limit: int | None = None
    used: int | None = None
    domain: str | None = None
    username: str | None = None
    session_id: str | None = None
    acquisition_window_closed: bool | None = None
    window_resume_at: str | None = None
    acquisition_paused: bool | None = None
    retry_after_seconds: float | None = None
    block_reason: str | None = None
    block_type: str | None = None
    session_lost: bool | None = None


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = "platform-api"


class AdminKeyResponse(BaseModel):
    api_key: str
    quota: int


class AdminUsageResponse(BaseModel):
    api_key: str
    used: int
    limit: int
    remaining: int
