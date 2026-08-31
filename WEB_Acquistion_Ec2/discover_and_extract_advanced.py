"""
Advanced Auto-Discovery and Extraction for partshotlines.com

Navigates:
- Category dropdowns/menus
- Subcategories
- Pagination (Next page buttons)
- Dynamic content loading

Extracts all parts with images to JSON + CSV

Run: python discover_and_extract_advanced.py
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
OUT_JSON = Path("parts_data_complete.json")
OUT_CSV  = Path("parts_data_complete.csv")
MAX_PAGES_PER_CATEGORY = 100
MAX_TOTAL_PARTS = 5000


# ── Helpers ───────────────────────────────────────────────────────────────────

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

    for label_text in ["brand", "manufacturer", "make", "mfr"]:
        for el in soup.find_all(string=re.compile(r'\b' + label_text + r'\b', re.I)):
            parent = el.parent
            nxt = parent.find_next_sibling()
            if nxt and nxt.get_text(strip=True):
                data["brand"] = nxt.get_text(strip=True)
                break

    breadcrumb = soup.find(class_=re.compile(r"breadcrumb", re.I))
    if breadcrumb:
        crumbs = [a.get_text(strip=True) for a in breadcrumb.find_all("a")]
        if crumbs:
            data["category"] = " > ".join(crumbs)

    return data


async def scrape_page(crawler, url: str, wait_for: str = "body") -> tuple:
    """Scrape a page with JavaScript execution."""
    config = CrawlerRunConfig(
        cache_mode="bypass",
        page_timeout=60000,
        wait_for=f"css:{wait_for}" if not wait_for.startswith("css:") else wait_for,
        js_code="""
            // Scroll to load lazy images
            window.scrollTo(0, document.body.scrollHeight);
            // Wait for potential AJAX
            await new Promise(r => setTimeout(r, 1000));
        """,
    )
    result = await crawler.arun(url=url, config=config)
    return result, result.html or ""


async def discover_all_part_urls(crawler) -> Set[str]:
    """
    Navigate through all categories, subcategories, and paginated results.
    Return set of all unique part/product URLs found.
    """
    visited_urls: Set[str] = set()
    urls_to_visit: Set[str] = {TARGET}
    part_urls: Set[str] = set()

    base_netloc = urlparse(TARGET).netloc

    print("   [Discovery] Starting from homepage...")
    visited_urls.add(TARGET)

    # First pass: homepage to find category/navigation links
    result, html = await scrape_page(crawler, TARGET)
    soup = BeautifulSoup(html, "html.parser")

    # Look for category links, dropdown items, menu items
    category_selectors = [
        ("a", {"href": re.compile(r"/categor|/cat|/browse", re.I)}),
        ("a", {"class": re.compile(r"categor|menu|nav", re.I)}),
    ]

    for tag, attrs in category_selectors:
        for elem in soup.find_all(tag, attrs):
            href = elem.get("href")
            if href:
                abs_url = urljoin(TARGET, href)
                if urlparse(abs_url).netloc == base_netloc:
                    urls_to_visit.add(abs_url)

    print(f"   Found {len(urls_to_visit)} initial navigation URLs")

    # BFS through all discovered pages
    iteration = 0
    while urls_to_visit and iteration < 200:  # safety limit
        iteration += 1
        current_url = urls_to_visit.pop()

        if current_url in visited_urls:
            continue

        visited_urls.add(current_url)
        print(f"   [{iteration}] Crawling: {current_url[:80]}")

        try:
            result, html = await scrape_page(crawler, current_url)
            if not html:
                continue

            soup = BeautifulSoup(html, "html.parser")

            # Collect ALL internal links
            for a in soup.find_all("a", href=True):
                href = a["href"]
                abs_url = urljoin(TARGET, href)

                if urlparse(abs_url).netloc != base_netloc:
                    continue

                # Remove anchors/params for deduping
                clean_url = abs_url.split("#")[0]

                # Part URLs: detect from pattern
                if any(x in clean_url.lower() for x in ["/part", "/product", "/item", "/detail", "sku=", "item_id="]):
                    part_urls.add(clean_url)

                # Navigation URLs: add to queue if not visited
                if any(x in clean_url.lower() for x in ["/categor", "/cat", "/browse", "/search", "page=", "p="]):
                    if clean_url not in visited_urls:
                        urls_to_visit.add(clean_url)

            # Look for pagination "Next" button and add to queue
            next_buttons = soup.find_all("a", string=re.compile(r"next|>", re.I))
            for btn in next_buttons:
                next_url = btn.get("href")
                if next_url:
                    abs_next = urljoin(TARGET, next_url)
                    if urlparse(abs_next).netloc == base_netloc and abs_next not in visited_urls:
                        urls_to_visit.add(abs_next)

            await asyncio.sleep(0.3)  # polite delay

        except Exception as e:
            print(f"      ERROR: {e}")
            continue

    print(f"\n   Discovery complete:")
    print(f"   - Pages visited: {len(visited_urls)}")
    print(f"   - Part URLs found: {len(part_urls)}\n")

    return part_urls


async def main():
    print(f"\n{'='*70}")
    print(f"  ADVANCED Parts Extraction — {TARGET}")
    print(f"  Navigates categories, subcategories, pagination, and dynamic content")
    print(f"{'='*70}\n")

    browser_cfg = BrowserConfig(
        headless=True,
        viewport_width=1920,
        viewport_height=1080,
        ignore_https_errors=True,
    )

    async with AsyncWebCrawler(config=browser_cfg) as crawler:

        # ── Step 1: Discover all part URLs ───────────────────────────────────
        print("[1/3] Discovering all part URLs through navigation...\n")
        part_urls = await discover_all_part_urls(crawler)

        if not part_urls:
            print("ERROR: No part URLs found. Check the site structure.")
            return

        part_urls_list = sorted(list(part_urls))[:MAX_TOTAL_PARTS]
        print(f"Crawling {len(part_urls_list)} parts\n")

        # ── Step 2: Extract all parts ────────────────────────────────────────
        print(f"[2/3] Extracting {len(part_urls_list)} parts...")

        all_parts: list[dict] = []
        failed: list[str] = []

        for i, url in enumerate(part_urls_list, 1):
            if i % 10 == 0:
                print(f"   Progress: {i}/{len(part_urls_list)} ({100*i//len(part_urls_list)}%)")

            try:
                res, html = await scrape_page(crawler, url)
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

            # Polite crawling
            await asyncio.sleep(0.2)

        print(f"   Extracted {len(all_parts)} parts successfully\n")

        # ── Step 3: Save results ─────────────────────────────────────────────
        print(f"[3/3] Saving {len(all_parts)} parts to files...")

        # JSON
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump({
                "metadata": {
                    "total_parts": len(all_parts),
                    "failed_urls": len(failed),
                    "target": TARGET,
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
        print(f"  Total parts extracted: {len(all_parts)}")
        print(f"  Failed URLs: {len(failed)}")
        print(f"  Images extracted: {sum(p.get('image_count', 0) for p in all_parts)}")
        print(f"{'='*70}\n")

        if all_parts:
            print(f"Sample parts:")
            for part in all_parts[:3]:
                print(f"  • {part.get('name', 'N/A')} ({part.get('part_number', 'N/A')})")
                print(f"    Price: {part.get('price', 'N/A')} | Images: {part.get('image_count', 0)}")


if __name__ == "__main__":
    asyncio.run(main())
