"""Daily acquisition window: scheduled session purge and off-hours gate."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

WINDOW_CLOSED_KEY = "acq:window:closed"
PURGE_LOCK_PREFIX = "acq:purge:lock:"


@dataclass(frozen=True)
class AcquisitionWindowConfig:
    enabled: bool = True
    timezone: str = "Asia/Kolkata"
    purge_hour: int = 1
    purge_minute: int = 30
    resume_hour: int = 9
    resume_minute: int = 0

    @property
    def purge_time(self) -> time:
        return time(self.purge_hour, self.purge_minute)

    @property
    def resume_time(self) -> time:
        return time(self.resume_hour, self.resume_minute)


def _local_now(config: AcquisitionWindowConfig, now: datetime | None = None) -> datetime:
    instant = now or datetime.now(tz=timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(ZoneInfo(config.timezone))


def is_acquisition_window_closed(
    config: AcquisitionWindowConfig,
    now: datetime | None = None,
) -> bool:
    """True during off-hours (default 01:30–09:00 IST)."""
    if not config.enabled:
        return False
    local = _local_now(config, now)
    current = local.time()
    purge = config.purge_time
    resume = config.resume_time
    if purge < resume:
        return purge <= current < resume
    return current >= purge or current < resume


def next_window_resume_at(
    config: AcquisitionWindowConfig,
    now: datetime | None = None,
) -> datetime:
    """UTC datetime when the acquisition window re-opens."""
    local = _local_now(config, now)
    resume = config.resume_time
    candidate = local.replace(
        hour=resume.hour,
        minute=resume.minute,
        second=0,
        microsecond=0,
    )
    if local.time() >= resume:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)


def is_scheduled_purge_moment(
    config: AcquisitionWindowConfig,
    now: datetime | None = None,
) -> bool:
    """True at the configured daily purge minute (default 01:30 IST)."""
    if not config.enabled:
        return False
    local = _local_now(config, now)
    return local.time().hour == config.purge_hour and local.time().minute == config.purge_minute


def purge_lock_key(config: AcquisitionWindowConfig, now: datetime | None = None) -> str:
    local = _local_now(config, now)
    return f"{PURGE_LOCK_PREFIX}{local.strftime('%Y-%m-%d')}"


async def mark_window_closed(redis_client, resume_at_iso: str, *, ttl_seconds: int) -> None:
    await redis_client.set(WINDOW_CLOSED_KEY, resume_at_iso.encode(), ex=max(ttl_seconds, 60))


async def get_window_closed_resume_at(redis_client) -> str | None:
    raw = await redis_client.get(WINDOW_CLOSED_KEY)
    if not raw:
        return None
    return raw.decode() if isinstance(raw, bytes) else str(raw)
