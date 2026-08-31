import asyncio
import json
import re
from urllib.parse import urljoin, urlparse
from typing import Optional
from datetime import datetime, timezone

from shared.types import CrawlRequest, ExtractedDocument
from shared import logging as slog

logger = slog.get_logger(__name__)


class CrawlFrontier:
    """
    DynamoDB-backed crawl frontier. Manages URL discovery, deduplication, filtering, and resume.
    """

    def __init__(self, job_store):
        """
        Args:
            job_store: JobStore instance for persisting frontier state to DynamoDB
        """
        self._job_store = job_store

    async def initialize(self, job_id: str, request: CrawlRequest) -> list[str]:
        """
        Initialize the frontier with the seed URL.

        Returns:
            Seed URL as a list for immediate processing
        """
        seed_url = request.seed_url
        include_paths = request.include_paths or []
        exclude_paths = request.exclude_paths or []

        await self._job_store.set_frontier(
            job_id,
            {
                "seed_url": seed_url,
                "include_paths": include_paths,
                "exclude_paths": exclude_paths,
                "visited": [],
                "frontier": [seed_url],
                "discovered": 0,
                "max_pages": request.max_pages,
            },
        )

        return [seed_url]

    async def discover_and_enqueue(
        self,
        job_id: str,
        source_url: str,
        doc: ExtractedDocument,
        l1_cache_keys: set[str],
    ) -> int:
        """
        Extract links from a document's HTML, filter by include/exclude, deduplicate,
        and enqueue unvisited URLs.

        Args:
            job_id: Job ID
            source_url: URL the document was fetched from
            doc: ExtractedDocument with HTML content
            l1_cache_keys: Set of valid L1 cache keys for dedup

        Returns:
            Number of newly enqueued URLs
        """
        if not doc.html:
            return 0

        frontier_state = await self._job_store.get_frontier(job_id)
        if not frontier_state:
            logger.warning("frontier_state_missing", job_id=job_id)
            return 0

        visited = set(frontier_state.get("visited", []))
        include_paths = frontier_state.get("include_paths", [])
        exclude_paths = frontier_state.get("exclude_paths", [])
        discovered = frontier_state.get("discovered", 0)
        max_pages = frontier_state.get("max_pages", 100)

        # Extract links
        links = self._extract_links(doc.html, source_url)
        enqueued = 0

        for url in links:
            # Apply filters
            if not self._matches_include_exclude(url, include_paths, exclude_paths):
                continue
            if url in visited:
                continue
            if discovered >= max_pages:
                break

            visited.add(url)
            frontier_state["frontier"].append(url)
            discovered += 1
            enqueued += 1

        frontier_state["discovered"] = discovered
        frontier_state["visited"] = list(visited)
        await self._job_store.set_frontier(job_id, frontier_state)

        return enqueued

    async def pop_next(self, job_id: str) -> Optional[str]:
        """Pop the next URL from the frontier."""
        frontier_state = await self._job_store.get_frontier(job_id)
        if not frontier_state or not frontier_state.get("frontier"):
            return None

        url = frontier_state["frontier"].pop(0)
        await self._job_store.set_frontier(job_id, frontier_state)
        return url

    async def is_complete(self, job_id: str) -> bool:
        """Check if the frontier is empty."""
        frontier_state = await self._job_store.get_frontier(job_id)
        if not frontier_state:
            return True
        return len(frontier_state.get("frontier", [])) == 0

    async def get_stats(self, job_id: str) -> dict:
        """Return frontier statistics."""
        frontier_state = await self._job_store.get_frontier(job_id)
        if not frontier_state:
            return {"discovered": 0, "remaining": 0}
        return {
            "discovered": frontier_state.get("discovered", 0),
            "remaining": len(frontier_state.get("frontier", [])),
            "max_pages": frontier_state.get("max_pages", 100),
        }

    @staticmethod
    def _extract_links(html: str, base_url: str) -> list[str]:
        """Extract absolute URLs from HTML."""
        links = []
        pattern = r'href=(["\'])([^"\']*)\1'
        for match in re.finditer(pattern, html):
            href = match.group(2)
            if href.startswith(("http://", "https://", "/")):
                try:
                    absolute_url = urljoin(base_url, href)
                    # Same-domain only
                    if urlparse(absolute_url).netloc == urlparse(base_url).netloc:
                        links.append(absolute_url)
                except Exception:
                    pass
        return links

    @staticmethod
    def _matches_include_exclude(url: str, include_paths: list[str], exclude_paths: list[str]) -> bool:
        """Check if URL matches include/exclude path rules."""
        parsed = urlparse(url).path

        # If include rules exist, URL must match at least one
        if include_paths:
            if not any(re.match(pattern, parsed) for pattern in include_paths):
                return False

        # URL must not match any exclude rules
        if exclude_paths:
            if any(re.match(pattern, parsed) for pattern in exclude_paths):
                return False

        return True
