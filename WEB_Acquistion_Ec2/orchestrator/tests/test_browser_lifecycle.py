from orchestrator.services.browser_lifecycle import (
    is_browser_closed_error,
    is_page_navigating_error,
)


def test_browser_closed_error_detected():
    exc = RuntimeError(
        "Page.wait_for_timeout: Target page, context or browser has been closed"
    )
    assert is_browser_closed_error(exc)


def test_target_crashed_detected_as_browser_closed():
    exc = RuntimeError(
        "Page.wait_for_selector: Target crashed\nCall log:\n  - waiting for locator(\"#epcContent\")\n"
    )
    assert is_browser_closed_error(exc)


def test_unrelated_error_not_browser_closed():
    assert not is_browser_closed_error(RuntimeError("timeout waiting for selector"))


def test_page_navigating_error_detected():
    exc = RuntimeError(
        "Page.content: Unable to retrieve content because the page is navigating "
        "and changing the content."
    )
    assert is_page_navigating_error(exc)


def test_page_navigating_error_not_browser_closed():
    exc = RuntimeError(
        "Page.content: Unable to retrieve content because the page is navigating "
        "and changing the content."
    )
    assert not is_browser_closed_error(exc)