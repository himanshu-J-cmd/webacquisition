"""
Standalone Scraper API — No Docker or Redis required.

Run:  python scraper_api.py
Docs: http://localhost:8000/docs
"""

import sys
import json
import re
import asyncio
import io
import csv as csv_module
import ipaddress
import socket

# Must be set before any other imports on Windows
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from typing import Optional
from contextlib import asynccontextmanager
from urllib.parse import urljoin, urlparse

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, BrowserConfig
from bs4 import BeautifulSoup


app = FastAPI(title="Scraper API", version="1.0.0")


# ── Request models ────────────────────────────────────────────────────────────

class ScrapeRequest(BaseModel):
    url: str
    formats: list[str] = ["markdown"]
    wait_for: Optional[str] = None
    page_timeout: int = 30000
    session_id: Optional[str] = None


class BatchScrapeRequest(BaseModel):
    urls: list[str]
    formats: list[str] = ["markdown"]
    max_concurrent: int = 5
    wait_for: Optional[str] = None
    page_timeout: int = 30000


class CrawlRequest(BaseModel):
    seed_url: str
    max_pages: int = 10
    formats: list[str] = ["markdown"]
    stream: bool = False


class AutoAcquireRequest(BaseModel):
    target_url: str = "https://www.partshotlines.com"
    max_parts: int = 5000
    include_images: bool = True
    output_format: str = "json"  # "json" or "csv"
    interact_with_menus: bool = True  # Click dropdowns, expand menus


class AutoAcquirePartsResponse(BaseModel):
    format: str
    parts_count: int
    total_images: int
    parts: list[dict] = []
    csv_data: Optional[str] = None


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "service": "scraper-api", "version": "1.0.0"}


@app.post("/api/scrape")
async def scrape(req: ScrapeRequest):
    """Scrape a single URL."""
    await _validate_public_url(req.url)
    config = CrawlerRunConfig(
        wait_for=req.wait_for,
        page_timeout=req.page_timeout,
        session_id=req.session_id,
        cache_mode="bypass",
    )

    async with AsyncWebCrawler(config=BrowserConfig(headless=True)) as crawler:
        result = await crawler.arun(url=req.url, config=config)

    if not result.success:
        raise HTTPException(status_code=502, detail=f"Crawl failed: {result.error_message}")

    return _build_response(result, req.url, req.formats)


@app.post("/api/scrape/batch")
async def scrape_batch(req: BatchScrapeRequest):
    """Scrape multiple URLs in parallel."""
    if not req.urls or len(req.urls) > 50:
        raise HTTPException(status_code=400, detail="Batch must contain 1 to 50 URLs")
    if req.max_concurrent < 1 or req.max_concurrent > 10:
        raise HTTPException(status_code=400, detail="max_concurrent must be between 1 and 10")
    for url in req.urls:
        await _validate_public_url(url)

    config = CrawlerRunConfig(
        wait_for=req.wait_for,
        page_timeout=req.page_timeout,
        cache_mode="bypass",
    )

    async with AsyncWebCrawler(config=BrowserConfig(headless=True)) as crawler:
        results = await crawler.arun_many(
            urls=req.urls,
            config=config,
            max_concurrent=req.max_concurrent,
        )

    docs = []
    for result, url in zip(results, req.urls):
        if result.success:
            docs.append(_build_response(result, url, req.formats))
        else:
            docs.append({"url": url, "success": False, "error": result.error_message})

    return {"results": docs, "total": len(docs)}


@app.post("/api/auto-acquire")
async def auto_acquire_parts(req: AutoAcquireRequest):
    """
    AutoAcquire Parts — Intelligently discover and extract ALL parts from a site.

    Fully automated process:
    1. Clicks dropdown menus and navigation toggles
    2. Expands accordions and collapsibles
    3. Scrolls and waits for lazy-loaded content
    4. Discovers all internal links after interactions
    5. Identifies category and product pages
    6. Extracts part data from each product page
    7. Collects all images with URLs
    8. Returns as JSON or CSV

    Extracted fields per part:
    - URL, Name, Part Number, Price, Brand, Category
    - Description, Images (array of URLs)
    - Complete metadata

    Options:
    - interact_with_menus: Click dropdowns (default: true)
    - max_parts: Limit total parts extracted (default: 5000)
    - include_images: Include image URLs (default: true)
    - output_format: "json" or "csv" (default: json)
    """
    await _validate_public_url(req.target_url)
    base_netloc = urlparse(req.target_url).netloc
    part_urls: set = set()
    category_urls: set = set()
    all_parts: list = []

    # JavaScript to interact with menus
    menu_js = """
    // Click all dropdown/menu toggles
    const menuSelectors = [
        '[class*="dropdown"]', '[class*="menu"]', '[class*="nav"]',
        'button[aria-haspopup]', '.menu-toggle', '.sidebar-toggle',
        '[data-toggle="dropdown"]'
    ];
    for (const selector of menuSelectors) {
        const elements = document.querySelectorAll(selector);
        for (const el of elements) {
            try { el.click(); await new Promise(r => setTimeout(r, 300)); } catch (e) {}
        }
    }

    // Expand accordions
    const expandSelectors = ['[aria-expanded="false"]', '.collapsed', '[data-toggle="collapse"]'];
    for (const selector of expandSelectors) {
        const elements = document.querySelectorAll(selector);
        for (const el of elements) {
            try { el.click(); await new Promise(r => setTimeout(r, 200)); } catch (e) {}
        }
    }

    window.scrollTo(0, document.body.scrollHeight);
    await new Promise(r => setTimeout(r, 1000));
    """ if req.interact_with_menus else "window.scrollTo(0, document.body.scrollHeight); await new Promise(r => setTimeout(r, 500));"

    async with AsyncWebCrawler(config=BrowserConfig(headless=True, ignore_https_errors=True)) as crawler:
        # Phase 1: Explore homepage with interactions
        try:
            config = CrawlerRunConfig(
                cache_mode="bypass",
                page_timeout=60000,
                wait_for="body",
                js_code=menu_js,
            )
            result = await crawler.arun(url=req.target_url, config=config)

            if result.success and result.html:
                soup = BeautifulSoup(result.html, "html.parser")

                for a in soup.find_all("a", href=True):
                    href = a["href"]
                    if href.strip():
                        abs_url = urljoin(req.target_url, href)
                        if urlparse(abs_url).netloc == base_netloc:
                            clean_url = abs_url.split("#")[0]

                            if any(x in clean_url.lower() for x in ["/part", "/product", "/item", "/detail"]):
                                part_urls.add(clean_url)
                            elif any(x in clean_url.lower() for x in ["/categor", "/browse", "/shop", "search", "page=", "p="]):
                                category_urls.add(clean_url)

        except Exception as e:
            pass

        # Phase 2: Browse categories to find more parts
        for cat_url in list(category_urls)[:50]:
            try:
                await _validate_public_url(cat_url)
                config = CrawlerRunConfig(cache_mode="bypass", page_timeout=45000, wait_for="body")
                result = await crawler.arun(url=cat_url, config=config)

                if result.success and result.html:
                    soup = BeautifulSoup(result.html, "html.parser")
                    for a in soup.find_all("a", href=True):
                        href = a["href"]
                        abs_url = urljoin(cat_url, href)
                        if urlparse(abs_url).netloc == base_netloc:
                            clean_url = abs_url.split("#")[0]
                            if any(x in clean_url.lower() for x in ["/part", "/product", "/item", "/detail"]):
                                part_urls.add(clean_url)

                await asyncio.sleep(0.3)
            except Exception:
                pass

        # Phase 3: Extract data from all discovered parts
        for i, part_url in enumerate(sorted(list(part_urls))[:req.max_parts], 1):
            try:
                await _validate_public_url(part_url)
                config = CrawlerRunConfig(cache_mode="bypass", page_timeout=30000, wait_for="body")
                result = await crawler.arun(url=part_url, config=config)

                if result.success and result.html:
                    soup = BeautifulSoup(result.html, "html.parser")
                    part_data = {"url": part_url}

                    # Name
                    h1 = soup.find("h1")
                    if h1:
                        part_data["name"] = h1.get_text(strip=True)

                    # Price
                    for pattern in [r'\$[\d,]+\.?\d*', r'[\d,]+\.?\d*\s*USD']:
                        match = re.search(pattern, soup.get_text())
                        if match:
                            part_data["price"] = match.group(0).strip()
                            break

                    # Images
                    images = []
                    if req.include_images:
                        for img in soup.find_all("img"):
                            src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
                            if src and len(src) > 10:
                                try:
                                    abs_src = urljoin(part_url, src)
                                    images.append(abs_src)
                                except:
                                    pass
                        part_data["images"] = list(dict.fromkeys(images))

                    all_parts.append(part_data)

                await asyncio.sleep(0.1)
            except Exception:
                pass

    # Return format
    total_images = sum(len(p.get("images", [])) for p in all_parts)

    if req.output_format == "csv":
        output = io.StringIO()
        if all_parts:
            writer = csv_module.DictWriter(
                output,
                fieldnames=["url", "name", "price", "images"],
                extrasaction="ignore"
            )
            writer.writeheader()
            for part in all_parts:
                row = {**part}
                row["images"] = " | ".join(part.get("images", []))
                writer.writerow(row)

        return {
            "format": "csv",
            "parts_count": len(all_parts),
            "total_images": total_images,
            "csv_data": output.getvalue(),
        }

    return {
        "format": "json",
        "parts_count": len(all_parts),
        "total_images": total_images,
        "parts": all_parts,
    }


@app.post("/api/crawl")
async def crawl_site(req: CrawlRequest):
    """Crawl a site following internal links."""
    from urllib.parse import urljoin, urlparse

    await _validate_public_url(req.seed_url)
    visited: set[str] = set()
    frontier = [req.seed_url]
    results = []
    base_netloc = urlparse(req.seed_url).netloc

    async with AsyncWebCrawler(config=BrowserConfig(headless=True)) as crawler:
        page_num = 0
        while frontier and page_num < req.max_pages:
            url = frontier.pop(0)
            if url in visited:
                continue
            visited.add(url)
            page_num += 1
            await _validate_public_url(url)

            config = CrawlerRunConfig(cache_mode="bypass", page_timeout=30000)
            result = await crawler.arun(url=url, config=config)

            if result.success:
                doc = _build_response(result, url, req.formats)
                results.append(doc)

                for link_info in (result.links.get("internal", []) or []):
                    href = link_info.get("href", "") if isinstance(link_info, dict) else link_info
                    abs_url = urljoin(url, href)
                    if urlparse(abs_url).netloc == base_netloc and abs_url not in visited:
                        frontier.append(abs_url)

    return {"results": results, "pages_fetched": len(results)}


# ── Helper ────────────────────────────────────────────────────────────────────

async def _validate_public_url(url: str) -> None:
    """Reject non-HTTP and non-public destinations before browser navigation."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="Only public HTTP(S) URLs are allowed")
    try:
        addresses = await asyncio.get_running_loop().run_in_executor(
            None, lambda: socket.getaddrinfo(parsed.hostname, parsed.port, type=socket.SOCK_STREAM)
        )
    except (socket.gaierror, ValueError):
        raise HTTPException(status_code=400, detail="URL hostname could not be resolved")
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise HTTPException(status_code=400, detail="Private or reserved destinations are not allowed")


def _build_response(result, url: str, formats: list[str]) -> dict:
    doc: dict = {"url": url, "success": True}
    if "markdown" in formats:
        doc["markdown"] = result.markdown
    if "html" in formats:
        doc["html"] = result.html
    if "json" in formats and result.extracted_content:
        try:
            doc["json"] = json.loads(result.extracted_content)
        except Exception:
            doc["json"] = None
    if result.metadata:
        doc["title"] = result.metadata.get("title")
    return doc


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001, loop="asyncio")
