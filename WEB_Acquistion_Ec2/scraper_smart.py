"""
Smart Parts Scraper — Analyzes site structure and adapts to find all parts

This script:
1. Loads the homepage and analyzes the HTML structure
2. Looks for product listing patterns (tables, grids, lists)
3. Finds all product/part links from listing pages
4. Extracts detailed data from each part page
5. Saves to JSON and CSV

Run: python scraper_smart.py
"""

import sys
import json
import csv
import re
import asyncio
from urllib.parse import urljoin, urlparse
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, BrowserConfig
from bs4 import BeautifulSoup

TARGET = "https://www.partshotlines.com"
OUT_JSON = Path("parts_smart.json")
OUT_CSV = Path("parts_smart.csv")


def extract_images(soup: BeautifulSoup, base_url: str) -> list[str]:
    """Extract product images."""
    images = []
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
        if not src or len(src) < 5:
            continue
        try:
            abs_src = urljoin(base_url, src)
            if any(x in abs_src.lower() for x in ["logo", "icon", "banner", "pixel"]):
                continue
            images.append(abs_src)
        except:
            pass
    return list(dict.fromkeys(images))


def extract_part_data(soup: BeautifulSoup, url: str) -> dict:
    """Extract part information from a detail page."""
    data = {"url": url}

    # Title
    h1 = soup.find("h1")
    if h1:
        data["name"] = h1.get_text(strip=True)

    # Look for any text that looks like a part number
    text = soup.get_text()

    # Part number patterns
    for pattern in [
        r"Part\s*(?:No|Number|#)\s*[:\-]?\s*([A-Z0-9\-]+)",
        r"SKU\s*[:\-]?\s*([A-Z0-9\-]+)",
        r"Item\s*(?:No|#)\s*[:\-]?\s*([A-Z0-9\-]+)",
    ]:
        match = re.search(pattern, text, re.I)
        if match:
            data["part_number"] = match.group(1).strip()
            break

    # Price
    price_match = re.search(r"\$[\d,]+\.?\d*", text)
    if price_match:
        data["price"] = price_match.group(0)

    # Description from meta or first paragraph
    meta_desc = soup.find("meta", {"name": "description"})
    if meta_desc:
        data["description"] = meta_desc.get("content", "").strip()[:200]

    # Images
    images = extract_images(soup, url)
    data["images"] = images
    data["image_count"] = len(images)

    return data


async def scrape_with_js(crawler, url: str, js_code: str = "") -> tuple:
    """Scrape a page with optional JavaScript execution."""
    config = CrawlerRunConfig(
        cache_mode="bypass",
        page_timeout=45000,
        wait_for="body",
        js_code=js_code or "window.scrollTo(0, document.body.scrollHeight); await new Promise(r => setTimeout(r, 1000));",
    )
    result = await crawler.arun(url=url, config=config)
    return result, result.html or ""


async def main():
    print(f"\n{'='*70}")
    print(f"  Smart Parts Scraper — {TARGET}")
    print(f"{'='*70}\n")

    browser_cfg = BrowserConfig(
        headless=True,
        viewport_width=1920,
        viewport_height=1080,
        ignore_https_errors=True,
    )

    all_parts = []
    part_urls = set()

    async with AsyncWebCrawler(config=browser_cfg) as crawler:

        # Step 1: Analyze homepage structure
        print("[1/4] Analyzing homepage structure...")
        result, html = await scrape_with_js(crawler, TARGET)
        soup = BeautifulSoup(html, "html.parser")

        # Find all links on homepage
        all_links = set()
        for a in soup.find_all("a", href=True):
            href = a.get("href", "").strip()
            if href and not href.startswith("#"):
                abs_url = urljoin(TARGET, href)
                if urlparse(abs_url).netloc == urlparse(TARGET).netloc:
                    all_links.add(abs_url.split("#")[0])

        print(f"   Found {len(all_links)} links on homepage")

        # Find likely product/part URLs
        product_patterns = [
            r"/parts?/",
            r"/product",
            r"/item",
            r"/detail",
            r"/sku",
            r"\.php\?.*id=",
            r"\.php\?.*part",
        ]

        for link in all_links:
            for pattern in product_patterns:
                if re.search(pattern, link, re.I):
                    part_urls.add(link)
                    break

        print(f"   Identified {len(part_urls)} candidate part URLs\n")

        # Step 2: If no parts found, try common paths
        if not part_urls:
            print("[2/4] No parts found in links — trying common paths...")
            common_paths = [
                "/parts/",
                "/products/",
                "/catalog/",
                "/inventory/",
                "/browse/",
            ]

            for path in common_paths:
                test_url = urljoin(TARGET, path)
                print(f"   Testing {test_url}")
                result, test_html = await scrape_with_js(crawler, test_url)
                if result.success and test_html:
                    test_soup = BeautifulSoup(test_html, "html.parser")

                    # Look for product links on this page
                    for a in test_soup.find_all("a", href=True):
                        href = a.get("href", "").strip()
                        if href:
                            abs_url = urljoin(test_url, href)
                            if urlparse(abs_url).netloc == urlparse(TARGET).netloc:
                                clean_url = abs_url.split("#")[0]
                                # Look for detail pages
                                if any(x in clean_url.lower() for x in ["id=", "part=", "item=", "/part-", "/product-"]):
                                    part_urls.add(clean_url)

                    if part_urls:
                        print(f"   ✓ Found {len(part_urls)} parts at {path}")
                        break

        print(f"   Total part URLs to extract: {len(part_urls)}\n")

        # Step 3: Extract data from each part
        if part_urls:
            print(f"[3/4] Extracting data from {len(part_urls)} parts...")

            for i, part_url in enumerate(sorted(list(part_urls))[:500], 1):
                if i % 50 == 0:
                    print(f"   [{i}/{min(len(part_urls), 500)}]")

                try:
                    result, part_html = await scrape_with_js(crawler, part_url)
                    if result.success and part_html:
                        part_soup = BeautifulSoup(part_html, "html.parser")
                        part_data = extract_part_data(part_soup, part_url)
                        all_parts.append(part_data)

                    await asyncio.sleep(0.1)
                except Exception as e:
                    print(f"   Error on {part_url}: {e}")

            print(f"   ✓ Extracted {len(all_parts)} parts\n")
        else:
            print("[3/4] No part URLs found — extracting from homepage...\n")
            part_soup = BeautifulSoup(html, "html.parser")
            part_data = extract_part_data(part_soup, TARGET)
            all_parts.append(part_data)

        # Step 4: Save results
        print("[4/4] Saving results...")

        # JSON
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump({
                "metadata": {
                    "target": TARGET,
                    "total_parts": len(all_parts),
                    "total_images": sum(p.get("image_count", 0) for p in all_parts),
                },
                "parts": all_parts,
            }, f, indent=2, ensure_ascii=False)
        print(f"   ✓ JSON: {OUT_JSON.resolve()}")

        # CSV
        if all_parts:
            with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=["url", "name", "part_number", "price", "description", "image_count", "images"],
                    extrasaction="ignore"
                )
                writer.writeheader()
                for part in all_parts:
                    row = {**part}
                    row["images"] = " | ".join(part.get("images", []))
                    writer.writerow(row)
            print(f"   ✓ CSV:  {OUT_CSV.resolve()}")

        # Summary
        print(f"\n{'='*70}")
        print(f"  COMPLETE")
        print(f"  Parts extracted: {len(all_parts)}")
        print(f"  Total images: {sum(p.get('image_count', 0) for p in all_parts)}")
        print(f"{'='*70}\n")

        if all_parts:
            print("Sample parts:")
            for part in all_parts[:5]:
                print(f"  • {part.get('name', 'N/A')}")
                if part.get('part_number'):
                    print(f"    Part#: {part['part_number']}")
                print(f"    Price: {part.get('price', 'N/A')} | Images: {part.get('image_count', 0)}")


if __name__ == "__main__":
    asyncio.run(main())
