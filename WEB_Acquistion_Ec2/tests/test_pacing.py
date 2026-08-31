from unittest.mock import AsyncMock, patch

import pytest

from shared.pacing import RequestPacingConfig, pace_before_next_request
from shared.types import CrawlRequest


def test_random_delay_within_bounds():
    config = RequestPacingConfig(delay_min_seconds=5.0, delay_max_seconds=20.0)
    for _ in range(50):
        delay = config.compute_delay_seconds()
        assert 5.0 <= delay <= 20.0


def test_fixed_delay_when_legacy_ms_set():
    config = RequestPacingConfig(
        delay_min_seconds=5.0,
        delay_max_seconds=20.0,
        per_domain_delay_ms=1500,
    )
    assert config.compute_delay_seconds() == 1.5


def test_invalid_bounds_rejected():
    with pytest.raises(ValueError):
        RequestPacingConfig(delay_min_seconds=30.0, delay_max_seconds=5.0)


def test_crawl_request_validates_bounds():
    with pytest.raises(ValueError):
        CrawlRequest(
            seed_url="https://example.com",
            delay_min_seconds=25.0,
            delay_max_seconds=5.0,
        )


@pytest.mark.asyncio
async def test_pace_before_next_request_sleeps():
    config = RequestPacingConfig(
        delay_min_seconds=2.0,
        delay_max_seconds=2.0,
    )
    with patch("shared.pacing.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        slept = await pace_before_next_request(config)
        assert slept == 2.0
        mock_sleep.assert_awaited_once_with(2.0)
