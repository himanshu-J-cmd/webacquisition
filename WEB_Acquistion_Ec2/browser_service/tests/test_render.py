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
from unittest.mock import AsyncMock
from browser_service.services.page_renderer import render_page


@pytest.mark.asyncio
async def test_render_returns_html_and_title():
    page = AsyncMock()
    page.content.return_value = "<html><body>Hello</body></html>"
    page.title.return_value = "Hello Page"
    page.wait_for_load_state = AsyncMock()

    html, title = await render_page(page)
    assert html == "<html><body>Hello</body></html>"
    assert title == "Hello Page"


@pytest.mark.asyncio
async def test_render_returns_html_even_if_title_fails():
    page = AsyncMock()
    page.content.return_value = "<html><body>Test</body></html>"
    page.title.side_effect = Exception("title error")
    page.wait_for_load_state = AsyncMock()

    html, title = await render_page(page)
    assert html == "<html><body>Test</body></html>"
    assert title is None
