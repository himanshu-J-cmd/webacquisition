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
from egress_proxy.rate_limiter import RateLimiter


def make_redis(tokens=3.0, last_refill=None):
    import time
    redis = MagicMock()
    pipe = MagicMock()
    ts = last_refill or time.time()
    pipe.execute.return_value = [{b"tokens": str(tokens).encode(), b"last_refill": str(ts).encode()}]
    redis.pipeline.return_value = pipe
    return redis


def test_allows_when_tokens_available():
    redis = make_redis(tokens=2.0)
    rl = RateLimiter(redis, default_rps=1.0, default_burst=3)
    assert rl.check_and_consume("example.com") is True


def test_blocks_when_no_tokens():
    redis = make_redis(tokens=0.0)
    rl = RateLimiter(redis, default_rps=0.0, default_burst=3)
    result = rl.check_and_consume("example.com")
    assert result is False


def test_empty_bucket_initialises_to_burst():
    redis = MagicMock()
    pipe = MagicMock()
    pipe.execute.return_value = [{}]
    redis.pipeline.return_value = pipe
    rl = RateLimiter(redis, default_rps=1.0, default_burst=5)
    result = rl.check_and_consume("newdomain.com")
    assert result is True
