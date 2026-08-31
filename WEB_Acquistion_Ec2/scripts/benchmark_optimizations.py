"""
Performance Benchmarking Script — Measure optimization impact.

Runs performance tests against batch, schema, and content filtering features.
"""

import asyncio
import time
from typing import list
import json

from orchestrator.crawl4ai_client import Crawl4AIClient
from orchestrator.schema_generator import SchemaGenerator
from orchestrator.content_filter import create_bm25_filter, get_filter_preset
from orchestrator.browser_config import BrowserConfigBuilder
from shared.types import ScrapeRequest, ExtractedDocument


class BenchmarkRunner:
    """Run performance benchmarks for optimizations."""

    def __init__(self):
        self.client = Crawl4AIClient()
        self.results = []

    async def benchmark_single_vs_batch(
        self,
        urls: list[str],
        concurrency_levels: list[int] = [1, 3, 5, 10],
    ):
        """Benchmark single crawl vs. batch crawling.

        Args:
            urls: List of URLs to crawl
            concurrency_levels: Concurrency levels to test
        """
        print("=" * 60)
        print("BENCHMARK: Single vs. Batch Crawling")
        print("=" * 60)

        requests = [
            ScrapeRequest(url=url, formats=["markdown"]) for url in urls
        ]

        # Baseline: Sequential crawling (max_concurrent=1)
        print(f"\nSequential crawl ({len(urls)} URLs)...")
        start = time.time()
        sequential_docs = await self.client.scrape_many(
            requests, max_concurrent=1
        )
        sequential_time = time.time() - start

        print(
            f"  Time: {sequential_time:.2f}s"
            f" | Rate: {len(requests)/sequential_time:.2f} pages/sec"
        )

        # Batch with various concurrency levels
        for conc_level in concurrency_levels:
            if conc_level == 1:
                continue  # Already tested

            print(f"\nBatch crawl (max_concurrent={conc_level})...")
            start = time.time()
            batch_docs = await self.client.scrape_many(
                requests, max_concurrent=conc_level
            )
            batch_time = time.time() - start

            speedup = sequential_time / batch_time
            print(
                f"  Time: {batch_time:.2f}s"
                f" | Rate: {len(requests)/batch_time:.2f} pages/sec"
                f" | Speedup: {speedup:.1f}x"
            )

            self.results.append({
                "benchmark": "batch_crawling",
                "concurrency": conc_level,
                "urls": len(urls),
                "time_seconds": batch_time,
                "pages_per_sec": len(requests) / batch_time,
                "speedup_vs_sequential": speedup,
            })

    async def benchmark_extraction_methods(
        self,
        sample_url: str = "https://example.com/products",
    ):
        """Benchmark extraction methods: Markdown vs. Schema vs. LLM.

        Args:
            sample_url: URL to use for testing
        """
        print("\n" + "=" * 60)
        print("BENCHMARK: Extraction Methods")
        print("=" * 60)

        # Markdown extraction (baseline)
        print("\nMarkdown extraction...")
        start = time.time()
        markdown_req = ScrapeRequest(url=sample_url, formats=["markdown"])
        markdown_doc = await self.client.scrape(markdown_req)
        markdown_time = time.time() - start

        print(
            f"  Time: {markdown_time*1000:.0f}ms"
            f" | Size: {len(markdown_doc.markdown or '')} chars"
        )

        # Schema-based extraction (fast)
        print("\nSchema-based extraction...")
        schema = SchemaGenerator.product_listing_schema()
        start = time.time()
        schema_req = ScrapeRequest(
            url=sample_url,
            formats=["json"],
            schema_=schema.to_crawl4ai_schema(),
        )
        schema_doc = await self.client.scrape(schema_req)
        schema_time = time.time() - start

        speedup = markdown_time / schema_time
        print(
            f"  Time: {schema_time*1000:.0f}ms"
            f" | Records: {len(schema_doc.json_data or [])}"
            f" | Speedup: {speedup:.1f}x"
        )

        self.results.append({
            "benchmark": "extraction_methods",
            "method": "schema",
            "time_ms": schema_time * 1000,
            "speedup_vs_markdown": speedup,
        })

    async def benchmark_content_filtering(
        self,
        sample_url: str = "https://example.com/article",
    ):
        """Benchmark content filtering impact.

        Args:
            sample_url: Article URL for testing
        """
        print("\n" + "=" * 60)
        print("BENCHMARK: Content Filtering")
        print("=" * 60)

        # Unfiltered
        print("\nUnfiltered markdown...")
        start = time.time()
        unfiltered_req = ScrapeRequest(url=sample_url, formats=["markdown"])
        unfiltered = await self.client.scrape(unfiltered_req)
        unfiltered_time = time.time() - start
        unfiltered_size = len(unfiltered.markdown or "")

        print(
            f"  Time: {unfiltered_time*1000:.0f}ms"
            f" | Size: {unfiltered_size} chars"
        )

        # BM25 filtered
        print("\nBM25 filtered (relevance-based)...")
        filter_config = create_bm25_filter(
            user_query="article content",
            bm25_threshold=1.0,
        )
        start = time.time()
        filtered_req = ScrapeRequest(
            url=sample_url,
            formats=["markdown"],
        )
        # Note: In real implementation, pass filter_config to crawl
        filtered = await self.client.scrape(filtered_req)
        filtered_time = time.time() - start
        filtered_size = len(filtered.markdown or "")

        reduction = (1 - filtered_size / unfiltered_size) * 100
        print(
            f"  Time: {filtered_time*1000:.0f}ms"
            f" | Size: {filtered_size} chars"
            f" | Reduction: {reduction:.1f}%"
        )

        self.results.append({
            "benchmark": "content_filtering",
            "unfiltered_size": unfiltered_size,
            "filtered_size": filtered_size,
            "size_reduction_percent": reduction,
        })

    async def benchmark_browser_configs(
        self,
        sample_url: str = "https://example.com",
    ):
        """Benchmark different browser configurations.

        Args:
            sample_url: URL to test
        """
        print("\n" + "=" * 60)
        print("BENCHMARK: Browser Configurations")
        print("=" * 60)

        configs = {
            "default": BrowserConfigBuilder.default(),
            "mobile": BrowserConfigBuilder.mobile(),
            "bot_evasion": BrowserConfigBuilder.bot_detection_evasion(),
        }

        for name, config in configs.items():
            print(f"\n{name.upper()} config...")
            start = time.time()
            req = ScrapeRequest(url=sample_url, formats=["markdown"])
            # Note: In real implementation, pass config to scrape
            doc = await self.client.scrape(req)
            elapsed = time.time() - start

            print(
                f"  Time: {elapsed*1000:.0f}ms"
                f" | Viewport: {config.viewport_width}x{config.viewport_height}"
            )

            self.results.append({
                "benchmark": "browser_config",
                "config": name,
                "time_ms": elapsed * 1000,
                "viewport": f"{config.viewport_width}x{config.viewport_height}",
            })

    def print_summary(self):
        """Print benchmark summary."""
        print("\n" + "=" * 60)
        print("BENCHMARK SUMMARY")
        print("=" * 60)

        for result in self.results:
            print(f"\n{result.get('benchmark', 'unknown')}:")
            for key, value in result.items():
                if key == "benchmark":
                    continue
                if isinstance(value, float):
                    print(f"  {key}: {value:.2f}")
                else:
                    print(f"  {key}: {value}")

    def export_results(self, filename: str = "benchmark_results.json"):
        """Export results to JSON."""
        with open(filename, "w") as f:
            json.dump(self.results, f, indent=2)
        print(f"\nResults exported to {filename}")


async def main():
    """Run all benchmarks."""
    runner = BenchmarkRunner()

    # Test URLs (in real scenario, use actual URLs)
    test_urls = [
        f"https://example.com/product/{i}" for i in range(1, 11)
    ]

    try:
        # Run benchmarks
        await runner.benchmark_single_vs_batch(
            test_urls, concurrency_levels=[1, 3, 5, 10]
        )

        # Note: These require actual URL
        # await runner.benchmark_extraction_methods()
        # await runner.benchmark_content_filtering()
        # await runner.benchmark_browser_configs()

        runner.print_summary()
        runner.export_results()

    finally:
        await runner.client.close()


if __name__ == "__main__":
    asyncio.run(main())
