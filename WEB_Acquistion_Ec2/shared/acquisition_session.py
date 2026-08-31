from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import BaseModel, Field, model_validator

_CANCEL_POLL_CHUNK_SECONDS = 5.0


class AcquisitionSessionConfig(BaseModel):
    """Mandatory rest after cumulative active acquisition time."""

    max_seconds: int = Field(default=3600, ge=0)
    pause_min_seconds: int = Field(default=300, ge=0)
    pause_max_seconds: int = Field(default=900, ge=0)

    @model_validator(mode="after")
    def validate_pause_bounds(self) -> AcquisitionSessionConfig:
        if self.max_seconds == 0:
            return self
        if self.pause_min_seconds > self.pause_max_seconds:
            raise ValueError(
                f"acquisition_pause_min_seconds ({self.pause_min_seconds}) must be <= "
                f"acquisition_pause_max_seconds ({self.pause_max_seconds})"
            )
        return self

    @property
    def enabled(self) -> bool:
        return self.max_seconds > 0

    def compute_pause_seconds(self) -> float:
        if self.pause_max_seconds <= 0:
            return 0.0
        if self.pause_min_seconds == self.pause_max_seconds:
            return float(self.pause_min_seconds)
        return random.uniform(self.pause_min_seconds, self.pause_max_seconds)


@dataclass
class BreakResult:
    paused: bool = False
    pause_seconds: float = 0.0
    cancelled: bool = False


class AcquisitionSessionTracker:
    """In-process cumulative active time for a single crawl task."""

    def __init__(self) -> None:
        self.active_seconds: float = 0.0
        self.sessions_completed: int = 0

    def record_active(self, elapsed: float) -> None:
        if elapsed > 0:
            self.active_seconds += elapsed

    def is_break_due(self, config: AcquisitionSessionConfig) -> bool:
        return config.enabled and self.active_seconds >= config.max_seconds

    def complete_break(self) -> None:
        self.sessions_completed += 1
        self.active_seconds = 0.0


def acquisition_config_from_values(
    max_seconds: int,
    pause_min_seconds: int,
    pause_max_seconds: int,
    *,
    default_max_seconds: int = 3600,
    default_pause_min_seconds: int = 300,
    default_pause_max_seconds: int = 900,
) -> AcquisitionSessionConfig:
    resolved_max = default_max_seconds if max_seconds is None else max_seconds
    if resolved_max == 0:
        return AcquisitionSessionConfig(
            max_seconds=0,
            pause_min_seconds=0,
            pause_max_seconds=0,
        )
    return AcquisitionSessionConfig(
        max_seconds=resolved_max,
        pause_min_seconds=(
            default_pause_min_seconds if pause_min_seconds is None else pause_min_seconds
        ),
        pause_max_seconds=(
            default_pause_max_seconds if pause_max_seconds is None else pause_max_seconds
        ),
    )


async def cancel_aware_sleep(
    total_seconds: float,
    is_cancelled: Callable[[], Awaitable[bool]],
    *,
    on_chunk: Callable[[], Awaitable[None]] | None = None,
) -> bool:
    """Sleep up to total_seconds; return True if cancelled."""
    remaining = total_seconds
    while remaining > 0:
        if await is_cancelled():
            return True
        step = min(_CANCEL_POLL_CHUNK_SECONDS, remaining)
        await asyncio.sleep(step)
        remaining -= step
        if on_chunk is not None:
            await on_chunk()
    return await is_cancelled()


async def enforce_break_if_due(
    tracker: AcquisitionSessionTracker,
    config: AcquisitionSessionConfig,
    *,
    is_cancelled: Callable[[], Awaitable[bool]],
    on_chunk: Callable[[], Awaitable[None]] | None = None,
) -> BreakResult:
    if not tracker.is_break_due(config):
        return BreakResult()

    pause_seconds = config.compute_pause_seconds()
    cancelled = await cancel_aware_sleep(
        pause_seconds,
        is_cancelled,
        on_chunk=on_chunk,
    )
    if not cancelled:
        tracker.complete_break()
    return BreakResult(paused=True, pause_seconds=pause_seconds, cancelled=cancelled)
