from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from shared.acquisition_window import (
    AcquisitionWindowConfig,
    get_window_closed_resume_at,
    is_acquisition_window_closed,
    is_scheduled_purge_moment,
    mark_window_closed,
    next_window_resume_at,
    purge_lock_key,
)


def _ist(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=ZoneInfo("Asia/Kolkata"))


CONFIG = AcquisitionWindowConfig()


def test_window_closed_during_off_hours():
    # 02:00 IST on Aug 12
    now = _ist(2026, 8, 12, 2, 0).astimezone(timezone.utc)
    assert is_acquisition_window_closed(CONFIG, now) is True


def test_window_open_during_business_hours():
    # 10:00 IST
    now = _ist(2026, 8, 12, 10, 0).astimezone(timezone.utc)
    assert is_acquisition_window_closed(CONFIG, now) is False


def test_window_open_before_purge():
    # 01:00 IST (before 01:30 purge)
    now = _ist(2026, 8, 12, 1, 0).astimezone(timezone.utc)
    assert is_acquisition_window_closed(CONFIG, now) is False


def test_window_open_at_resume_boundary():
    # 09:00 IST exactly — window re-opens
    now = _ist(2026, 8, 12, 9, 0).astimezone(timezone.utc)
    assert is_acquisition_window_closed(CONFIG, now) is False


def test_next_resume_same_day_when_closed():
    now = _ist(2026, 8, 12, 3, 0).astimezone(timezone.utc)
    resume = next_window_resume_at(CONFIG, now)
    assert resume.astimezone(ZoneInfo("Asia/Kolkata")).hour == 9
    assert resume.astimezone(ZoneInfo("Asia/Kolkata")).day == 12


def test_scheduled_purge_moment():
    now = _ist(2026, 8, 12, 1, 30).astimezone(timezone.utc)
    assert is_scheduled_purge_moment(CONFIG, now) is True


def test_scheduled_purge_not_on_other_minutes():
    now = _ist(2026, 8, 12, 1, 29).astimezone(timezone.utc)
    assert is_scheduled_purge_moment(CONFIG, now) is False


def test_purge_lock_key_is_daily():
    now = _ist(2026, 8, 12, 1, 30).astimezone(timezone.utc)
    assert purge_lock_key(CONFIG, now) == "acq:purge:lock:2026-08-12"


def test_window_disabled():
    config = AcquisitionWindowConfig(enabled=False)
    now = _ist(2026, 8, 12, 2, 0).astimezone(timezone.utc)
    assert is_acquisition_window_closed(config, now) is False
    assert is_scheduled_purge_moment(config, now) is False


def test_overnight_window_and_naive_now():
    config = AcquisitionWindowConfig(purge_hour=22, purge_minute=0, resume_hour=6, resume_minute=0)
    late = _ist(2026, 8, 12, 23, 0).astimezone(timezone.utc)
    assert is_acquisition_window_closed(config, late) is True
    early = _ist(2026, 8, 13, 5, 0).astimezone(timezone.utc)
    assert is_acquisition_window_closed(config, early) is True
    naive = datetime(2026, 8, 12, 10, 0)
    assert is_acquisition_window_closed(CONFIG, naive) is False


class _FakeRedis:
    def __init__(self):
        self.store = {}

    async def set(self, key, value, ex=None):
        self.store[key] = value

    async def get(self, key):
        return self.store.get(key)


@pytest.mark.asyncio
async def test_window_closed_redis_helpers():
    store = _FakeRedis()
    await mark_window_closed(store, "resume-iso", ttl_seconds=10)
    assert await get_window_closed_resume_at(store) == "resume-iso"
    assert await get_window_closed_resume_at(_FakeRedis()) is None
    store.store["acq:window:closed"] = b"bytes-resume"
    assert await get_window_closed_resume_at(store) == "bytes-resume"
