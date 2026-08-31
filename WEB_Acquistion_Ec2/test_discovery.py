"""
Test the /api/discover endpoint — works for any e-commerce/catalog site

Usage:
    python test_discovery.py [SITE_URL]

Examples:
    python test_discovery.py https://www.partshotlines.com
    python test_discovery.py https://www.electronics-retailer.com
    python test_discovery.py https://www.machinery-catalog.com

This script:
1. Starts a discovery job for the given website
2. Polls for completion
3. Retrieves and displays the results
4. Saves full results to a JSON file
"""

import asyncio
import httpx
import time
import json

ORCHESTRATOR_URL = "http://localhost:8001"


async def test_discovery(site_url: str = "https://www.partshotlines.com"):
    """Test the discovery endpoint for any website."""

    async with httpx.AsyncClient(timeout=30) as client:
        # Step 1: Start discovery job
        print("=" * 70)
        print(f"  Starting discovery job for {site_url}")
        print("=" * 70)

        request_payload = {
            "seed_url": site_url,
            "output_format": "json",
            "max_products": 500,
            "max_concurrency": 5,
            "interact_with_menus": True,
            "interact_with_pagination": False,
            "page_timeout_ms": 60000,
            "per_page_delay_ms": 200,
        }

        response = await client.post(
            f"{ORCHESTRATOR_URL}/api/discover",
            json=request_payload,
        )
        response.raise_for_status()
        result = response.json()
        job_id = result["job_id"]

        print(f"\n✓ Discovery job started")
        print(f"  Job ID: {job_id}")
        print(f"  Status: {result['status']}")
        print(f"  Message: {result['message']}")

        # Step 2: Poll for completion
        print(f"\n{'='*70}")
        print(f"  Polling for completion...")
        print(f"{'='*70}\n")

        max_polls = 300  # 30 minutes with 6-second intervals
        poll_interval = 6

        for i in range(max_polls):
            await asyncio.sleep(poll_interval)

            response = await client.get(f"{ORCHESTRATOR_URL}/api/discover/{job_id}")
            response.raise_for_status()
            status = response.json()

            products_found = status.get("products_found", 0)
            pages_crawled = status.get("pages_crawled", 0)
            job_status = status.get("status", "unknown")

            elapsed = (i + 1) * poll_interval
            print(f"[{elapsed:4d}s] Status: {job_status:10s} | Products: {products_found:3d} | Pages: {pages_crawled:3d}")

            if job_status == "completed":
                print(f"\n✓ Discovery completed!")
                print(f"  Products found: {products_found}")
                print(f"  Pages crawled: {pages_crawled}")
                print(f"  Total images: {status.get('total_images', 0)}")
                break

            if job_status == "failed":
                print(f"\n✗ Discovery failed: {status.get('error')}")
                return

        else:
            print(f"\n✗ Discovery timed out after {max_polls * poll_interval} seconds")
            return

        # Step 3: Get results
        print(f"\n{'='*70}")
        print(f"  Retrieving results...")
        print(f"{'='*70}\n")

        response = await client.get(f"{ORCHESTRATOR_URL}/api/discover/{job_id}/results")
        response.raise_for_status()
        results = response.json()

        if results.get("format") == "json":
            products = results.get("products", [])
            count = results.get("count", 0)

            print(f"Found {count} products\n")

            if products:
                print("Sample products (first 5):")
                for i, product in enumerate(products[:5], 1):
                    print(f"\n{i}. {product.get('name', 'N/A')}")
                    print(f"   URL: {product.get('url', 'N/A')[:80]}")
                    if product.get("part_number"):
                        print(f"   Part#: {product['part_number']}")
                    if product.get("price"):
                        print(f"   Price: {product['price']}")
                    if product.get("image_count"):
                        print(f"   Images: {product['image_count']}")

                # Save full results to file
                output_file = "partshotlines_discovery_results.json"
                with open(output_file, "w") as f:
                    json.dump(products, f, indent=2)
                print(f"\n✓ Full results saved to {output_file}")


if __name__ == "__main__":
    import sys

    # Get site URL from command line or use default
    site_url = sys.argv[1] if len(sys.argv) > 1 else "https://www.partshotlines.com"

    try:
        asyncio.run(test_discovery(site_url))
    except Exception as e:
        print(f"\n✗ Error: {e}")
        import traceback
        traceback.print_exc()
