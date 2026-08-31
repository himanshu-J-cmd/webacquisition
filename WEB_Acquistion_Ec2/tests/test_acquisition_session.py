from unittest.mock import AsyncMock, patch

import pytest

from shared.acquisition_session import (
    AcquisitionSessionConfig,
    AcquisitionSessionTracker,
    acquisition_config_from_values,
    enforce_break_if_due,
)
from shared.types import CrawlRequest, ScrapeRequest


def test_acquisition_config_disabled_when_max_zero():
    config = acquisition_config_from_values(0, 300, 900)
    assert not config.enabled


def test_acquisition_pause_within_bounds():
    config = AcquisitionSessionConfig(
        max_seconds=3600,
        pause_min_seconds=300,
        pause_max_seconds=900,
    )
    for _ in range(20):
        pause = config.compute_pause_seconds()
        assert 300 <= pause <= 900


def test_invalid_pause_bounds_rejected():
    with pytest.raises(ValueError):
        AcquisitionSessionConfig(max_seconds=3600, pause_min_seconds=900, pause_max_seconds=300)


def test_crawl_request_validates_acquisition_bounds():
    with pytest.raises(ValueError):
        CrawlRequest(
            seed_url="https://example.com",
            acquisition_pause_min_seconds=900,
            acquisition_pause_max_seconds=300,
        )


def test_scrape_request_validates_acquisition_bounds():
    with pytest.raises(ValueError):
        ScrapeRequest(
            url="https://example.com",
            acquisition_pause_min_seconds=900,
            acquisition_pause_max_seconds=300,
        )


def test_tracker_records_active_and_detects_break():
    tracker = AcquisitionSessionTracker()
    config = AcquisitionSessionConfig(max_seconds=10, pause_min_seconds=1, pause_max_seconds=2)
    tracker.record_active(9.0)
    assert not tracker.is_break_due(config)
    tracker.record_active(1.0)
    assert tracker.is_break_due(config)


@pytest.mark.asyncio
async def test_enforce_break_resets_active_time():
    tracker = AcquisitionSessionTracker()
    tracker.record_active(3600.0)
    config = AcquisitionSessionConfig(max_seconds=3600, pause_min_seconds=0, pause_max_seconds=0)

    with patch("shared.acquisition_session.asyncio.sleep", new_callable=AsyncMock):
        result = await enforce_break_if_due(
            tracker,
            config,
            is_cancelled=AsyncMock(return_value=False),
        )

    assert result.paused is True
    assert tracker.active_seconds == 0.0
    assert tracker.sessions_completed == 1


@pytest.mark.asyncio
async def test_enforce_break_honours_cancel():
    tracker = AcquisitionSessionTracker()
    tracker.record_active(3600.0)
    config = AcquisitionSessionConfig(max_seconds=3600, pause_min_seconds=5, pause_max_seconds=5)

    with patch("shared.acquisition_session.asyncio.sleep", new_callable=AsyncMock):
        result = await enforce_break_if_due(
            tracker,
            config,
            is_cancelled=AsyncMock(return_value=True),
        )

    assert result.paused is True
    assert result.cancelled is True
    assert tracker.sessions_completed == 0
