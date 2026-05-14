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
import random
import time

from playwright.async_api import Error as PlaywrightError, Locator, Page
from shared.types import BrowserAction, ActionType
from shared.exceptions import PlatformError
from browser_service.services.cloudflare import wait_for_cloudflare


async def human_delay_after_navigation(page: Page) -> None:
    await _human_delay(page, 3000, 5000)


async def _safe_goto(page: Page, url: str, timeout_ms: int, wait_until: str = "domcontentloaded") -> None:
    retries = 3
    for attempt in range(1, retries + 1):
        try:
            await page.goto(url, timeout=timeout_ms, wait_until=wait_until)
            return
        except PlaywrightError as exc:
            if "ERR_CONNECTION_RESET" in str(exc) and attempt < retries:
                await page.wait_for_timeout(10_000 * attempt)
                continue
            raise


async def _human_delay(page: Page, min_ms: int = 800, max_ms: int = 2000) -> None:
    await page.wait_for_timeout(random.randint(min_ms, max_ms))


async def _human_click(page: Page, locator: Locator, timeout_ms: int) -> None:
    await locator.wait_for(state="visible", timeout=timeout_ms)
    box = await locator.bounding_box()
    if box:
        x = box["x"] + random.uniform(box["width"] * 0.3, box["width"] * 0.7)
        y = box["y"] + random.uniform(box["height"] * 0.3, box["height"] * 0.7)
        await page.mouse.move(x, y, steps=random.randint(10, 25))
        await page.wait_for_timeout(random.randint(100, 300))
    await locator.click(timeout=timeout_ms)
    await _human_delay(page)


def _selector_candidates(action: BrowserAction) -> list[str]:
    selectors = action.selectors or []
    if action.selector:
        selectors = [action.selector, *selectors]
    return list(dict.fromkeys(selectors))


def _locator(page: Page, selector: str, text: str | None = None) -> Locator:
    if text:
        return page.locator(selector, has_text=text).first
    return page.locator(selector).first


async def _first_visible_locator(
    page: Page,
    selector: str,
    text: str | None,
    timeout_ms: int,
) -> Locator:
    locator = page.locator(selector, has_text=text) if text else page.locator(selector)
    deadline = time.monotonic() + (timeout_ms / 1000)
    last_count = 0
    while time.monotonic() < deadline:
        count = await locator.count()
        last_count = count
        for index in range(count):
            candidate = locator.nth(index)
            if await candidate.is_visible():
                return candidate
        await page.wait_for_timeout(250)
    raise TimeoutError(f"No visible match for selector {selector!r}; matched {last_count} elements")


async def _after_navigation(
    page: Page, timeout_ms: int, use_stealth: bool, *, skip_cf_wait: bool = False
) -> None:
    await _human_delay(page, 2000, 3000)
    if use_stealth and not skip_cf_wait:
        await wait_for_cloudflare(page, min(30_000, timeout_ms))


async def _click_first_match(
    page: Page, action: BrowserAction, use_stealth: bool = False, *, skip_cf_wait: bool = False
) -> None:
    selectors = _selector_candidates(action)
    if not selectors:
        raise PlatformError(400, "click action requires selector or selectors")

    last_error: Exception | None = None
    for selector in selectors:
        try:
            locator = await _first_visible_locator(
                page,
                selector,
                action.text,
                action.timeout_ms,
            )
            if action.expect_navigation:
                async with page.expect_navigation(
                    wait_until=action.wait_until,
                    timeout=action.timeout_ms,
                ):
                    await _human_click(page, locator, action.timeout_ms)
                await _after_navigation(page, action.timeout_ms, use_stealth, skip_cf_wait=skip_cf_wait)
            else:
                await _human_click(page, locator, action.timeout_ms)
            return
        except Exception as exc:
            last_error = exc

    if action.optional:
        return
    detail = f"click action failed for selectors: {selectors}"
    if last_error:
        detail = f"{detail}; last error: {last_error}"
    raise PlatformError(400, detail)


async def execute_action(
    page: Page, action: BrowserAction, use_stealth: bool = False, *, skip_cf_wait: bool = False
) -> str | None:
    match action.type:
        case ActionType.click:
            await _click_first_match(
                page, action, use_stealth=use_stealth, skip_cf_wait=skip_cf_wait
            )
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
            if action.value is None:
                raise PlatformError(400, "type action requires value")
            selectors = _selector_candidates(action)
            if not selectors:
                raise PlatformError(400, "type action requires selector or selectors")
            last_error: Exception | None = None
            for selector in selectors:
                try:
                    await _locator(page, selector, action.text).fill(
                        action.value,
                        timeout=action.timeout_ms,
                    )
                    return None
                except Exception as exc:
                    last_error = exc
            raise PlatformError(400, f"type action failed for selectors: {selectors}; last error: {last_error}")

        case ActionType.wait:
            try:
                if action.selector:
                    await _locator(page, action.selector, action.text).wait_for(
                        state="visible",
                        timeout=action.timeout_ms,
                    )
                elif action.value:
                    try:
                        ms = int(action.value)
                        await page.wait_for_timeout(ms)
                    except ValueError:
                        await page.wait_for_load_state(action.value, timeout=action.timeout_ms)
                else:
                    await page.wait_for_load_state("networkidle", timeout=action.timeout_ms)
            except Exception as exc:
                if action.optional:
                    return None
                raise PlatformError(400, f"wait action failed: {exc}") from exc
            return None

        case ActionType.navigate:
            if not action.value:
                raise PlatformError(400, "navigate action requires value (target URL)")
            await _safe_goto(
                page,
                action.value,
                action.timeout_ms,
                wait_until=action.wait_until,
            )
            await _after_navigation(page, action.timeout_ms, use_stealth, skip_cf_wait=skip_cf_wait)
            return None

        case ActionType.js_eval:
            if not action.script:
                raise PlatformError(400, "js_eval action requires script")
            result = await page.evaluate(action.script)
            navigates = action.expect_navigation or "location" in (action.script or "")
            if navigates:
                await page.wait_for_load_state(action.wait_until, timeout=action.timeout_ms)
                await _after_navigation(page, action.timeout_ms, use_stealth, skip_cf_wait=skip_cf_wait)
            return str(result) if result is not None else None

        case ActionType.screenshot:
            screenshot_bytes = await page.screenshot(full_page=True)
            import base64
            return base64.b64encode(screenshot_bytes).decode()

        case _:
            raise PlatformError(400, f"Unknown action type: {action.type}")


async def execute_sequence(
    page: Page, actions: list[BrowserAction], use_stealth: bool = False
) -> list[str | None]:
    skip_cf = len(actions) > 0
    results = []
    for action in actions:
        result = await execute_action(page, action, use_stealth=use_stealth, skip_cf_wait=skip_cf)
        results.append(result)
    return results
