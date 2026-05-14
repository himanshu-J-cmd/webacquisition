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
from browser_service.services.action_executor import execute_action
from shared.types import BrowserAction, ActionType
from shared.exceptions import PlatformError


@pytest.mark.asyncio
async def test_click_action():
    page = AsyncMock()
    action = BrowserAction(type=ActionType.click, selector="#btn")
    await execute_action(page, action)
    page.click.assert_called_once_with("#btn", timeout=5000)


@pytest.mark.asyncio
async def test_type_action():
    page = AsyncMock()
    action = BrowserAction(type=ActionType.type, selector="#input", value="hello")
    await execute_action(page, action)
    page.fill.assert_called_once_with("#input", "hello", timeout=5000)


@pytest.mark.asyncio
async def test_js_eval_returns_result():
    page = AsyncMock()
    page.evaluate.return_value = "42"
    action = BrowserAction(type=ActionType.js_eval, script="return 42")
    result = await execute_action(page, action)
    assert result == "42"


@pytest.mark.asyncio
async def test_click_missing_selector_raises():
    page = AsyncMock()
    action = BrowserAction(type=ActionType.click)
    with pytest.raises(PlatformError) as exc_info:
        await execute_action(page, action)
    assert exc_info.value.status_code == 400
