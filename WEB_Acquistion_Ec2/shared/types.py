# Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
#
# PROPRIETARY AND CONFIDENTIAL
# This software is the exclusive property of MOTOR Information Systems and its
# affiliates. It is protected by copyright law and international treaties.
# Unauthorized reproduction, distribution, disclosure, reverse engineering, or
# use of this software, in whole or in part, without the prior written consent
# of MOTOR Information Systems is strictly prohibited.
#
# PRIVACY NOTICE
# This software may process data about vehicles, dealers, and end users in
# connection with its operation. All data handling must comply with the MOTOR
# Information Systems Privacy Policy and applicable privacy laws including GDPR,
# CCPA, and any other regulations in force in the jurisdiction of use. This
# software must not be deployed to collect, store, or transmit personal data
# without appropriate authorisation, data-processing agreements, and security
# controls. Data subjects retain rights of access, correction, deletion, and
# portability as required by applicable law.
#
# For licensing or privacy inquiries: legal@motorinformationsystems.com
from __future__ import annotations
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class CacheMode(str, Enum):
    normal = "normal"
    cache_only = "cache_only"
    skip_l1 = "skip_l1"
    skip_l2 = "skip_l2"
    skip_all = "skip_all"


class ActionType(str, Enum):
    click = "click"
    scroll = "scroll"
    type = "type"
    wait = "wait"
    navigate = "navigate"
    js_eval = "js_eval"
    screenshot = "screenshot"


class BrowserAction(BaseModel):
    type: ActionType
    selector: str | None = None
    selectors: list[str] | None = None
    text: str | None = None
    value: str | None = None
    x: int | None = None
    y: int | None = None
    script: str | None = None
    optional: bool = False
    expect_navigation: bool = False
    wait_until: str = "domcontentloaded"
    timeout_ms: int = 5000


class ScrapeRequest(BaseModel):
    url: str
    formats: list[str] = Field(default_factory=lambda: ["markdown"])
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")
    session_html: str | None = None
    actions: list[BrowserAction] = Field(default_factory=list)
    headed_browser: bool = False
    stealth: bool = False
    cache_mode: CacheMode = CacheMode.normal
    timeout_ms: int = 30000

    model_config = {"populate_by_name": True}


class CrawlRequest(BaseModel):
    seed_url: str
    include_paths: list[str] | None = None
    exclude_paths: list[str] | None = None
    per_domain_delay_ms: int = 1000
    max_pages: int = 100
    max_concurrency: int = 1
    cache_mode: CacheMode = CacheMode.normal


class ExtractedDocument(BaseModel):
    markdown: str | None = None
    html: str | None = None
    json_data: dict[str, Any] | None = None
    source_url: str
    fetched_at: str
    cached: bool = False
    cache_tier: str | None = None
    markdown_bytes: int | None = None
    html_bytes: int | None = None


class EnrichRequest(BaseModel):
    content: str
    prompt: str
    provider: str = "anthropic"
    model: str
    version: str = "1"
    cache_mode: CacheMode = CacheMode.normal


class EnrichResponse(BaseModel):
    result: str
    provider: str
    model: str
    cached: bool = False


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
