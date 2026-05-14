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
import httpx
from shared.exceptions import (
    TargetBlockedError,
    FirecrawlUnavailableError,
    RateLimitError,
    PlatformError,
)


def map_upstream_error(exc: Exception, domain: str = "") -> PlatformError:
    if isinstance(exc, PlatformError):
        return exc

    if isinstance(exc, httpx.TimeoutException):
        return TargetBlockedError(f"Request to {domain} timed out")

    if isinstance(exc, (httpx.ConnectError, httpx.RemoteProtocolError)):
        return FirecrawlUnavailableError(str(exc))

    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 429:
            return TargetBlockedError(f"429 from {domain}")
        if status in (401, 403):
            from shared.exceptions import AuthRefreshError
            return AuthRefreshError(domain)
        if status >= 500:
            return FirecrawlUnavailableError(f"upstream {status}")

    return TargetBlockedError(str(exc))
