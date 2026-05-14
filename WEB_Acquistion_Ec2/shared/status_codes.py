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
from enum import IntEnum


class PlatformStatus(IntEnum):
    UNAUTHORIZED = 401
    DOMAIN_LOCK_CONFLICT = 409
    PLATFORM_THROTTLE = 430
    TARGET_BLOCKED = 531
    FIRECRAWL_UNAVAILABLE = 503


MESSAGES = {
    PlatformStatus.UNAUTHORIZED: "Missing or invalid API key",
    PlatformStatus.DOMAIN_LOCK_CONFLICT: "Domain is locked by another active job",
    PlatformStatus.PLATFORM_THROTTLE: "Request rejected: quota or per-domain rate limit exceeded",
    PlatformStatus.TARGET_BLOCKED: "Target site unavailable or blocking requests",
    PlatformStatus.FIRECRAWL_UNAVAILABLE: "Extraction service temporarily unavailable",
}
