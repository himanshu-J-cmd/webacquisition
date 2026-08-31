from unittest.mock import AsyncMock, MagicMock

import pytest

from shared.action_runner import execute_action, execute_sequence
from shared.exceptions import PlatformError
from shared.types import ActionType, BrowserAction


def _locator(*, count=1, visible=True):
    candidate = AsyncMock()
    candidate.is_visible = AsyncMock(return_value=visible)
    candidate.scroll_into_view_if_needed = AsyncMock()
    candidate.click = AsyncMock()
    loc = AsyncMock()
    loc.count = AsyncMock(return_value=count)
    loc.nth = MagicMock(return_value=candidate)
    first = AsyncMock()
    first.click = AsyncMock()
    first.evaluate = AsyncMock()
    loc.first = first
    return loc, candidate, first


@pytest.mark.asyncio
async def test_click_visible_and_type_wait_js_screenshot():
    page = AsyncMock()
    loc, candidate, _ = _locator()
    page.locator = MagicMock(return_value=loc)
    await execute_action(page, BrowserAction(type=ActionType.click, selector="#ok"))
    candidate.click.assert_awaited()

    page.fill = AsyncMock()
    await execute_action(page, BrowserAction(type=ActionType.type, selector="#i", value="x"))
    page.fill.assert_awaited()

    page.wait_for_selector = AsyncMock()
    await execute_action(page, BrowserAction(type=ActionType.wait, selector="#w"))
    page.wait_for_selector = AsyncMock(side_effect=TimeoutError("Timeout 30000ms exceeded."))
    assert await execute_action(page, BrowserAction(type=ActionType.wait, selector="#slow")) is None
    page.wait_for_timeout = AsyncMock()
    await execute_action(page, BrowserAction(type=ActionType.wait, value="10"))
    page.wait_for_load_state = AsyncMock()
    await execute_action(page, BrowserAction(type=ActionType.wait, value="networkidle"))
    await execute_action(page, BrowserAction(type=ActionType.wait))

    page.evaluate = AsyncMock(return_value={"a": 1})
    assert await execute_action(page, BrowserAction(type=ActionType.js_eval, script="1")) == '{"a": 1}'
    page.evaluate = AsyncMock(return_value=None)
    assert await execute_action(page, BrowserAction(type=ActionType.js_eval, script="1")) is None
    page.evaluate = AsyncMock(return_value="ok")
    assert await execute_action(page, BrowserAction(type=ActionType.js_eval, script="1")) == "ok"

    page.screenshot = AsyncMock(return_value=b"abc")
    encoded = await execute_action(page, BrowserAction(type=ActionType.screenshot))
    assert encoded


@pytest.mark.asyncio
async def test_scroll_variants_and_validation_errors():
    page = AsyncMock()
    await execute_action(page, BrowserAction(type=ActionType.scroll, x=1, y=2))
    page.mouse.wheel.assert_awaited()
    await execute_action(page, BrowserAction(type=ActionType.scroll, selector="#s"))
    page.eval_on_selector.assert_awaited()
    await execute_action(page, BrowserAction(type=ActionType.scroll))
    page.evaluate.assert_awaited()

    with pytest.raises(PlatformError):
        await execute_action(page, BrowserAction(type=ActionType.click))
    with pytest.raises(PlatformError):
        await execute_action(page, BrowserAction(type=ActionType.type, selector="#i"))
    with pytest.raises(PlatformError):
        await execute_action(page, BrowserAction(type=ActionType.js_eval))


@pytest.mark.asyncio
async def test_click_force_fallback_when_not_visible():
    page = AsyncMock()
    loc, _, first = _locator(visible=False)
    first.click = AsyncMock(side_effect=RuntimeError("hidden"))
    page.locator = MagicMock(return_value=loc)
    await execute_action(page, BrowserAction(type=ActionType.click, selector="#h", timeout_ms=50))
    first.evaluate.assert_awaited()


@pytest.mark.asyncio
async def test_execute_sequence_empty():
    assert await execute_sequence(AsyncMock(), []) == ([], None)
