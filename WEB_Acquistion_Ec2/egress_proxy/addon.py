"""mitmproxy addon — entry point.

Wired into mitmdump via: mitmdump -s addon.py --listen-port 8080

Responsibilities:
  request hook  — enforce per-domain rate limits; reject with 430 on excess.
                  Reject with 531 if domain is already blocked (prior 429 seen).
  response hook — detect 429 / anti-bot HTML; convert to 531 and hard-stop.
  Static assets — exempt from rate limiting but still logged.
"""
import json
import logging
import redis
from mitmproxy import http, ctx
from egress_proxy.config import get_settings
from egress_proxy.rate_limiter import RateLimiter
from egress_proxy.response_handler import inspect_upstream_response, is_domain_blocked
from egress_proxy.domain_rules import is_static_resource, is_proxy_health_probe, extract_domain
from shared.domain_block import (
    ACQ_PRIMARY_DOMAIN_HEADER,
    ACQ_SESSION_HEADER,
    domain_blocked_payload,
    get_block_reason_sync,
    is_interactive_exempt_sync,
)

logger = logging.getLogger("egress-proxy")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


class EgressAddon:
    def __init__(self):
        settings = get_settings()
        self._redis = redis.from_url(settings.redis_url, decode_responses=False)
        self._rate_limiter = RateLimiter(self._redis)
        limits = settings.get_limits()
        for domain, cfg in limits.items():
            self._rate_limiter.configure_domain(
                domain,
                rps=float(cfg.get("requests_per_second", 1.0)),
                burst=int(cfg.get("burst", 3)),
            )

    def request(self, flow: http.HTTPFlow) -> None:
        url = flow.request.pretty_url
        domain = extract_domain(url)

        # Capture the orchestrator's session tag, then strip it so the target
        # site never sees this internal header.
        session_id = flow.request.headers.pop(ACQ_SESSION_HEADER, None)
        if session_id:
            flow.metadata["acq_session_id"] = session_id

        primary_domain = flow.request.headers.pop(ACQ_PRIMARY_DOMAIN_HEADER, None)
        if primary_domain:
            flow.metadata["acq_primary_domain"] = primary_domain

        referer = flow.request.headers.get("Referer") or flow.request.headers.get("referer")
        if referer:
            flow.metadata["referer"] = referer

        # Always log
        logger.info("OUT %s %s", flow.request.method, url)

        # If domain already blocked by a prior 429, reject immediately with 531
        # (skip during OEM interactive login — CAPTCHA / credential flows).
        if domain and is_domain_blocked(self._redis, domain):
            if not is_interactive_exempt_sync(self._redis, domain):
                reason = get_block_reason_sync(self._redis, domain)
                flow.response = http.Response.make(
                    531,
                    json.dumps(domain_blocked_payload(domain, reason)),
                    {"Content-Type": "application/json", "x-platform-status": "target-blocked"},
                )
                return

        # Health probes (GET http://egress-proxy:8080/) have no upstream target — answer here
        # so mitmproxy does not log "destination unknown" or return 430.
        if is_proxy_health_probe(url):
            flow.response = http.Response.make(
                200,
                b"ok",
                {"Content-Type": "text/plain", "x-egress-proxy": "health"},
            )
            return

        # Static resources skip rate limiting
        if is_static_resource(url):
            return

        # Rate limit check
        if domain and not self._rate_limiter.check_and_consume(domain):
            flow.response = http.Response.make(
                430,
                json.dumps({"error": f"Per-domain rate limit exceeded for {domain}"}),
                {"Content-Type": "application/json"},
            )

    def response(self, flow: http.HTTPFlow) -> None:
        if flow.response is None:
            return

        url = flow.request.pretty_url
        domain = extract_domain(url)
        status = flow.response.status_code

        logger.info("IN  %s %s -> %d", flow.request.method, url, status)

        inspect_static = is_static_resource(url)
        if inspect_upstream_response(
            flow,
            self._redis,
            domain,
            inspect_body=not inspect_static or status in (403, 429, 503),
            session_id=flow.metadata.get("acq_session_id"),
            primary_domain=flow.metadata.get("acq_primary_domain"),
            referer=flow.metadata.get("referer"),
        ):
            logger.warning("Anti-bot block for %s (HTTP %s) — issuing hard stop", domain, status)


addons = [EgressAddon()]
