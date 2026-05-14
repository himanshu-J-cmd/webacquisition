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
import json
from orchestrator.cache.l1_cache import L1Cache
from orchestrator.cache.l2_cache import L2Cache
from orchestrator.cache.cache_policy import CachePolicy
from orchestrator.cache.backends.local_fs import LocalFSBackend
from shared.types import ExtractedDocument, EnrichResponse, CacheMode
from shared.exceptions import CacheMissError
import tempfile
import os


@pytest.fixture
def tmp_backend(tmp_path):
    return LocalFSBackend(base_dir=str(tmp_path))


@pytest.mark.asyncio
async def test_l1_miss_returns_none(tmp_backend):
    cache = L1Cache(tmp_backend)
    result = await cache.get("https://example.com", {}, [])
    assert result is None


@pytest.mark.asyncio
async def test_l1_set_and_get(tmp_backend):
    cache = L1Cache(tmp_backend)
    doc = ExtractedDocument(markdown="# Hello", source_url="https://example.com", fetched_at="2026-01-01T00:00:00Z")
    await cache.set("https://example.com", {}, [], doc)
    result = await cache.get("https://example.com", {}, [])
    assert result is not None
    assert result.markdown == "# Hello"
    assert result.cached is True
    assert result.cache_tier == "L1"


@pytest.mark.asyncio
async def test_cache_only_raises_on_miss(tmp_backend):
    cache = L1Cache(tmp_backend)
    with pytest.raises(CacheMissError):
        await cache.require("https://missing.com", {}, [])


def test_cache_policy_normal():
    p = CachePolicy(CacheMode.normal)
    assert p.use_l1 and p.use_l2 and p.write_l1 and p.write_l2
    assert not p.cache_only


def test_cache_policy_skip_l1():
    p = CachePolicy(CacheMode.skip_l1)
    assert not p.use_l1
    assert p.use_l2


def test_cache_policy_cache_only():
    p = CachePolicy(CacheMode.cache_only)
    assert p.cache_only
    assert not p.write_l1 and not p.write_l2
