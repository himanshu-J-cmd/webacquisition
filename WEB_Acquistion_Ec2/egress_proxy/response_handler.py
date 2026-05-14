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
"""Intercepts upstream responses.

On 429: converts the response to HTTP 531 and sets a flag in Redis
so the platform can detect the hard stop.
"""
import json
import redis
from mitmproxy.http import HTTPFlow


BLOCKED_KEY_PREFIX = "domain_blocked:"


def handle_429(flow: HTTPFlow, redis_client: redis.Redis, domain: str) -> None:
    redis_client.set(f"{BLOCKED_KEY_PREFIX}{domain}", "1", ex=300)
    flow.response.status_code = 531
    flow.response.headers["x-platform-status"] = "target-blocked"
    flow.response.content = json.dumps({
        "error": "Target site rate-limited (429 detected). Platform issued hard stop.",
        "domain": domain,
    }).encode()


def is_domain_blocked(redis_client: redis.Redis, domain: str) -> bool:
    return bool(redis_client.get(f"{BLOCKED_KEY_PREFIX}{domain}"))
