"""
Auto-Discovery and Extraction Script for partshotlines.com

Steps:
1. Scrape homepage to find product/part links
2. Analyze a sample page's HTML to detect part data patterns
3. Extract all parts with images into JSON + CSV

Run: python discover_and_extract.py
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
OUT_JSON = Path("parts_data.json")
OUT_CSV  = Path("parts_data.csv")
MAX_PAGES = 50  # cap — increase once confirmed working


# ── Helpers ───────────────────────────────────────────────────────────────────

def is_part_url(url: str) -> bool:
    """Heuristic: URLs that look like product/part detail pages."""
    patterns = [
        r"/part[s]?/", r"/product[s]?/", r"/item[s]?/",
        r"/detail", r"/listing", r"[?&]part", r"[?&]item",
        r"/p/", r"/pd/", r"\d{4,}",   # URLs with long numeric IDs
    ]
    return any(re.search(p, url, re.I) for p in patterns)


def extract_images(soup: BeautifulSoup, base_url: str) -> list[str]:
    """Pull all meaningful image URLs from a page."""
    images = []
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
        if not src:
            continue
        abs_src = urljoin(base_url, src)
        # Skip tiny icons/logos (usually < 10px or tracker pixels)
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
    return list(dict.fromkeys(images))  # dedupe, preserve order


def auto_detect_fields(soup: BeautifulSoup) -> dict:
    """
    Heuristically detect part data fields from page HTML.
    Returns a dict of {field_name: value} found on the page.
    """
    data = {}

    # Part number — look for labels like "Part #", "SKU", "Item #"
    for label_text in ["part number", "part no", "part #", "sku", "item #", "item number"]:
        for el in soup.find_all(string=re.compile(label_text, re.I)):
            parent = el.parent
            # Value is usually the next sibling or parent's next sibling
            nxt = parent.find_next_sibling()
            if nxt and nxt.get_text(strip=True):
                data["part_number"] = nxt.get_text(strip=True)
                break
            # Or the text after the colon in the same element
            full = parent.get_text(strip=True)
            match = re.search(r"(?:part\s*(?:number|no|#)|sku|item\s*#?)\s*[:\-]?\s*(.+)", full, re.I)
            if match:
                data["part_number"] = match.group(1).strip()
                break

    # Title / part name — h1 is almost always the product name
    h1 = soup.find("h1")
    if h1:
        data["name"] = h1.get_text(strip=True)

    # Price — look for dollar signs
    price_patterns = [
        r'\$[\d,]+\.?\d*',
        r'[\d,]+\.?\d*\s*USD',
    ]
    for pattern in price_patterns:
        match = re.search(pattern, soup.get_text())
        if match:
            data["price"] = match.group(0).strip()
            break

    # Description — meta description is reliable
    meta_desc = soup.find("meta", {"name": "description"})
    if meta_desc:
        data["description"] = meta_desc.get("content", "").strip()

    # Fallback description — first substantial paragraph
    if not data.get("description"):
        for p in soup.find_all("p"):
            text = p.get_text(strip=True)
            if len(text) > 50:
                data["description"] = text[:500]
                break

    # Brand / manufacturer
    for label_text in ["brand", "manufacturer", "make", "mfr"]:
        for el in soup.find_all(string=re.compile(r'\b' + label_text + r'\b', re.I)):
            parent = el.parent
            nxt = parent.find_next_sibling()
            if nxt and nxt.get_text(strip=True):
                data["brand"] = nxt.get_text(strip=True)
                break

    # Category from breadcrumbs
    breadcrumb = soup.find(class_=re.compile(r"breadcrumb", re.I))
    if breadcrumb:
        crumbs = [a.get_text(strip=True) for a in breadcrumb.find_all("a")]
        if crumbs:
            data["category"] = " > ".join(crumbs)

    return data


async def scrape_page(crawler, url: str) -> tuple[dict, str]:
    """Scrape a single URL, return (extracted_data, raw_html)."""
    config = CrawlerRunConfig(
        cache_mode="bypass",
        page_timeout=45000,
        wait_for="body",
    )
    result = await crawler.arun(url=url, config=config)
    if not result.success:
        return {}, ""
    return result, result.html or ""


# ── Main pipeline ─────────────────────────────────────────────────────────────

async def main():
    print(f"\n{'='*60}")
    print(f"  Parts Extraction — {TARGET}")
    print(f"{'='*60}\n")

    browser_cfg = BrowserConfig(
        headless=True,
        viewport_width=1920,
        viewport_height=1080,
        ignore_https_errors=True,   # handle SSL quirks
    )

    async with AsyncWebCrawler(config=browser_cfg) as crawler:

        # ── Step 1: Scrape homepage ──────────────────────────────────────────
        print("[1/4] Scraping homepage to discover links...")
        result, homepage_html = await scrape_page(crawler, TARGET)

        if not homepage_html:
            print("ERROR: Could not load homepage. Is the server reachable?")
            return

        soup_home = BeautifulSoup(homepage_html, "html.parser")

        # Collect all internal links
        all_links: list[str] = []
        for a in soup_home.find_all("a", href=True):
            href = a["href"]
            abs_url = urljoin(TARGET, href)
            if urlparse(abs_url).netloc == urlparse(TARGET).netloc:
                all_links.append(abs_url)

        all_links = list(dict.fromkeys(all_links))  # dedupe
        print(f"   Found {len(all_links)} internal links on homepage")

        # Filter to part/product URLs
        part_links = [u for u in all_links if is_part_url(u)]

        # If heuristic finds nothing, take all unique internal links as candidates
        if not part_links:
            print("   No part URLs detected by heuristic — using all internal links")
            part_links = all_links

        print(f"   Identified {len(part_links)} candidate part/product URLs\n")

        # ── Step 2: Analyze a sample page ───────────────────────────────────
        sample_url = part_links[0] if part_links else TARGET
        print(f"[2/4] Analyzing sample page structure: {sample_url}")
        sample_result, sample_html = await scrape_page(crawler, sample_url)

        soup_sample = BeautifulSoup(sample_html, "html.parser")
        sample_fields = auto_detect_fields(soup_sample)
        sample_images = extract_images(soup_sample, sample_url)

        print(f"   Detected fields: {list(sample_fields.keys())}")
        print(f"   Detected images: {len(sample_images)}")
        print(f"   Sample data preview:")
        for k, v in sample_fields.items():
            print(f"     {k}: {str(v)[:80]}")
        print()

        # ── Step 3: Crawl all part pages ─────────────────────────────────────
        urls_to_crawl = part_links[:MAX_PAGES]
        print(f"[3/4] Extracting {len(urls_to_crawl)} pages (max {MAX_PAGES})...")

        all_parts: list[dict] = []
        failed: list[str] = []

        for i, url in enumerate(urls_to_crawl, 1):
            print(f"   [{i}/{len(urls_to_crawl)}] {url}", end=" ... ")
            try:
                res, html = await scrape_page(crawler, url)
                if not html:
                    print("FAILED")
                    failed.append(url)
                    continue

                soup = BeautifulSoup(html, "html.parser")
                fields = auto_detect_fields(soup)
                images = extract_images(soup, url)

                part = {
                    "url": url,
                    **fields,
                    "images": images,
                    "markdown_preview": (res.markdown or "")[:300] if res else "",
                }
                all_parts.append(part)
                print(f"OK — {len(images)} images, fields: {list(fields.keys())}")

            except Exception as e:
                print(f"ERROR: {e}")
                failed.append(url)

            # Polite delay
            await asyncio.sleep(0.5)

        # ── Step 4: Save results ─────────────────────────────────────────────
        print(f"\n[4/4] Saving {len(all_parts)} parts...")

        # JSON — full data including image arrays
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(all_parts, f, indent=2, ensure_ascii=False)
        print(f"   JSON saved: {OUT_JSON.resolve()}")

        # CSV — flatten images to pipe-separated string
        if all_parts:
            # Build column list from all keys seen across all parts
            all_keys = ["url", "name", "part_number", "brand", "price",
                        "category", "description", "images", "markdown_preview"]
            extra_keys = [k for k in all_parts[0] if k not in all_keys]
            fieldnames = all_keys + extra_keys

            with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                writer.writeheader()
                for part in all_parts:
                    row = {**part}
                    row["images"] = " | ".join(part.get("images", []))
                    writer.writerow(row)
            print(f"   CSV saved:  {OUT_CSV.resolve()}")

        # Summary
        print(f"\n{'='*60}")
        print(f"  DONE")
        print(f"  Parts extracted : {len(all_parts)}")
        print(f"  Failed pages    : {len(failed)}")
        print(f"  Output files    : {OUT_JSON.name}, {OUT_CSV.name}")
        print(f"{'='*60}\n")

        if failed:
            print("Failed URLs:")
            for u in failed:
                print(f"  {u}")


if __name__ == "__main__":
    asyncio.run(main())
