#!/usr/bin/env python3
"""
Test Crawl4AI directly without Docker or Redis dependencies.
This uses the Crawl4AI library directly to scrape and extract content.
"""

import asyncio
import json
from crawl4ai import AsyncWebCrawler

async def scrape_url(url: str):
    """Scrape a single URL using Crawl4AI directly."""
    async with AsyncWebCrawler() as crawler:
        result = await crawler.arun(
            url=url,
            word_count_threshold=10,
            cache_mode="bypass"
        )
        return result

async def main():
    print("Testing Crawl4AI direct (no Docker needed)")
    print("=" * 60)

    # Test URL - simple product page
    test_url = "https://example.com"

    print(f"\nScraping: {test_url}")
    print("-" * 60)

    result = await scrape_url(test_url)

    if result.success:
        print(f"✓ Success!")
        print(f"\nMarkdown (first 500 chars):")
        print(result.markdown[:500] if result.markdown else "(No markdown)")

        print(f"\nHTML (first 500 chars):")
        print(result.html[:500] if result.html else "(No HTML)")

        # Save full results
        output = {
            "success": True,
            "url": test_url,
            "markdown": result.markdown,
            "html": result.html,
            "cached": result.cached if hasattr(result, 'cached') else False
        }

        with open("crawl_result.json", "w") as f:
            json.dump(output, f, indent=2)

        print(f"\nFull results saved to: crawl_result.json")
    else:
        print(f"✗ Failed: {result.error_message}")

if __name__ == "__main__":
    asyncio.run(main())
