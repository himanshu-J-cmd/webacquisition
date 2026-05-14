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
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from platform_api.main import create_app
from platform_api.config import PlatformAPISettings


@pytest.fixture
def app_with_key(monkeypatch):
    settings = PlatformAPISettings(admin_api_keys=["admin-key"])
    app = create_app(settings)

    async def fake_validate(key):
        return key == "valid-key"

    app.state.key_store.validate = fake_validate

    async def fake_check(key):
        pass

    app.state.quota_store.check_and_increment = fake_check
    return app


@pytest.fixture
def client(app_with_key):
    with TestClient(app_with_key, raise_server_exceptions=False) as c:
        yield c


def test_scrape_proxies_to_orchestrator(client, respx_mock):
    respx_mock.post("http://orchestrator:8001/scrape").mock(
        return_value=httpx.Response(200, json={
            "status": "ok",
            "document": {
                "markdown": "# Hello",
                "source_url": "https://example.com",
                "fetched_at": "2026-01-01T00:00:00Z",
            }
        })
    )
    resp = client.post("/scrape", json={"url": "https://example.com"}, headers={"X-API-Key": "valid-key"})
    assert resp.status_code == 200
