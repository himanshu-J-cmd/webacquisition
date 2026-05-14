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
from unittest.mock import AsyncMock, MagicMock, patch
from browser_service.services.session_manager import SessionManager
from shared.exceptions import SessionExpiredError


def make_manager(**kwargs):
    return SessionManager(
        max_sessions=kwargs.get("max_sessions", 3),
        max_duration_s=kwargs.get("max_duration_s", 600),
        inactivity_timeout_s=kwargs.get("inactivity_timeout_s", 300),
    )


@pytest.mark.asyncio
async def test_session_expired_raises():
    mgr = make_manager()
    with pytest.raises(SessionExpiredError):
        await mgr.get_page("nonexistent-session-id")


@pytest.mark.asyncio
async def test_inactivity_expiry():
    from datetime import datetime, timezone, timedelta
    mgr = make_manager(inactivity_timeout_s=10)
    session_id = "test-session"
    mock_context = AsyncMock()
    mgr._sessions[session_id] = {
        "context": mock_context,
        "page": AsyncMock(),
        "created_at": datetime.now(timezone.utc) - timedelta(seconds=5),
        "last_active": datetime.now(timezone.utc) - timedelta(seconds=15),
    }
    with pytest.raises(SessionExpiredError):
        mgr._check_alive(session_id)


@pytest.mark.asyncio
async def test_create_session_applies_stealth_to_context():
    mgr = make_manager()
    mock_playwright = AsyncMock()
    mock_browser = AsyncMock()
    mock_context = AsyncMock()
    mock_page = AsyncMock()
    mock_playwright.chromium.launch = AsyncMock(return_value=mock_browser)
    mock_browser.new_context = AsyncMock(return_value=mock_context)
    mock_context.new_page = AsyncMock(return_value=mock_page)
    mgr._playwright = mock_playwright

    with patch(
        "browser_service.services.session_manager._STEALTH.apply_stealth_async",
        new_callable=AsyncMock,
    ) as mock_stealth:
        session_id = await mgr.create_session(headed_browser=True, stealth=True)

    assert session_id in mgr._sessions
    mock_stealth.assert_awaited_once_with(mock_context)
