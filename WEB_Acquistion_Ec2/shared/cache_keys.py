import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

_PATH_UNSAFE = re.compile(r"[/\\:\0]")


def current_cache_period() -> str:
    """UTC month-year folder segment, e.g. ``jun-2026``."""
    return datetime.now(timezone.utc).strftime("%b-%Y").lower()


def sanitize_path_segment(value: str) -> str:
    """Make a cache_context field safe as a single S3/local path segment."""
    cleaned = _PATH_UNSAFE.sub("_", str(value).strip())
    return cleaned or "_"


def normalize_cache_context(cache_context: dict[str, Any] | None) -> dict[str, Any] | None:
    """Stable, JSON-serializable context for L1 keys (sorted recursively)."""
    if not cache_context:
        return None
    return json.loads(json.dumps(cache_context, sort_keys=True, default=str))


def resolve_cache_context(
    raw_body: dict[str, Any] | None,
    *,
    parsed_context: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Resolve OEM step identity from parsed model or raw proxy JSON."""
    for candidate in (parsed_context, (raw_body or {}).get("cache_context")):
        if not isinstance(candidate, dict):
            continue
        normalized = normalize_cache_context(candidate)
        if normalized:
            return normalized
    return None


def l1_key(
    url: str,
    params: dict[str, Any],
    action_hash: str = "",
    cache_context: dict[str, Any] | None = None,
) -> str:
    """
    Build the L1 cache storage key.

    When ``cache_context`` is present, return a readable path:
    ``{oem}/{cache_period}/{make}/…/{node_id}_{step_id}.json``.
    Action scripts are omitted so wait/ms/script churn does not cause false misses.
    Without context, fall back to url + params + action_hash (legacy hash).
    """
    ctx = normalize_cache_context(cache_context)
    if ctx:
        return l1_storage_path(ctx)
    payload: dict[str, Any] = {
        "url": url,
        "params": params,
        "action_hash": action_hash or "",
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()


def _structured_path_segments(ctx: dict[str, Any]) -> set[str]:
    """Sanitized identity segments already present in the key prefix."""
    segments: set[str] = set()
    for field in ("oem", "make", "model", "year", "engine", "group"):
        val = ctx.get(field)
        if val not in (None, ""):
            segments.add(sanitize_path_segment(str(val)))
    return segments


def _append_tree_path(parts: list[str], ctx: dict[str, Any]) -> None:
    """Append TOC tree segments from ``path``, skipping vehicle identity duplicates."""
    path = ctx.get("path")
    if not path:
        return
    skip = _structured_path_segments(ctx)
    items = path if isinstance(path, list) else [path]
    for item in items:
        if item in (None, ""):
            continue
        segment = sanitize_path_segment(str(item))
        if segment not in skip:
            parts.append(segment)


def l1_storage_path(cache_context: dict[str, Any]) -> str:
    """S3/local path from OEM cache_context (month-year partition, no day)."""
    ctx = normalize_cache_context(cache_context) or {}
    parts: list[str] = [
        sanitize_path_segment(ctx.get("oem") or "unknown"),
        sanitize_path_segment(ctx.get("cache_period") or current_cache_period()),
    ]
    for field in ("make", "model", "year", "engine", "group"):
        val = ctx.get(field)
        if val not in (None, ""):
            parts.append(sanitize_path_segment(str(val)))
    _append_tree_path(parts, ctx)
    node_id = sanitize_path_segment(str(ctx.get("node_id") or "node"))
    step_id = sanitize_path_segment(str(ctx.get("step_id") or "step"))
    filename = f"{node_id}_{step_id}"
    page = ctx.get("page")
    if page is not None:
        filename += f"_p{int(page)}"
    parts.append(f"{filename}.json")
    return "/".join(parts)


def l2_key(provider: str, model: str, version: str, prompt: str, content: str) -> str:
    payload = json.dumps({"prompt": prompt, "content": content}, sort_keys=True)
    content_hash = hashlib.sha256(payload.encode()).hexdigest()
    return f"{provider}/{model}/{version}/{content_hash}.json"


def action_hash(actions: list[dict[str, Any]]) -> str:
    payload = json.dumps(actions, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]
