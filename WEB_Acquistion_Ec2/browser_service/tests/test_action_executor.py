import pytest
from unittest.mock import AsyncMock, MagicMock
from browser_service.services.action_executor import execute_action
from shared.types import BrowserAction, ActionType
from shared.exceptions import PlatformError


@pytest.mark.asyncio
async def test_click_action():
    page = MagicMock()
    locator = MagicMock()
    candidate = AsyncMock()
    candidate.is_visible = AsyncMock(return_value=True)
    candidate.scroll_into_view_if_needed = AsyncMock()
    candidate.click = AsyncMock()
    locator.count = AsyncMock(return_value=1)
    locator.nth.return_value = candidate
    page.locator.return_value = locator

    action = BrowserAction(type=ActionType.click, selector="#btn")
    await execute_action(page, action)
    page.locator.assert_called_once_with("#btn")
    candidate.click.assert_called_once_with(timeout=3000)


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
