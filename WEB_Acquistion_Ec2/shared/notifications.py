"""Best-effort operational alerts via AWS SNS.

Used to email on-call when a Cloudflare hard block is detected. Publishing is
strictly best-effort: any failure here is logged and swallowed so it never
interrupts the acquisition pipeline. Configure with:

    ALERT_SNS_TOPIC_ARN   SNS topic ARN that has an email subscription
    AWS_REGION            (or AWS_DEFAULT_REGION) region of the topic

If ALERT_SNS_TOPIC_ARN is unset, alerts are logged only.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

from shared.domain_block import classify_block_reason

logger = logging.getLogger("notifications")


def _topic_arn() -> str:
    return os.getenv("ALERT_SNS_TOPIC_ARN", "").strip()


def _region() -> str:
    return os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "us-east-1"


def _explain_reason(reason: str | None) -> str:
    """Translate the technical block reason into a plain-English sentence."""
    r = (reason or "").lower()
    if "rate-limit" in r or "429" in r:
        return "The target site rate-limited the platform (HTTP 429)."
    if "cloudflare" in r:
        return "The target site's Cloudflare protection challenged or blocked the request."
    if "akamai" in r:
        return "The target site's Akamai bot protection blocked the request."
    if "perimeterx" in r:
        return "The target site's PerimeterX bot protection blocked the request."
    if "datadome" in r:
        return "The target site's DataDome bot protection blocked the request."
    if "imperva" in r or "incapsula" in r:
        return "The target site's Imperva/Incapsula WAF blocked the request."
    if "sucuri" in r:
        return "The target site's Sucuri firewall blocked the request."
    if "403" in r:
        return "The target site refused the request as a suspected bot (HTTP 403)."
    if "503" in r or "possible waf block" in r or "edge error" in r:
        return "The target site's protection returned a server-error block page (HTTP 5xx)."
    return "The target site blocked the request (anti-bot or rate-limit protection)."


def _build_alert(
    domain: str,
    reason: str,
    *,
    status_code: int | None,
    session_id: str | None,
    service: str,
) -> tuple[str, str]:
    block_type = classify_block_reason(reason)
    subject = f"[CRITICAL] {domain} blocked: {reason}"[:100]
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        f"CRITICAL: Domain '{domain}' was blocked (HTTP 531).",
        "",
        f"Detection reason: {reason}",
        f"Block type:       {block_type}",
        f"Summary:          {_explain_reason(reason)}",
        "",
        f"Domain:           {domain}",
        f"Detected by:      {service}",
        f"Time:             {when}",
    ]
    lines.append(f"HTTP status:      {status_code if status_code is not None else 'none'}")
    lines.append(f"Session ID:       {session_id or 'none'}")
    lines += [
        "",
        f"Impact: acquisition for '{domain}' is now stopped (HTTP 531) until an admin",
        "releases the block:",
        f"    POST /admin/locks/{domain}/release   (header: X-API-Key: <admin-key>)",
    ]
    return subject, "\n".join(lines)


def send_cloudflare_alert_sync(
    domain: str,
    reason: str,
    *,
    status_code: int | None = None,
    session_id: str | None = None,
    service: str = "unknown",
) -> bool:
    """Publish a target-block alert to SNS. Returns True on publish."""
    arn = _topic_arn()
    if not arn:
        logger.warning(
            "Target-block alert (SNS not configured; set ALERT_SNS_TOPIC_ARN): "
            "domain=%s service=%s reason=%s",
            domain, service, reason,
        )
        return False
    subject, message = _build_alert(
        domain, reason, status_code=status_code, session_id=session_id, service=service
    )
    try:
        import boto3

        client = boto3.client("sns", region_name=_region())
        client.publish(TopicArn=arn, Subject=subject, Message=message)
        logger.info("Target-block SNS alert published domain=%s reason=%s service=%s", domain, reason, service)
        return True
    except Exception as exc:  # best-effort: never break the pipeline
        logger.error("Failed to publish target-block SNS alert domain=%s reason=%s: %s", domain, reason, exc)
        return False


async def send_cloudflare_alert(
    domain: str,
    reason: str,
    *,
    status_code: int | None = None,
    session_id: str | None = None,
    service: str = "unknown",
) -> bool:
    """Async wrapper — runs the blocking SNS publish in a worker thread."""
    import asyncio

    return await asyncio.to_thread(
        send_cloudflare_alert_sync,
        domain,
        reason,
        status_code=status_code,
        session_id=session_id,
        service=service,
    )
