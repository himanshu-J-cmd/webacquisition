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
class PlatformError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class UnauthorizedError(PlatformError):
    def __init__(self, detail: str = "Missing or invalid API key"):
        super().__init__(401, detail)


class DomainLockError(PlatformError):
    def __init__(self, holder_job_id: str, domain: str):
        self.holder_job_id = holder_job_id
        super().__init__(409, f"Domain '{domain}' locked by job {holder_job_id}")


class QuotaExceededError(PlatformError):
    def __init__(self, limit: int, used: int):
        self.limit = limit
        self.used = used
        super().__init__(430, f"Quota exceeded: {used}/{limit} requests used")


class RateLimitError(PlatformError):
    def __init__(self, domain: str):
        super().__init__(430, f"Per-domain rate limit exceeded for {domain}")


class TargetBlockedError(PlatformError):
    def __init__(self, detail: str = "Target site unavailable or blocking"):
        super().__init__(531, detail)


class FirecrawlUnavailableError(PlatformError):
    def __init__(self, upstream_detail: str = ""):
        self.upstream_detail = upstream_detail
        super().__init__(503, "Extraction service temporarily unavailable")


class CacheMissError(PlatformError):
    def __init__(self, key: str):
        super().__init__(404, f"Cache miss in cache_only mode for key: {key}")


class SessionExpiredError(PlatformError):
    def __init__(self, session_id: str):
        super().__init__(410, f"Browser session '{session_id}' has expired")


class AuthRefreshError(PlatformError):
    def __init__(self, site: str):
        super().__init__(502, f"Authentication refresh failed for site: {site}")
