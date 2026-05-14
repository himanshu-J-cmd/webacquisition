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
from unittest.mock import MagicMock
from egress_proxy.response_handler import handle_429, is_domain_blocked, BLOCKED_KEY_PREFIX


def make_flow(status_code=429):
    flow = MagicMock()
    flow.response.status_code = status_code
    flow.response.headers = {}
    return flow


def test_handle_429_sets_blocked_key():
    redis = MagicMock()
    flow = make_flow(429)
    handle_429(flow, redis, "example.com")
    redis.set.assert_called_once_with(f"{BLOCKED_KEY_PREFIX}example.com", "1", ex=300)


def test_handle_429_converts_to_531():
    redis = MagicMock()
    flow = make_flow(429)
    handle_429(flow, redis, "example.com")
    assert flow.response.status_code == 531


def test_is_domain_blocked_true():
    redis = MagicMock()
    redis.get.return_value = b"1"
    assert is_domain_blocked(redis, "example.com") is True


def test_is_domain_blocked_false():
    redis = MagicMock()
    redis.get.return_value = None
    assert is_domain_blocked(redis, "example.com") is False
