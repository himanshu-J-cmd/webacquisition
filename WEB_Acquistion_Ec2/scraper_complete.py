"""
Complete Parts Scraper — Handles all navigation types and interactions

Detects and handles:
- Dropdown menus and toggles
- Search forms and filters
- Category/subcategory navigation
- Product grids and listings
- Pagination (buttons, links, AJAX)
- Dynamic JavaScript-rendered content
- Form submissions

Run: python scraper_complete.py
"""

import sys
import json
import csv
import re
import asyncio
from urllib.parse import urljoin, urlparse
from pathlib import Path
from typing import Set

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, BrowserConfig
from bs4 import BeautifulSoup

TARGET = "https://www.partshotlines.com"
OUT_JSON = Path("parts_complete.json")
OUT_CSV = Path("parts_complete.csv")
MAX_PARTS = 5000


# Comprehensive JavaScript to interact with everything on the page
INTERACTION_JS = """
// 1. Click all dropdown buttons/toggles
const clickElements = [
    'button', 'a[role="button"]', '[role="button"]',
    '[class*="toggle"]', '[class*="dropdown"]', '[class*="menu"]',
    '[aria-haspopup]', '.navbar-toggler', '.sidebar-toggle'
];

for (const selector of clickElements) {
    const elements = document.querySelectorAll(selector);
    for (const el of elements) {
        try {
            if (el.offsetParent !== null) {  // visible
                el.click();
                await new Promise(r => setTimeout(r, 200));
            }
        } catch (e) {}
    }
}

// 2. Expand all collapsed sections
const expandSelectors = [
    '[aria-expanded="false"]', '.collapsed', '[data-toggle="collapse"]',
    '[class*="accordion"]', '.collapse'
];

for (const selector of expandSelectors) {
    const elements = document.querySelectorAll(selector);
    for (const el of elements) {
        try {
            el.click();
            await new Promise(r => setTimeout(r, 150));
        } catch (e) {}
    }
}

// 3. Fill and submit search/filter forms
const forms = document.querySelectorAll('form');
for (const form of forms) {
    // Look for search inputs
    const searchInputs = form.querySelectorAll('input[type="search"], input[type="text"][name*="search"]');
    for (const input of searchInputs) {
        try {
            input.value = '';  // Clear to get all results
            const submitBtn = form.querySelector('button[type="submit"], input[type="submit"]');
            if (submitBtn) submitBtn.click();
            await new Promise(r => setTimeout(r, 1000));
        } catch (e) {}
    }
}

// 4. Scroll to trigger lazy loading
window.scrollTo(0, document.body.scrollHeight);
await new Promise(r => setTimeout(r, 500));

// 5. Scroll back to top to see all content
window.scrollTo(0, 0);
await new Promise(r => setTimeout(r, 300));

// 6. Scroll to bottom again (sometimes content loads progressively)
for (let i = 0; i < 5; i++) {
    window.scrollBy(0, window.innerHeight);
    await new Promise(r => setTimeout(r, 300));
}

await new Promise(r => setTimeout(r, 1000));
"""


def extract_images(soup: BeautifulSoup, base_url: str) -> list[str]:
    """Extract product images."""
    images = []
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-lazy-src") or img.get("data-image")
        if not src or len(src) < 5:
            continue
        try:
            abs_src = urljoin(base_url, src)
            # Skip logos, icons, decorations
            if any(x in abs_src.lower() for x in ["logo", "icon", "banner", "pixel", "spacer", "arrow", "button"]):
                continue
            images.append(abs_src)
        except:
            pass
    return list(dict.fromkeys(images))[:10]  # max 10 images per part


def extract_part_data(soup: BeautifulSoup, url: str) -> dict:
    """Extract comprehensive part data."""
    data = {"url": url}

    # Name/Title
    for selector in ["h1", "h2", "[class*='title']", "[class*='name']"]:
        elem = soup.select_one(selector)
        if elem:
            text = elem.get_text(strip=True)
            if len(text) > 3:
                data["name"] = text[:200]
                break

    # Part number
    text_content = soup.get_text()
    for pattern in [
        r"Part\s*(?:No\.|Number|#)\s*[:\-]?\s*([A-Z0-9\-\.]+)",
        r"SKU\s*[:\-]?\s*([A-Z0-9\-\.]+)",
        r"Item\s*(?:No\.|#)\s*[:\-]?\s*([A-Z0-9\-\.]+)",
    ]:
        match = re.search(pattern, text_content, re.I)
        if match:
            data["part_number"] = match.group(1).strip()
            break

    # Price
    price_match = re.search(r"\$[\d,]+\.?\d*|\d+\.?\d*\s*USD", text_content)
    if price_match:
        data["price"] = price_match.group(0).strip()

    # Description
    for meta in soup.find_all("meta", {"name": re.compile(r"description|og:description", re.I)}):
        desc = meta.get("content", "").strip()
        if desc and len(desc) > 10:
            data["description"] = desc[:300]
            break

    if not data.get("description"):
        for p in soup.find_all("p"):
            text = p.get_text(strip=True)
            if 50 < len(text) < 500:
                data["description"] = text
                break

    # Category/breadcrumb
    breadcrumb = soup.find(class_=re.compile(r"breadcrumb", re.I))
    if breadcrumb:
        crumbs = [a.get_text(strip=True) for a in breadcrumb.find_all("a")]
        if crumbs:
            data["category"] = " > ".join(crumbs)

    # Images
    images = extract_images(soup, url)
    data["images"] = images
    data["image_count"] = len(images)

    return data


async def scrape_page(crawler, url: str, with_interaction: bool = False) -> tuple:
    """Scrape a page."""
    config = CrawlerRunConfig(
        cache_mode="bypass",
        page_timeout=60000,
        wait_for="body",
        js_code=INTERACTION_JS if with_interaction else "window.scrollTo(0, document.body.scrollHeight); await new Promise(r => setTimeout(r, 1000));",
    )
    result = await crawler.arun(url=url, config=config)
    return result, result.html or ""


async def main():
    print(f"\n{'='*70}")
    print(f"  Complete Parts Scraper with Full Navigation")
    print(f"  Target: {TARGET}")
    print(f"{'='*70}\n")

    browser_cfg = BrowserConfig(
        headless=True,
        viewport_width=1920,
        viewport_height=1080,
        ignore_https_errors=True,
    )

    all_parts = []
    visited_urls: Set[str] = set()
    urls_to_crawl: Set[str] = {TARGET}
    base_netloc = urlparse(TARGET).netloc

    async with AsyncWebCrawler(config=browser_cfg) as crawler:

        iteration = 0
        while urls_to_crawl and len(all_parts) < MAX_PARTS and iteration < 200:
            iteration += 1

            current_url = urls_to_crawl.pop()

            if current_url in visited_urls:
                continue

            visited_urls.add(current_url)

            print(f"[{iteration}] Crawling: {current_url[:70]}")

            try:
                # First crawl: with full interaction (menus, forms, etc.)
                is_homepage = current_url == TARGET or "/index" in current_url.lower()
                result, html = await scrape_page(crawler, current_url, with_interaction=is_homepage)

                if not result.success or not html:
                    print(f"     FAILED: Could not load page")
                    continue

                soup = BeautifulSoup(html, "html.parser")

                # Detect if this is a product detail page or listing page
                is_detail_page = any(indicator in soup.get_text().lower() + current_url.lower()
                                    for indicator in ["part number", "sku", "price", "description", "qty", "quantity"])

                if is_detail_page:
                    # Extract product data
                    part_data = extract_part_data(soup, current_url)
                    if part_data.get("name") or part_data.get("part_number"):
                        all_parts.append(part_data)
                        print(f"     ✓ Extracted: {part_data.get('name', 'Unknown')[:50]}")

                # Find all links on this page
                for a in soup.find_all("a", href=True):
                    href = a.get("href", "").strip()
                    if not href or href.startswith(("#", "javascript:", "mailto:")):
                        continue

                    try:
                        abs_url = urljoin(current_url, href)
                        if urlparse(abs_url).netloc != base_netloc:
                            continue

                        clean_url = abs_url.split("#")[0].split("?utm")[0]  # Remove anchors and tracking params

                        if clean_url not in visited_urls:
                            urls_to_crawl.add(clean_url)
                    except:
                        pass

                await asyncio.sleep(0.2)

            except Exception as e:
                print(f"     ERROR: {str(e)[:80]}")

            print(f"     Parts so far: {len(all_parts)} | URLs queued: {len(urls_to_crawl)}")

        # Save results
        print(f"\n{'='*70}")
        print(f"  Extraction Complete")
        print(f"  Parts extracted: {len(all_parts)}")
        print(f"  Total images: {sum(p.get('image_count', 0) for p in all_parts)}")
        print(f"{'='*70}\n")

        # JSON
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump({
                "metadata": {
                    "target": TARGET,
                    "total_parts": len(all_parts),
                    "total_images": sum(p.get("image_count", 0) for p in all_parts),
                    "pages_crawled": len(visited_urls),
                },
                "parts": all_parts,
            }, f, indent=2, ensure_ascii=False)
        print(f"✓ JSON: {OUT_JSON.resolve()}")

        # CSV
        if all_parts:
            with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=["url", "name", "part_number", "price", "description", "category", "image_count", "images"],
                    extrasaction="ignore"
                )
                writer.writeheader()
                for part in all_parts:
                    row = {**part}
                    row["images"] = " | ".join(part.get("images", []))
                    writer.writerow(row)
            print(f"✓ CSV:  {OUT_CSV.resolve()}")

        # Sample output
        if all_parts:
            print(f"\nSample parts ({min(3, len(all_parts))} shown):")
            for part in all_parts[:3]:
                print(f"\n  • {part.get('name', 'Unknown')[:60]}")
                print(f"    URL: {part['url']}")
                if part.get('part_number'):
                    print(f"    Part#: {part['part_number']}")
                if part.get('price'):
                    print(f"    Price: {part['price']}")
                print(f"    Images: {part.get('image_count', 0)}")


if __name__ == "__main__":
    asyncio.run(main())
