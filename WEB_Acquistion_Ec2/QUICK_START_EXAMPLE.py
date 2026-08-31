#!/usr/bin/env python3
"""
Quick-Start Example: Crawl Any E-Commerce Site at Scale

This script demonstrates the simplest way to use the platform to discover
and extract products from any website with dropdowns, pagination, etc.

Usage:
    python QUICK_START_EXAMPLE.py

    Or with a custom URL:
    python QUICK_START_EXAMPLE.py "https://your-target-site.com"
"""

import requests
import json
import time
import sys
from pathlib import Path
from typing import Optional

# Configuration
API_BASE = "http://localhost:8000"  # Change to production URL if needed
API_KEY = "your-api-key-here"       # Get from platform operator

# For discovery endpoint (hosted on :8001)
DISCOVERY_BASE = "http://localhost:8001"


class EcommerceScraper:
    """Simple client for the Scraping Platform."""

    def __init__(self, base_url: str = API_BASE, api_key: str = API_KEY):
        self.base_url = base_url
        self.discovery_url = base_url.replace(":8000", ":8001")
        self.headers = {
            "Content-Type": "application/json",
            "X-API-Key": api_key
        }

    # ============ DISCOVERY (Universal Site Crawling) ============

    def start_discovery(
        self,
        seed_url: str,
        max_products: int = 500,
        interact_with_menus: bool = True,
        interact_with_pagination: bool = False,
        output_format: str = "json"
    ) -> str:
        """
        Start discovering products on any website.

        Args:
            seed_url: Website to crawl (e.g., "https://example.com")
            max_products: Maximum products to extract (default 500)
            interact_with_menus: Click dropdowns/accordions (default True)
            interact_with_pagination: Click "Next" pagination (default False)
            output_format: "json", "csv", or "ndjson"

        Returns:
            job_id: Use this to poll status and retrieve results
        """
        payload = {
            "seed_url": seed_url,
            "max_products": max_products,
            "interact_with_menus": interact_with_menus,
            "interact_with_pagination": interact_with_pagination,
            "output_format": output_format,
            "per_page_delay_ms": 500,  # Respectful rate limiting
        }

        response = requests.post(
            f"{self.discovery_url}/api/discover",
            json=payload,
            headers=self.headers,
            timeout=30
        )
        response.raise_for_status()

        job_id = response.json()["job_id"]
        print(f"✅ Discovery started: {job_id}")
        return job_id

    def get_discovery_status(self, job_id: str) -> dict:
        """Get current status of a discovery job."""
        response = requests.get(
            f"{self.discovery_url}/api/discover/{job_id}",
            headers=self.headers,
            timeout=10
        )
        response.raise_for_status()
        return response.json()

    def get_discovery_results(self, job_id: str) -> dict:
        """Get discovered products (JSON, CSV, or NDJSON format)."""
        response = requests.get(
            f"{self.discovery_url}/api/discover/{job_id}/results",
            headers=self.headers,
            timeout=30
        )
        response.raise_for_status()
        return response.json()

    def wait_for_discovery(
        self,
        job_id: str,
        poll_interval: int = 10,
        max_wait_seconds: Optional[int] = None
    ) -> dict:
        """
        Wait for discovery to complete and return results.

        Args:
            job_id: Job ID from start_discovery()
            poll_interval: How often to check status (seconds, default 10)
            max_wait_seconds: Maximum time to wait (None = unlimited)

        Returns:
            Dictionary with products
        """
        start_time = time.time()

        while True:
            elapsed = time.time() - start_time

            # Check timeout
            if max_wait_seconds and elapsed > max_wait_seconds:
                raise TimeoutError(
                    f"Discovery did not complete in {max_wait_seconds}s"
                )

            # Get status
            status = self.get_discovery_status(job_id)
            job_status = status.get("status")

            # Print progress
            if job_status == "running":
                products = status.get("products_found", 0)
                pages = status.get("pages_crawled", 0)
                print(f"⏳ {products} products found • {pages} pages crawled")
            else:
                print(f"📊 Status: {job_status}")

            # Handle completion
            if job_status == "completed":
                print("✅ Discovery completed!")
                return self.get_discovery_results(job_id)

            # Handle failure
            elif job_status == "failed":
                error = status.get("error", "Unknown error")
                raise Exception(f"❌ Discovery failed: {error}")

            # Handle cancellation
            elif job_status == "cancelled":
                raise Exception("❌ Discovery was cancelled")

            # Wait before next poll
            time.sleep(poll_interval)

    # ============ SINGLE PAGE SCRAPING ============

    def scrape_url(
        self,
        url: str,
        formats: list = ["markdown", "json"],
        schema: Optional[dict] = None,
        actions: Optional[list] = None
    ) -> dict:
        """
        Scrape a single URL.

        Args:
            url: URL to scrape
            formats: Formats to extract (markdown, html, json)
            schema: JSON schema for structured extraction
            actions: Browser actions to perform before extraction

        Returns:
            Dictionary with 'markdown', 'html', 'json_data' fields
        """
        payload = {
            "url": url,
            "formats": formats,
        }

        if schema:
            payload["schema"] = schema

        if actions:
            payload["actions"] = actions

        response = requests.post(
            f"{self.base_url}/scrape",
            json=payload,
            headers=self.headers,
            timeout=60
        )
        response.raise_for_status()

        return response.json()["document"]

    # ============ BATCH CRAWLING ============

    def start_crawl(
        self,
        seed_url: str,
        max_pages: int = 100,
        per_domain_delay_ms: int = 1000,
        include_paths: Optional[list] = None,
        exclude_paths: Optional[list] = None
    ) -> str:
        """
        Start crawling a website (following internal links).

        Args:
            seed_url: Starting URL
            max_pages: Maximum pages to crawl
            per_domain_delay_ms: Delay between requests
            include_paths: Glob patterns to include (e.g., ["/product/*"])
            exclude_paths: Glob patterns to exclude (e.g., ["/admin/*"])

        Returns:
            job_id: Use to poll status
        """
        payload = {
            "seed_url": seed_url,
            "max_pages": max_pages,
            "per_domain_delay_ms": per_domain_delay_ms,
        }

        if include_paths:
            payload["include_paths"] = include_paths

        if exclude_paths:
            payload["exclude_paths"] = exclude_paths

        response = requests.post(
            f"{self.base_url}/crawl",
            json=payload,
            headers=self.headers,
            timeout=30
        )
        response.raise_for_status()

        job_id = response.json()["job_id"]
        print(f"✅ Crawl started: {job_id}")
        return job_id

    def get_crawl_status(self, job_id: str) -> dict:
        """Get status of a crawl job."""
        response = requests.get(
            f"{self.base_url}/crawl/{job_id}",
            headers=self.headers,
            timeout=10
        )
        response.raise_for_status()
        return response.json()["job"]


def main():
    """
    Simple example: Discover products from a website.

    This demonstrates:
    1. Starting a discovery job
    2. Polling for completion
    3. Retrieving and saving results
    """

    # Get target URL from command line or use default
    if len(sys.argv) > 1:
        seed_url = sys.argv[1]
    else:
        # Example e-commerce site (change to your target)
        seed_url = "https://www.partshotlines.com"

    print(f"🎯 Target: {seed_url}\n")

    # Create scraper client
    scraper = EcommerceScraper(api_key=API_KEY)

    # Start discovery with menu interaction (handles dropdowns)
    print("Starting discovery with menu navigation...")
    job_id = scraper.start_discovery(
        seed_url=seed_url,
        max_products=500,
        interact_with_menus=True,      # Click dropdowns to discover categories
        interact_with_pagination=False, # Don't click "Next" pagination
        output_format="json"
    )
    print()

    # Wait for completion (polls every 15 seconds)
    print("Waiting for discovery to complete (this may take 5-20 minutes)...\n")
    try:
        results = scraper.wait_for_discovery(
            job_id,
            poll_interval=15,
            max_wait_seconds=None  # Wait indefinitely
        )
    except Exception as e:
        print(f"❌ Error: {e}")
        return 1

    # Save results
    output_file = f"products_{job_id}.json"
    with open(output_file, "w") as f:
        json.dump(results, f, indent=2)

    print(f"\n📁 Results saved to: {output_file}")

    # Print summary
    products = results.get("products", [])
    print(f"\n📊 Summary:")
    print(f"   Total products: {len(products)}")

    if products:
        first = products[0]
        print(f"\n📦 First product example:")
        print(f"   Name: {first.get('name')}")
        print(f"   SKU: {first.get('sku')}")
        print(f"   Price: {first.get('price')}")
        print(f"   Category: {first.get('category')}")
        print(f"   Images: {first.get('image_count')}")

    return 0


if __name__ == "__main__":
    try:
        exit(main())
    except KeyboardInterrupt:
        print("\n\n⚠️ Interrupted by user")
        exit(1)
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
