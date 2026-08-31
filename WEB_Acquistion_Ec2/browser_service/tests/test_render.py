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
