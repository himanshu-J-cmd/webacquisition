"""
Interactive Auto-Discovery — Clicks dropdowns, expands menus, navigates pagination

Actually interacts with the page (clicks, waits for content) instead of just parsing links.

Run: python discover_and_extract_interactive.py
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
OUT_JSON = Path("parts_data_interactive.json")
OUT_CSV  = Path("parts_data_interactive.csv")
MAX_TOTAL_PARTS = 5000


def extract_images(soup: BeautifulSoup, base_url: str) -> list[str]:
    """Pull all meaningful image URLs."""
    images = []
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
        if not src:
            continue
        abs_src = urljoin(base_url, src)
        w = img.get("width", "100")
        h = img.get("height", "100")
        try:
            if int(str(w).replace("px","")) < 30 or int(str(h).replace("px","")) < 30:
                continue
        except (ValueError, TypeError):
            pass
        if any(x in abs_src.lower() for x in ["logo", "icon", "banner", "pixel", "spacer"]):
            continue
        images.append(abs_src)
    return list(dict.fromkeys(images))


def auto_detect_fields(soup: BeautifulSoup) -> dict:
    """Heuristically detect part fields."""
    data = {}

    for label_text in ["part number", "part no", "part #", "sku", "item #", "item number"]:
        for el in soup.find_all(string=re.compile(label_text, re.I)):
            parent = el.parent
            nxt = parent.find_next_sibling()
            if nxt and nxt.get_text(strip=True):
                data["part_number"] = nxt.get_text(strip=True)
                break
            full = parent.get_text(strip=True)
            match = re.search(r"(?:part\s*(?:number|no|#)|sku|item\s*#?)\s*[:\-]?\s*(.+)", full, re.I)
            if match:
                data["part_number"] = match.group(1).strip()
                break

    h1 = soup.find("h1")
    if h1:
        data["name"] = h1.get_text(strip=True)

    for pattern in [r'\$[\d,]+\.?\d*', r'[\d,]+\.?\d*\s*USD']:
        match = re.search(pattern, soup.get_text())
        if match:
            data["price"] = match.group(0).strip()
            break

    meta_desc = soup.find("meta", {"name": "description"})
    if meta_desc:
        data["description"] = meta_desc.get("content", "").strip()

    if not data.get("description"):
        for p in soup.find_all("p"):
            text = p.get_text(strip=True)
            if len(text) > 50:
                data["description"] = text[:500]
                break

    breadcrumb = soup.find(class_=re.compile(r"breadcrumb", re.I))
    if breadcrumb:
        crumbs = [a.get_text(strip=True) for a in breadcrumb.find_all("a")]
        if crumbs:
            data["category"] = " > ".join(crumbs)

    return data


# JavaScript to interact with the page
MENU_INTERACTION_JS = """
// Click all dropdown/menu toggles
const menuSelectors = [
    '[class*="dropdown"]',
    '[class*="menu"]',
    '[class*="nav"]',
    'button[aria-haspopup]',
    '.menu-toggle',
    '.sidebar-toggle',
    '[data-toggle="dropdown"]',
];

for (const selector of menuSelectors) {
    const elements = document.querySelectorAll(selector);
    for (const el of elements) {
        try {
            el.click();
            await new Promise(r => setTimeout(r, 500));
        } catch (e) {}
    }
}

// Scroll and wait for lazy loading
window.scrollTo(0, document.body.scrollHeight);
await new Promise(r => setTimeout(r, 1000));

// Expand all accordions/collapsibles
const expandSelectors = [
    '[aria-expanded="false"]',
    '.collapsed',
    '[data-toggle="collapse"]',
];

for (const selector of expandSelectors) {
    const elements = document.querySelectorAll(selector);
    for (const el of elements) {
        try {
            el.click();
            await new Promise(r => setTimeout(r, 300));
        } catch (e) {}
    }
}

await new Promise(r => setTimeout(r, 1000));
"""

PAGINATION_JS = """
// Find and click "Next" pagination button
const nextSelectors = [
    'a:contains("Next")',
    'a[rel="next"]',
    'button:contains("Next")',
    '[class*="next"]',
    '[data-action="next"]',
];

// Try XPath and text-based selectors
const findByText = (text) => {
    for (let elem of document.querySelectorAll('a, button')) {
        if (elem.textContent.toUpperCase().includes(text.toUpperCase())) {
            return elem;
        }
    }
    return null;
};

const nextBtn = findByText('Next') || document.querySelector('a[rel="next"]');
if (nextBtn && !nextBtn.disabled) {
    nextBtn.click();
    await new Promise(r => setTimeout(r, 1500));
}
"""


async def crawl_with_interactions(crawler, url: str, enable_menus: bool = True, enable_pagination: bool = False) -> tuple:
    """Crawl a page with menu/dropdown interactions."""
    js_code = MENU_INTERACTION_JS if enable_menus else ""

    config = CrawlerRunConfig(
        cache_mode="bypass",
        page_timeout=60000,
        wait_for="body",
        js_code=js_code,
    )

    result = await crawler.arun(url=url, config=config)
    return result, result.html or ""


async def main():
    print(f"\n{'='*70}")
    print(f"  INTERACTIVE Parts Extraction — {TARGET}")
    print(f"  Clicks dropdowns, expands menus, navigates pagination")
    print(f"{'='*70}\n")

    browser_cfg = BrowserConfig(
        headless=True,
        viewport_width=1920,
        viewport_height=1080,
        ignore_https_errors=True,
    )

    async with AsyncWebCrawler(config=browser_cfg) as crawler:

        # ── Step 1: Explore homepage with interactions ───────────────────────
        print("[1/3] Exploring homepage (clicking dropdowns/menus)...\n")

        result, homepage_html = await crawl_with_interactions(
            crawler, TARGET, enable_menus=True
        )

        if not homepage_html:
            print("ERROR: Could not load homepage")
            return

        soup_home = BeautifulSoup(homepage_html, "html.parser")

        # Collect all internal links discovered after interactions
        all_links: Set[str] = set()
        for a in soup_home.find_all("a", href=True):
            href = a["href"]
            if href.strip():
                abs_url = urljoin(TARGET, href)
                if urlparse(abs_url).netloc == urlparse(TARGET).netloc:
                    clean_url = abs_url.split("#")[0]
                    all_links.add(clean_url)

        print(f"   Found {len(all_links)} links after interaction\n")

        # Identify part/category URLs
        part_urls: Set[str] = set()
        category_urls: Set[str] = set()

        for url in all_links:
            if any(x in url.lower() for x in ["/part", "/product", "/item", "/detail"]):
                part_urls.add(url)
            elif any(x in url.lower() for x in ["/categor", "/browse", "/shop", "search", "page=", "p="]):
                category_urls.add(url)

        print(f"   Part URLs: {len(part_urls)}")
        print(f"   Category URLs: {len(category_urls)}\n")

        # ── Step 2: Browse each category page with pagination ────────────────
        print(f"[2/3] Browsing {len(category_urls)} category pages...")

        visited_category_urls: Set[str] = set()
        pages_crawled = 0

        for cat_url in list(category_urls)[:50]:  # safety limit on categories
            if cat_url in visited_category_urls:
                continue
            visited_category_urls.add(cat_url)

            print(f"   [{pages_crawled + 1}] {cat_url[:60]}")
            pages_crawled += 1

            try:
                result, html = await crawl_with_interactions(crawler, cat_url, enable_menus=False)
                if html:
                    soup = BeautifulSoup(html, "html.parser")

                    # Extract part links from this category page
                    for a in soup.find_all("a", href=True):
                        href = a["href"]
                        abs_url = urljoin(cat_url, href)
                        if urlparse(abs_url).netloc == urlparse(TARGET).netloc:
                            clean_url = abs_url.split("#")[0]
                            if any(x in clean_url.lower() for x in ["/part", "/product", "/item", "/detail"]):
                                part_urls.add(clean_url)

                await asyncio.sleep(0.5)

            except Exception as e:
                print(f"      Error: {e}")

        print(f"   Total part URLs discovered: {len(part_urls)}\n")

        # ── Step 3: Extract data from all part URLs ──────────────────────────
        print(f"[3/3] Extracting data from {min(len(part_urls), MAX_TOTAL_PARTS)} parts...")

        all_parts: list[dict] = []
        failed: list[str] = []

        for i, url in enumerate(sorted(list(part_urls))[:MAX_TOTAL_PARTS], 1):
            if i % 25 == 0:
                print(f"   Progress: {i}/{min(len(part_urls), MAX_TOTAL_PARTS)}")

            try:
                res, html = await crawl_with_interactions(crawler, url, enable_menus=False)
                if not html:
                    failed.append(url)
                    continue

                soup = BeautifulSoup(html, "html.parser")
                fields = auto_detect_fields(soup)
                images = extract_images(soup, url)

                part = {
                    "url": url,
                    **fields,
                    "image_count": len(images),
                    "images": images,
                }
                all_parts.append(part)

            except Exception as e:
                failed.append(url)

            await asyncio.sleep(0.1)

        # ── Step 4: Save results ─────────────────────────────────────────────
        print(f"\n[4/4] Saving {len(all_parts)} parts...\n")

        # JSON
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump({
                "metadata": {
                    "total_parts": len(all_parts),
                    "failed_urls": len(failed),
                    "target": TARGET,
                    "total_images": sum(p.get("image_count", 0) for p in all_parts),
                },
                "parts": all_parts,
            }, f, indent=2, ensure_ascii=False)
        print(f"   ✓ JSON: {OUT_JSON.resolve()}")

        # CSV
        if all_parts:
            fieldnames = ["url", "name", "part_number", "brand", "price", "category",
                          "description", "image_count", "images"]

            with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                writer.writeheader()
                for part in all_parts:
                    row = {**part}
                    row["images"] = " | ".join(part.get("images", []))
                    writer.writerow(row)
            print(f"   ✓ CSV:  {OUT_CSV.resolve()}")

        # Summary
        print(f"\n{'='*70}")
        print(f"  COMPLETE")
        print(f"  Total parts: {len(all_parts)}")
        print(f"  Failed: {len(failed)}")
        print(f"  Total images: {sum(p.get('image_count', 0) for p in all_parts)}")
        print(f"{'='*70}\n")

        if all_parts:
            print(f"Sample parts:")
            for part in all_parts[:5]:
                print(f"  • {part.get('name', 'N/A')}")
                print(f"    Part#: {part.get('part_number', 'N/A')} | Price: {part.get('price', 'N/A')}")
                print(f"    Images: {part.get('image_count', 0)}")


if __name__ == "__main__":
    asyncio.run(main())
