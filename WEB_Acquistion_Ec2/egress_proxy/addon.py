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
"""mitmproxy addon — entry point.

Wired into mitmdump via: mitmdump -s addon.py --listen-port 8080

Responsibilities:
  request hook  — enforce per-domain rate limits; reject with 430 on excess.
                  Reject with 531 if domain is already blocked (prior 429 seen).
  response hook — detect 429 from any request type; convert to 531 and hard-stop.
  Static assets — exempt from rate limiting but still logged.
"""
import json
import logging
import redis
from mitmproxy import http, ctx
from egress_proxy.config import get_settings
from egress_proxy.rate_limiter import RateLimiter
from egress_proxy.response_handler import handle_429, is_domain_blocked
from egress_proxy.domain_rules import is_static_resource, extract_domain

logger = logging.getLogger("egress-proxy")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


class EgressAddon:
    def __init__(self):
        settings = get_settings()
        self._rate_limit_enabled = settings.rate_limit_enabled
        self._target_429_block_enabled = settings.target_429_block_enabled
        self._redis = redis.from_url(settings.redis_url, decode_responses=False)
        self._rate_limiter = RateLimiter(self._redis)
        limits = settings.get_limits()
        self._limits = limits
        for domain, cfg in limits.items():
            self._rate_limiter.configure_domain(
                domain,
                rps=float(cfg.get("requests_per_second", 1.0)),
                burst=int(cfg.get("burst", 3)),
            )

    def request(self, flow: http.HTTPFlow) -> None:
        url = flow.request.pretty_url
        domain = extract_domain(url)

        # Always log
        logger.info("OUT %s %s", flow.request.method, url)

        # If domain already blocked by a prior 429, reject immediately with 531
        if self._target_429_block_enabled and domain and is_domain_blocked(self._redis, domain):
            flow.response = http.Response.make(
                531,
                json.dumps({"error": f"Domain {domain} is blocked (prior 429 detected)"}),
                {"Content-Type": "application/json", "x-platform-status": "target-blocked"},
            )
            return

        # Static resources skip rate limiting
        if is_static_resource(url):
            return

        # Rate limit check
        if self._rate_limit_enabled and domain and self._should_rate_limit(domain):
            self._configure_wildcard_limit(domain)
            allowed = self._rate_limiter.check_and_consume(domain)
        else:
            allowed = True

        if not allowed:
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

        if self._target_429_block_enabled and status == 429:
            logger.warning("429 detected for %s — issuing hard stop", domain)
            handle_429(flow, self._redis, domain)

    def _should_rate_limit(self, domain: str) -> bool:
        return domain in self._limits or "*" in self._limits

    def _configure_wildcard_limit(self, domain: str) -> None:
        if domain in self._limits or "*" not in self._limits:
            return
        cfg = self._limits["*"]
        self._rate_limiter.configure_domain(
            domain,
            rps=float(cfg.get("requests_per_second", 1.0)),
            burst=int(cfg.get("burst", 3)),
        )


addons = [EgressAddon()]
