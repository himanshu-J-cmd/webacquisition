"""Attach OEM domain + username to acquisition HTTP responses and CloudWatch logs."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from fastapi import Request


def owner_fields(domain: str | None, username: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if domain:
        out["domain"] = domain
    if username:
        out["username"] = username
    return out


def resolve_scrape_owner(
    *,
    url: str,
    username: str | None = None,
    session_domain: str | None = None,
    session_username: str | None = None,
) -> tuple[str, str | None]:
    """Prefer session registry owner; fall back to URL host + request username."""
    domain = (session_domain or "").strip() or (urlparse(url).netloc or "").strip()
    user = (session_username or "").strip() or (username or "").strip() or None
    return domain, user


def resolve_owner_via_store(
    store: Any,
    *,
    url: str,
    username: str | None = None,
) -> tuple[str, str | None]:
    """Use browser-session store apex normalization when available (www/am share)."""
    if store is not None and hasattr(store, "normalize_owner"):
        domain, user = store.normalize_owner(url or "", username or "")
        return domain or (urlparse(url).netloc or "").strip(), (user or None)
    return resolve_scrape_owner(url=url, username=username)


def oem_username_from_credentials(credentials: dict[str, str] | None) -> str | None:
    if not credentials:
        return None
    for key in ("username", "user", "email", "login"):
        val = credentials.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def bind_scrape_identity(request: Request, domain: str | None, username: str | None) -> None:
    request.state.scrape_domain = domain or None
    request.state.scrape_username = username or None


def identity_from_request(request: Request) -> dict[str, str]:
    return owner_fields(
        getattr(request.state, "scrape_domain", None),
        getattr(request.state, "scrape_username", None),
    )


def merge_identity(body: dict[str, Any], request: Request) -> dict[str, Any]:
    """Add domain/username to an error/success payload when bound on the request."""
    for key, value in identity_from_request(request).items():
        body.setdefault(key, value)
    return body


def log_extra(domain: str | None, username: str | None, **more: Any) -> dict[str, Any]:
    extra: dict[str, Any] = {}
    if domain:
        extra["domain"] = domain
    if username:
        extra["username"] = username
    extra.update({k: v for k, v in more.items() if v is not None and v != ""})
    return extra
