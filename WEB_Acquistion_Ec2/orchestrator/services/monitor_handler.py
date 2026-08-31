import json
import asyncio
from collections import deque
from datetime import datetime, timedelta
from typing import Optional, Dict, List
from logging import Logger


class MonitoringHandler:
    """Track and expose real-time monitoring metrics."""

    def __init__(self, logger: Logger, history_window_minutes: int = 5):
        self.logger = logger
        self.history_window = timedelta(minutes=history_window_minutes)

        # Current metrics
        self.pages_fetched = 0
        self.pages_failed = 0
        self.cache_hits = 0
        self.current_cpu_percent = 0.0
        self.current_memory_percent = 0.0

        # Browser pool metrics (proxied from Crawl4AI)
        self.browser_pool_available = 0
        self.browser_pool_in_use = 0
        self.browser_pool_capacity = 25

        # Recent errors (last N)
        self.recent_errors: deque = deque(maxlen=20)

        # History (for graphs)
        self.history: deque = deque(maxlen=120)  # 5 min at 2.5s intervals

    def record_page_fetch(self, url: str, success: bool, cache_hit: bool = False):
        """Record a page fetch attempt."""
        if success:
            self.pages_fetched += 1
            if cache_hit:
                self.cache_hits += 1
        else:
            self.pages_failed += 1

    def record_error(self, url: str, error: str, error_type: str = "extraction"):
        """Record an error for display in dashboard."""
        self.recent_errors.append({
            "timestamp": datetime.utcnow().isoformat(),
            "url": url,
            "error": error,
            "type": error_type,
        })

    def update_crawl4ai_metrics(self, crawl4ai_metrics: dict):
        """Update metrics proxied from Crawl4AI /monitor/health endpoint."""
        self.current_cpu_percent = crawl4ai_metrics.get("cpu", 0.0)
        self.current_memory_percent = crawl4ai_metrics.get("memory", 0.0)

        browsers = crawl4ai_metrics.get("browsers", {})
        self.browser_pool_available = browsers.get("available", 0)
        self.browser_pool_in_use = browsers.get("in_use", 0)

    def get_current_metrics(self) -> dict:
        """Get current snapshot of all metrics."""
        total_pages = self.pages_fetched + self.pages_failed
        throughput = total_pages / 60 if total_pages > 0 else 0.0  # pages/min

        return {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "pages_fetched": self.pages_fetched,
            "pages_failed": self.pages_failed,
            "cache_hits": self.cache_hits,
            "cache_hit_rate": (
                self.cache_hits / self.pages_fetched
                if self.pages_fetched > 0
                else 0.0
            ),
            "throughput_pages_per_min": throughput,
            "cpu_percent": self.current_cpu_percent,
            "memory_percent": self.current_memory_percent,
            "browser_pool": {
                "available": self.browser_pool_available,
                "in_use": self.browser_pool_in_use,
                "capacity": self.browser_pool_capacity,
                "utilization_percent": (
                    (self.browser_pool_in_use / self.browser_pool_capacity * 100)
                    if self.browser_pool_capacity > 0
                    else 0
                ),
            },
            "recent_errors": list(self.recent_errors),
        }

    def record_snapshot(self):
        """Record current metrics to history (for 5-min graphs)."""
        snapshot = self.get_current_metrics()
        self.history.append(snapshot)

    def get_history(self) -> List[dict]:
        """Get metric history for graphing."""
        return list(self.history)

    def reset_counters(self):
        """Reset session counters (e.g., at start of new crawl)."""
        self.pages_fetched = 0
        self.pages_failed = 0
        self.cache_hits = 0
        self.recent_errors.clear()

    def get_error_summary(self) -> Dict[str, int]:
        """Get error counts by type."""
        summary = {}
        for error in self.recent_errors:
            error_type = error.get("type", "unknown")
            summary[error_type] = summary.get(error_type, 0) + 1
        return summary
