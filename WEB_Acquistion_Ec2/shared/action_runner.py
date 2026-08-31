import asyncio
import random
import time

from playwright.async_api import Page

from shared import logging as slog
from shared.types import BrowserAction, ActionType
from shared.exceptions import PlatformError

logger = slog.get_logger(__name__)


def _is_selector_wait_timeout(exc: BaseException) -> bool:
    """Playwright/patchright wrap wait_for_selector timeouts as TimeoutError."""
    if type(exc).__name__ == "TimeoutError":
        return True
    text = str(exc)
    return "wait_for_selector" in text and "Timeout" in text


async def _click_visible(page: Page, selector: str, timeout_ms: int) -> None:
    """Click the first *visible* match; fall back to force-click after scroll."""
    locator = page.locator(selector)
    deadline = time.monotonic() + timeout_ms / 1000
    count = 0
    while time.monotonic() < deadline:
        count = await locator.count()
        if count > 0:
            break
        await asyncio.sleep(0.25)
    if count == 0:
        raise PlatformError(400, f"No elements match selector: {selector}")

    for i in range(count):
        candidate = locator.nth(i)
        if await candidate.is_visible():
            try:
                await candidate.scroll_into_view_if_needed(timeout=min(timeout_ms, 10000))
            except Exception:
                pass
            try:
                await candidate.click(timeout=min(timeout_ms, 3000))
                return
            except Exception:
                pass  # overlay intercept or timeout — fall through to force-click

    first = locator.first
    try:
        await first.click(timeout=timeout_ms, force=True)
    except Exception:
        # patchright/undetected: DOM click when force-click rejects hidden nodes
        await first.evaluate("el => el.click()")


async def execute_action(page: Page, action: BrowserAction) -> str | None:
    match action.type:
        case ActionType.click:
            if not action.selector:
                raise PlatformError(400, "click action requires selector")
            await _click_visible(page, action.selector, action.timeout_ms)
            return None

        case ActionType.scroll:
            if action.x is not None and action.y is not None:
                await page.mouse.wheel(action.x, action.y)
            elif action.selector:
                await page.eval_on_selector(
                    action.selector,
                    "el => el.scrollIntoView({behavior: 'smooth', block: 'center'})",
                )
            else:
                await page.evaluate("window.scrollBy(0, window.innerHeight)")
            return None

        case ActionType.type:
            if not action.selector or action.value is None:
                raise PlatformError(400, "type action requires selector and value")
            await page.fill(action.selector, action.value, timeout=action.timeout_ms)
            return None

        case ActionType.wait:
            if action.selector:
                try:
                    await page.wait_for_selector(
                        action.selector, timeout=action.timeout_ms, state="attached"
                    )
                except Exception as exc:
                    # Do not fail the whole /scrape: SPA rows can appear after
                    # the wait budget; callers inspect returned HTML instead.
                    if _is_selector_wait_timeout(exc):
                        logger.warning(
                            "wait selector timed out (%sms) %s: %s",
                            action.timeout_ms,
                            action.selector,
                            exc,
                        )
                        return None
                    raise
            elif action.value:
                try:
                    ms = int(action.value)
                    await page.wait_for_timeout(ms)
                except ValueError:
                    await page.wait_for_load_state(action.value, timeout=action.timeout_ms)
            else:
                await page.wait_for_load_state("networkidle", timeout=action.timeout_ms)
            return None

        case ActionType.js_eval:
            if not action.script:
                raise PlatformError(400, "js_eval action requires script")
            result = await page.evaluate(action.script)
            if result is None:
                return None
            if isinstance(result, (dict, list)):
                import json
                return json.dumps(result)
            return str(result)

        case ActionType.screenshot:
            screenshot_bytes = await page.screenshot(full_page=True)
            import base64
            return base64.b64encode(screenshot_bytes).decode()

        case _:
            raise PlatformError(400, f"Unknown action type: {action.type}")


async def execute_sequence(
    page: Page,
    actions: list[BrowserAction],
    *,
    min_interval_seconds: float = 0.0,
    max_interval_seconds: float | None = None,
    last_start: float | None = None,
    pace_first: bool = False,
    sleep=asyncio.sleep,
    clock=time.monotonic,
    rng=random.uniform,
) -> tuple[list[str | None], float | None]:
    """Run actions in order.

    When ``min_interval_seconds`` > 0, enforce a gap between the start of
    consecutive actions (anti-bot click pacing). When ``max_interval_seconds``
    is greater than the minimum, the gap for each action is jittered uniformly
    in ``[min, max]`` so the cadence is not perfectly regular; otherwise the gap
    is exactly ``min_interval_seconds``. Pass ``last_start`` (monotonic) from a
    prior sequence on the same session+domain so the first action of this call
    also waits; otherwise the first action runs immediately unless
    ``pace_first`` is true (skip_navigation / live-tab ``/scrape`` calls).
    """
    results: list[str | None] = []
    total = len(actions)
    if (
        pace_first
        and min_interval_seconds > 0
        and last_start is None
        and total > 0
    ):
        # No prior sequence timestamp: still space this /scrape like an action.
        last_start = clock()
    for index, action in enumerate(actions):
        if min_interval_seconds > 0 and last_start is not None:
            if max_interval_seconds and max_interval_seconds > min_interval_seconds:
                target = rng(min_interval_seconds, max_interval_seconds)
            else:
                target = min_interval_seconds
            wait = target - (clock() - last_start)
            if wait > 0:
                logger.info(
                    "action_pacing: sleeping %.2fs before action %d/%d (%s) "
                    "[target=%.2fs range=%.1f-%.1fs]",
                    wait, index + 1, total, action.type.value,
                    target, min_interval_seconds,
                    max_interval_seconds or min_interval_seconds,
                )
                await sleep(wait)
        last_start = clock()
        results.append(await execute_action(page, action))
    return results, last_start
