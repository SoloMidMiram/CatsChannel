"""Offline scheduler behavior with deterministic clocks and synthetic scans."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from cats_channel.discovery.scanner import ScanReport
from cats_channel.discovery.scheduler import OfflineDiscoveryScheduler, ScheduledScanError

START = datetime(2026, 11, 15, tzinfo=UTC)
INTERVAL = timedelta(hours=4)


class Clock:
    now = START

    def __call__(self):
        return self.now


class RecordingScanner:
    def __init__(self):
        self.cycles = []

    async def scan(self, *, cycle):
        self.cycles.append(cycle)
        return ()


async def test_utc_cadence_and_disabled_tick():
    clock = Clock()
    scanner = RecordingScanner()
    scheduler = OfflineDiscoveryScheduler(scanner, clock=clock, first_slot=START)
    for index in range(6):
        slot = START + index * INTERVAL
        clock.now = slot - timedelta(microseconds=1)
        assert await scheduler.run_due(enabled=True) == ()
        clock.now = slot
        assert await scheduler.run_due(enabled=False) == ()
        [run] = await scheduler.run_due(enabled=True)
        assert run.scheduled_at == slot
        assert await scheduler.run_due(enabled=True) == ()
    assert scanner.cycles == [f"scheduled-20261115T{hour:02}Z" for hour in range(0, 24, 4)]
    assert scheduler.next_due == START + timedelta(days=1)


async def test_downtime_catch_up_is_bounded_and_preserves_backlog():
    clock = Clock()
    clock.now = START + 4 * INTERVAL
    scheduler = OfflineDiscoveryScheduler(RecordingScanner(), clock=clock, first_slot=START)
    for indices in (range(2), range(2, 4), range(4, 5)):
        runs = await scheduler.run_due(enabled=True)
        assert [run.scheduled_at for run in runs] == [START + i * INTERVAL for i in indices]
    assert await scheduler.run_due(enabled=True) == ()
    assert scheduler.next_due == START + 5 * INTERVAL


async def test_overlapping_tick_returns_and_cancellation_releases_execution():
    entered = asyncio.Event()
    released = asyncio.Event()

    class BlockingScanner(RecordingScanner):
        async def scan(self, *, cycle):
            await super().scan(cycle=cycle)
            entered.set()
            await released.wait()
            return ()

    scanner = BlockingScanner()
    scheduler = OfflineDiscoveryScheduler(scanner, clock=Clock(), first_slot=START)
    task = asyncio.create_task(scheduler.run_due(enabled=True))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        assert await asyncio.wait_for(scheduler.run_due(enabled=True), timeout=5) == ()
        assert len(scanner.cycles) == 1
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert scheduler.next_due == START
    released.set()
    [run] = await scheduler.run_due(enabled=True)
    assert run.scheduled_at == START
    assert scanner.cycles == ["scheduled-20261115T00Z"] * 2


async def test_second_slot_failure_reports_first_slot_and_retries_only_the_second():
    channels = (ScanReport("fixture-channel", "completed", None, items=10),)

    class FailingScanner(RecordingScanner):
        async def scan(self, *, cycle):
            await super().scan(cycle=cycle)
            if len(self.cycles) == 2:
                raise OSError("fixture storage unavailable")
            return channels

    clock = Clock()
    clock.now = START + INTERVAL
    scanner = FailingScanner()
    scheduler = OfflineDiscoveryScheduler(scanner, clock=clock, first_slot=START)
    with pytest.raises(ScheduledScanError) as failure:
        await scheduler.run_due(enabled=True)
    assert failure.value.failed_at == START + INTERVAL
    assert isinstance(failure.value.__cause__, OSError)
    assert str(failure.value.__cause__) == "fixture storage unavailable"
    [completed] = failure.value.completed
    assert completed.scheduled_at == START
    assert completed.channels == channels
    assert scheduler.next_due == START + INTERVAL
    [run] = await scheduler.run_due(enabled=True)
    assert run.scheduled_at == START + INTERVAL
    assert scanner.cycles == [
        "scheduled-20261115T00Z",
        "scheduled-20261115T04Z",
        "scheduled-20261115T04Z",
    ]


def staggered(scanner, clock):
    from cats_channel.discovery.scheduler import StaggeredDiscoveryScheduler

    return StaggeredDiscoveryScheduler(
        scanner,
        first_slot=START,
        deadline=START + timedelta(days=1),
        clock=clock,
        channel_ids=tuple("UC" + letter * 22 for letter in "abcdefghi"),
    )


async def test_staggered_skip_late_and_busy_without_queueing():
    from unittest.mock import AsyncMock

    clock = Clock()
    scanner = AsyncMock()
    schedule = staggered(scanner, clock)
    assert await schedule.run_due(enabled=False) == ()
    entered = asyncio.Event()
    release = asyncio.Event()

    async def slow(**kwargs):
        entered.set()
        await release.wait()
        return ScanReport("only-first", "completed", None, items=5)

    scanner.scan_one.side_effect = slow
    task = asyncio.create_task(schedule.run_due(enabled=True))
    await entered.wait()
    assert await schedule.run_due(enabled=True) == ()
    clock.now += schedule.spacing
    (busy,) = await schedule.run_due(enabled=True)
    assert busy.outcome == "busy" and busy.slot.index == 1
    release.set()
    (done,) = await task
    assert done.slot.index == 0 and done.outcome == "completed"
    clock.now = START + INTERVAL
    scanner.scan_one.side_effect = None
    scanner.scan_one.return_value = None
    reports = await schedule.run_due(enabled=True)
    assert [r.outcome for r in reports] == ["missed"] * 7 + ["ineligible"]
    assert reports[-1].slot.channel_id == done.slot.channel_id
    assert scanner.scan_one.await_count == 2
    scanner.scan.assert_not_called()
    clock.now = START + timedelta(days=1)
    assert all(r.outcome == "missed" for r in await schedule.run_due(enabled=True))
    assert schedule.next_slot is None and scanner.scan_one.await_count == 2


async def test_staggered_error_does_not_repeat_or_lock_the_worker():
    from unittest.mock import AsyncMock

    clock = Clock()
    scanner = AsyncMock()
    scanner.scan_one.side_effect = [TimeoutError(), ScanReport("second", "completed", None)]
    scheduler = staggered(scanner, clock)
    with pytest.raises(TimeoutError):
        await scheduler.run_due(enabled=True)
    assert await scheduler.run_due(enabled=True) == ()
    clock.now += scheduler.spacing
    (next_run,) = await scheduler.run_due(enabled=True)
    assert next_run.slot.index == 1 and next_run.outcome == "completed"
    assert scanner.scan_one.await_count == 2
