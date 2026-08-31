import pytest
from unittest.mock import AsyncMock

from shared.action_runner import execute_sequence
from shared.types import BrowserAction, ActionType


def _actions(n: int) -> list[BrowserAction]:
    return [BrowserAction(type=ActionType.click, selector=f"#b{i}") for i in range(n)]


class FakeClock:
    """Monotonic clock that only advances when sleep() is awaited."""

    def __init__(self):
        self.now = 0.0
        self.sleeps: list[float] = []

    def tick(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def page(monkeypatch):
    # execute_action clicks via _click_visible; stub it out so no real Playwright is needed.
    import shared.action_runner as ar
    monkeypatch.setattr(ar, "_click_visible", AsyncMock(return_value=None))
    return AsyncMock()


@pytest.mark.asyncio
async def test_no_spacing_when_interval_zero(page):
    clock = FakeClock()
    await execute_sequence(page, _actions(3), min_interval_seconds=0.0,
                           sleep=clock.sleep, clock=clock.tick)
    assert clock.sleeps == []


@pytest.mark.asyncio
async def test_first_action_runs_immediately(page):
    clock = FakeClock()
    await execute_sequence(page, _actions(1), min_interval_seconds=5.0,
                           sleep=clock.sleep, clock=clock.tick)
    assert clock.sleeps == []


@pytest.mark.asyncio
async def test_five_second_gap_between_consecutive_actions(page):
    clock = FakeClock()
    # Actions are instantaneous under the fake clock, so each gap needs the full 5s.
    await execute_sequence(page, _actions(3), min_interval_seconds=5.0,
                           sleep=clock.sleep, clock=clock.tick)
    assert clock.sleeps == [5.0, 5.0]


@pytest.mark.asyncio
async def test_only_remaining_interval_is_waited(monkeypatch):
    clock = FakeClock()

    async def _click(*args, **kwargs):
        # Simulate an action that itself takes 2s of wall time.
        clock.now += 2.0

    import shared.action_runner as ar
    monkeypatch.setattr(ar, "_click_visible", _click)
    page = AsyncMock()
    await execute_sequence(page, _actions(2), min_interval_seconds=5.0,
                           sleep=clock.sleep, clock=clock.tick)
    # Second action starts 5s after the first started; the action already consumed 2s.
    assert clock.sleeps == [3.0]


@pytest.mark.asyncio
async def test_gap_is_jittered_between_min_and_max(page):
    clock = FakeClock()
    calls: list[tuple[float, float]] = []

    def rng(lo, hi):
        calls.append((lo, hi))
        return 5.5  # deterministic mid-range value

    await execute_sequence(page, _actions(3), min_interval_seconds=5.0,
                           max_interval_seconds=6.0, sleep=clock.sleep,
                           clock=clock.tick, rng=rng)
    # Each gap is sampled from [5, 6]; here rng returns 5.5 for both gaps.
    assert calls == [(5.0, 6.0), (5.0, 6.0)]
    assert clock.sleeps == [5.5, 5.5]


@pytest.mark.asyncio
async def test_carried_last_start_paces_first_action(page):
    clock = FakeClock()
    clock.now = 1.0
    await execute_sequence(
        page,
        _actions(1),
        min_interval_seconds=5.0,
        last_start=0.0,
        sleep=clock.sleep,
        clock=clock.tick,
    )
    assert clock.sleeps == [4.0]


@pytest.mark.asyncio
async def test_second_sequence_uses_returned_last_start(page):
    clock = FakeClock()
    _, last_start = await execute_sequence(
        page,
        _actions(1),
        min_interval_seconds=5.0,
        sleep=clock.sleep,
        clock=clock.tick,
    )
    await execute_sequence(
        page,
        _actions(1),
        min_interval_seconds=5.0,
        last_start=last_start,
        sleep=clock.sleep,
        clock=clock.tick,
    )
    assert clock.sleeps == [5.0]


@pytest.mark.asyncio
async def test_pace_first_spaces_skip_navigation_scrape_without_last_start(page):
    clock = FakeClock()
    await execute_sequence(
        page,
        _actions(1),
        min_interval_seconds=5.0,
        pace_first=True,
        sleep=clock.sleep,
        clock=clock.tick,
    )
    assert clock.sleeps == [5.0]


@pytest.mark.asyncio
async def test_fixed_interval_when_max_not_greater_than_min(page):
    clock = FakeClock()

    def rng(lo, hi):
        raise AssertionError("rng must not be used when max <= min")

    # max == min → no jitter, exact 5s, rng untouched.
    await execute_sequence(page, _actions(2), min_interval_seconds=5.0,
                           max_interval_seconds=5.0, sleep=clock.sleep,
                           clock=clock.tick, rng=rng)
    assert clock.sleeps == [5.0]