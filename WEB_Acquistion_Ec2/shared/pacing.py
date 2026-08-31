from __future__ import annotations

import asyncio
import random
from typing import Protocol

from pydantic import BaseModel, Field, model_validator


class RequestPacingConfig(BaseModel):
    """Human-like pacing between outbound requests to a target site."""

    delay_min_seconds: float = Field(default=5.0, ge=0)
    delay_max_seconds: float = Field(default=20.0, ge=0)
    # Legacy fixed delay (ms). When > 0, overrides random pacing.
    per_domain_delay_ms: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_delay_bounds(self) -> RequestPacingConfig:
        if self.delay_min_seconds > self.delay_max_seconds:
            raise ValueError(
                f"delay_min_seconds ({self.delay_min_seconds}) must be <= "
                f"delay_max_seconds ({self.delay_max_seconds})"
            )
        return self

    def compute_delay_seconds(self) -> float:
        if self.per_domain_delay_ms > 0:
            return self.per_domain_delay_ms / 1000.0
        if self.delay_max_seconds <= 0:
            return 0.0
        if self.delay_min_seconds == self.delay_max_seconds:
            return self.delay_min_seconds
        return random.uniform(self.delay_min_seconds, self.delay_max_seconds)

    def expected_delay_seconds(self) -> float:
        """Mean delay for duration estimates (fixed or uniform random)."""
        if self.per_domain_delay_ms > 0:
            return self.per_domain_delay_ms / 1000.0
        return (self.delay_min_seconds + self.delay_max_seconds) / 2.0


class _PacingFields(Protocol):
    delay_min_seconds: float
    delay_max_seconds: float
    per_domain_delay_ms: int


def pacing_from_request(request: _PacingFields) -> RequestPacingConfig:
    return RequestPacingConfig(
        delay_min_seconds=request.delay_min_seconds,
        delay_max_seconds=request.delay_max_seconds,
        per_domain_delay_ms=request.per_domain_delay_ms,
    )


async def pace_before_next_request(config: RequestPacingConfig) -> float:
    """Sleep for a human-like interval before the next request. Returns seconds slept."""
    delay = config.compute_delay_seconds()
    if delay > 0:
        await asyncio.sleep(delay)
    return delay
