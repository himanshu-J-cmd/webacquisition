"""Orchestrator helpers for acquisition window enforcement.

Call ``enforce_acquisition_window_open`` at the start of live-fetch entrypoints:
``POST /scrape``, ``POST /scrape/sessions``, ``POST /crawl``, ``POST /api/discover``,
``POST /authenticate``.

Do **not** gate session cleanup (``DELETE /scrape/sessions*``, mark-authenticated),
health, enrich, or auth token routes — OEM session workflows must still release
owner locks after the scheduled purge.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from shared.acquisition_window import (
    AcquisitionWindowConfig,
    is_acquisition_window_closed,
    next_window_resume_at,
)
from shared.domain_policy import allow_off_hours, working_hours_override
from shared.exceptions import AcquisitionWindowClosedError


def window_config_from_settings(settings: Any) -> AcquisitionWindowConfig:
    return AcquisitionWindowConfig(
        enabled=settings.acquisition_window_enabled,
        timezone=settings.acquisition_window_timezone,
        purge_hour=settings.acquisition_window_purge_hour,
        purge_minute=settings.acquisition_window_purge_minute,
        resume_hour=settings.acquisition_window_resume_hour,
        resume_minute=settings.acquisition_window_resume_minute,
    )


def window_config_for_domain(settings: Any, domain: str | None = None) -> AcquisitionWindowConfig:
    """Global IST window, with optional per-domain override from DOMAIN_POLICIES."""
    config = window_config_from_settings(settings)
    policies_json = getattr(settings, "domain_policies", "") or ""
    override = working_hours_override(domain, policies_json)
    if not override:
        return config
    updates: dict[str, Any] = {}
    if "timezone" in override and override["timezone"]:
        updates["timezone"] = str(override["timezone"])
    for field in ("purge_hour", "purge_minute", "resume_hour", "resume_minute"):
        if field in override and override[field] is not None:
            updates[field] = int(override[field])
    return replace(config, **updates) if updates else config


def enforce_acquisition_window_open(settings: Any, domain: str | None = None) -> None:
    """Raise when scrapes/sessions must stop for the daily off-hours window."""
    policies_json = getattr(settings, "domain_policies", "") or ""
    if allow_off_hours(domain, policies_json):
        return
    config = window_config_for_domain(settings, domain)
    if not is_acquisition_window_closed(config):
        return
    resume_at = next_window_resume_at(config).isoformat()
    raise AcquisitionWindowClosedError(resume_at)
