from playwright.async_api import Page


async def render_page(page: Page, timeout_ms: int = 10000) -> tuple[str, str | None]:
    """Wait for network idle then return (html, title)."""
    try:
        await page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:
        # Best-effort: if network never goes idle, take what we have
        pass
    html = await page.content()
    try:
        title = await page.title()
    except Exception:
        title = None
    return html, title
