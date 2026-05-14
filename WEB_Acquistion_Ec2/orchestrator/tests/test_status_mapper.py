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
import pytest
import httpx
from orchestrator.services.status_mapper import map_upstream_error
from shared.exceptions import TargetBlockedError, FirecrawlUnavailableError


def test_timeout_maps_to_target_blocked():
    exc = httpx.TimeoutException("timed out")
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, TargetBlockedError)
    assert result.status_code == 531


def test_connect_error_maps_to_firecrawl_unavailable():
    exc = httpx.ConnectError("refused")
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, FirecrawlUnavailableError)
    assert result.status_code == 503


def test_429_maps_to_target_blocked():
    req = httpx.Request("GET", "https://example.com")
    resp = httpx.Response(429, request=req)
    exc = httpx.HTTPStatusError("429", request=req, response=resp)
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, TargetBlockedError)


def test_platform_error_passes_through():
    from shared.exceptions import PlatformError
    original = PlatformError(531, "already mapped")
    result = map_upstream_error(original, "example.com")
    assert result is original
