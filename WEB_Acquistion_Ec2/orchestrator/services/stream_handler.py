import json
import asyncio
from typing import AsyncGenerator, Optional
from datetime import datetime
from logging import Logger


class StreamingCrawlResults:
    """Generate crawl results as NDJSON stream (one result per line)."""

    def __init__(self, logger: Logger):
        self.logger = logger

    async def stream_crawl_results(
        self, job_id: str, frontier_iterator: AsyncGenerator
    ) -> AsyncGenerator[str, None]:
        """
        Stream crawl results as pages complete.

        Args:
            job_id: Unique job identifier
            frontier_iterator: Async iterator yielding page results

        Yields:
            NDJSON lines (one per page, plus final summary)
        """
        page_count = 0
        pages_failed = 0
        start_time = datetime.utcnow()

        try:
            async for page_result in frontier_iterator:
                page_count += 1

                # Extract metadata
                status = page_result.get("status", "ok")
                if status != "ok":
                    pages_failed += 1

                # Build page payload
                payload = {
                    "page": page_count,
                    "url": page_result.get("url"),
                    "status": status,
                    "formats": page_result.get("formats", {}),
                }

                if status != "ok":
                    payload["error"] = page_result.get("error")

                # Yield as NDJSON
                yield json.dumps(payload) + "\n"

        finally:
            # Send final summary
            duration = (datetime.utcnow() - start_time).total_seconds()
            summary = {
                "completed": True,
                "job_id": job_id,
                "pages_fetched": page_count - pages_failed,
                "pages_failed": pages_failed,
                "duration_seconds": int(duration),
                "timestamp": datetime.utcnow().isoformat() + "Z",
            }
            yield json.dumps(summary) + "\n"

            self.logger.info(
                f"Streaming completed for {job_id}: {page_count} pages in {duration:.1f}s"
            )

    def verify_ndjson_format(self, line: str) -> bool:
        """Verify line is valid JSON (NDJSON format)."""
        try:
            json.loads(line)
            return True
        except (json.JSONDecodeError, ValueError):
            return False
