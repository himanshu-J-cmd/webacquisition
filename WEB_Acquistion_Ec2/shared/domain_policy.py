"""Per-domain acquisition policy (allow + pacing + egress metadata + working hours).

Source of truth in git: ``infra/lib/config/oem-domain-policy.ts``.
Orchestrator reads ``DOMAIN_POLICIES`` JSON when present; otherwise uses global
pacing / window settings so existing ALLOWED_DOMAINS-only deploys keep working.
"""
from __future__ import annotations

import fnmatch
import json
from functools import lru_cache
from typing import Any
from urllib.parse import urlparse

ACTION_PACING_FLOOR_SECONDS = 5.0


def host_from_url(url: str | None) -> str:
    if not url:
        return ""
    raw = url.strip()
    if "://" not in raw:
        raw = f"https://{raw}"
    return (urlparse(raw).netloc or "").strip().lower()


@lru_cache(maxsize=8)
def parse_domain_policies(policies_json: str) -> dict[str, dict[str, Any]]:
    if not (policies_json or "").strip():
        return {}
    try:
        parsed = json.loads(policies_json)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for key, value in parsed.items():
        if isinstance(key, str) and isinstance(value, dict):
            out[key.strip().lower()] = value
    return out


def match_domain_policy(
    host: str | None,
    policies: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Exact host first, then longest glob (``*.example.com``)."""
    domain = (host or "").strip().lower()
    if not domain or not policies:
        return {}
    if domain in policies:
        return policies[domain]
    matches: list[tuple[int, dict[str, Any]]] = []
    for pattern, policy in policies.items():
        if "*" not in pattern and not pattern.startswith("^"):
            continue
        if fnmatch.fnmatch(domain, pattern):
            matches.append((len(pattern), policy))
    if not matches:
        return {}
    matches.sort(key=lambda item: item[0], reverse=True)
    return matches[0][1]


def _clamp_action_interval(minimum: float, signed_off: bool) -> float:
    if minimum < 0:
        minimum = 0.0
    if minimum < ACTION_PACING_FLOOR_SECONDS and not signed_off:
        return ACTION_PACING_FLOOR_SECONDS
    return minimum


def resolve_action_pacing(
    host: str | None,
    *,
    policies_json: str = "",
    default_min: float = ACTION_PACING_FLOOR_SECONDS,
    default_max: float = 6.0,
) -> tuple[float, float]:
    """Return (min, max) action interval seconds, never below 5s without sign-off."""
    policy = match_domain_policy(host, parse_domain_policies(policies_json))
    signed_off = bool(policy.get("pacing_below_floor_signed_off"))
    raw_min = policy.get("min_action_interval_seconds", default_min)
    raw_max = policy.get("max_action_interval_seconds", default_max)
    minimum = float(default_min if raw_min is None else raw_min)
    maximum = float(default_max if raw_max is None else raw_max)
    minimum = _clamp_action_interval(minimum, signed_off)
    if maximum < minimum:
        maximum = minimum
    return minimum, maximum


def allow_off_hours(host: str | None, policies_json: str = "") -> bool:
    policy = match_domain_policy(host, parse_domain_policies(policies_json))
    override = policy.get("working_hours_override") or {}
    if not isinstance(override, dict):
        return False
    return bool(override.get("allow_off_hours"))


def working_hours_override(host: str | None, policies_json: str = "") -> dict[str, Any]:
    policy = match_domain_policy(host, parse_domain_policies(policies_json))
    override = policy.get("working_hours_override") or {}
    return override if isinstance(override, dict) else {}
