from __future__ import annotations
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field, model_validator


class CacheMode(str, Enum):
    normal = "normal"
    cache_only = "cache_only"
    skip_l1 = "skip_l1"
    skip_l2 = "skip_l2"
    skip_all = "skip_all"
    # Always execute live; still write L1. Use for SPA session actions that must
    # mutate the browser while archiving HTML for later cache_only replay.
    write_only = "write_only"


class ActionType(str, Enum):
    click = "click"
    scroll = "scroll"
    type = "type"
    wait = "wait"
    js_eval = "js_eval"
    screenshot = "screenshot"


class BrowserAction(BaseModel):
    type: ActionType
    selector: str | None = None
    value: str | None = None
    x: int | None = None
    y: int | None = None
    script: str | None = None
    timeout_ms: int = 5000


class ScrapeRequest(BaseModel):
    url: str
    formats: list[str] = Field(default_factory=lambda: ["markdown"])
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")
    session_html: str | None = None
    # Crawl4AI session reuse (in-memory, within the orchestrator process)
    session_id: str | None = None
    # OEM login username (optional on scrape; taken from session registry when session_id set)
    username: str | None = None
    # Phase-2 follow-up: run actions on the live session tab without page.goto()
    skip_navigation: bool = False
    actions: list[BrowserAction] = Field(default_factory=list)
    cache_mode: CacheMode = CacheMode.normal
    # Opaque OEM step identity (path/node/vehicle/…). When set, L1 keys by this
    # instead of hashing brittle action scripts — avoids subcategory collisions.
    cache_context: dict[str, Any] | None = None
    # Optional per-request L1 TTL override (seconds). None → orchestrator default.
    cache_ttl_seconds: int | None = Field(default=None, ge=1)
    timeout_ms: int = 30000
    browser_mode: str = "default"  # "default" | "stealth" | "undetected"
    headless: bool | None = None   # None = use service default
    enable_stealth: bool = False
    # Crawl4AI post-action wait (e.g. "css:#navGrid a"). Empty string disables wait.
    wait_for: str | None = None
    # Include Playwright context cookies (incl. HttpOnly) in the scrape response.
    export_cookies: bool = False
    # Cumulative active scrape time per session_id (0 disables mandatory rest).
    acquisition_session_max_seconds: int = 3600
    acquisition_pause_min_seconds: int = 300
    acquisition_pause_max_seconds: int = 900
    # Set by orchestrator when session is not yet authenticated (OEM login/CAPTCHA).
    login_phase: bool = False

    model_config = {"populate_by_name": True}

    @model_validator(mode="after")
    def validate_acquisition_pause(self) -> ScrapeRequest:
        if self.acquisition_session_max_seconds == 0:
            return self
        if self.acquisition_pause_min_seconds > self.acquisition_pause_max_seconds:
            raise ValueError(
                f"acquisition_pause_min_seconds ({self.acquisition_pause_min_seconds}) must be <= "
                f"acquisition_pause_max_seconds ({self.acquisition_pause_max_seconds})"
            )
        return self


class CrawlRequest(BaseModel):
    seed_url: str
    # Optional OEM login username — echoed on responses / logs (same identity as scrape sessions)
    username: str | None = None
    include_paths: list[str] | None = None
    exclude_paths: list[str] | None = None
    delay_min_seconds: float = 5.0
    delay_max_seconds: float = 20.0
    per_domain_delay_ms: int = 0
    max_pages: int = 100
    max_concurrency: int = 1
    cache_mode: CacheMode = CacheMode.normal
    stream: bool = False
    webhook_url: str | None = None
    webhook_secret: str | None = None
    acquisition_session_max_seconds: int = 3600
    acquisition_pause_min_seconds: int = 300
    acquisition_pause_max_seconds: int = 900

    @model_validator(mode="after")
    def validate_pacing(self) -> CrawlRequest:
        if self.delay_min_seconds > self.delay_max_seconds:
            raise ValueError(
                f"delay_min_seconds ({self.delay_min_seconds}) must be <= "
                f"delay_max_seconds ({self.delay_max_seconds})"
            )
        if self.delay_min_seconds < 0 or self.delay_max_seconds < 0:
            raise ValueError("delay_min_seconds and delay_max_seconds must be non-negative")
        if self.acquisition_session_max_seconds == 0:
            return self
        if self.acquisition_pause_min_seconds > self.acquisition_pause_max_seconds:
            raise ValueError(
                f"acquisition_pause_min_seconds ({self.acquisition_pause_min_seconds}) must be <= "
                f"acquisition_pause_max_seconds ({self.acquisition_pause_max_seconds})"
            )
        return self


class ExtractedDocument(BaseModel):
    markdown: str | None = None
    html: str | None = None
    json_data: dict[str, Any] | list[Any] | None = None
    source_url: str
    fetched_at: str
    cached: bool = False
    cache_tier: str | None = None
    # js_eval return values (one entry per action; None when action returns void).
    action_results: list[str | None] | None = None
    # Playwright cookies from the live session tab (includes HttpOnly).
    session_cookies: list[dict[str, Any]] | None = None
    cookie_header: str | None = None


class EnrichRequest(BaseModel):
    content: str
    prompt: str
    provider: str = "anthropic"
    model: str
    version: str = "1"
    cache_mode: CacheMode = CacheMode.normal
    oem: str = "unknown"


class EnrichResponse(BaseModel):
    result: str
    provider: str
    model: str
    cached: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class TokenUsageRecord(BaseModel):
    usage_id: str
    created_at: str
    ttl: int
    oem: str
    user_id: str
    username: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    provider: str
    model: str
    operation: str
    status: str
    environment: str
    service: str
    request_id: str

    def to_dynamo_item(self) -> dict[str, str | int]:
        return self.model_dump()


class AuthRequest(BaseModel):
    site: str
    credentials: dict[str, str]


class CrawlJob(BaseModel):
    job_id: str
    seed_url: str
    status: str = "pending"
    total_pages: int = 0
    completed_pages: int = 0
    failed_pages: int = 0
    pages: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str
    error: str | None = None
    webhook_url: str | None = None
    webhook_secret: str | None = None
    acquisition_sessions_completed: int = 0
    last_paused_at: str | None = None
    last_pause_duration_seconds: float | None = None
