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
from unittest.mock import AsyncMock, MagicMock
from fastapi.testclient import TestClient
from platform_api.main import create_app
from platform_api.config import PlatformAPISettings


@pytest.fixture
def app():
    settings = PlatformAPISettings(
        redis_url="redis://localhost:6379/0",
        admin_api_keys=["admin-test-key"],
    )
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_missing_api_key_returns_401(client):
    resp = client.post("/scrape", json={"url": "https://example.com"})
    assert resp.status_code == 401


def test_health_no_auth_required(client):
    resp = client.get("/health")
    assert resp.status_code == 200
