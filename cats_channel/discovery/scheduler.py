"""Explicit, offline scheduling of the existing one-shot discovery scanner."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .domain import normalize
from .scanner import OneShotScanner, ScanReport

_INTERVAL = timedelta(hours=4)


@dataclass(frozen=True)
class ScheduledScan:
    scheduled_at: datetime
    channels: tuple[ScanReport, ...]


class ScheduledScanError(RuntimeError):
    """A slot failed after earlier slots in the same tick returned reports."""

    def __init__(self, failed_at: datetime, completed: tuple[ScheduledScan, ...]):
        super().__init__(f"Scheduled scan failed for {failed_at.isoformat()}")
        self.failed_at = failed_at
        self.completed = completed


def _utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("scheduler_requires_aware_datetime")
    return value.astimezone(UTC)


class OfflineDiscoveryScheduler:
    """Run due slots under one scheduler instance on one event loop.

    The caller supplies the first UTC slot, or the last saved next_due when
    reconstructing the scheduler. The scanner owns durable channel progress.
    """

    def __init__(
        self,
        scanner: OneShotScanner,
        *,
        clock: Callable[[], datetime],
        first_slot: datetime,
        max_runs_per_tick: int = 2,
    ):
        first_slot = _utc(first_slot)
        if first_slot.hour % 4 or first_slot.minute or first_slot.second or first_slot.microsecond:
            raise ValueError("scheduler_requires_four_hour_boundary")
        if type(max_runs_per_tick) is not int or max_runs_per_tick < 1:
            raise ValueError("invalid_scheduler_run_limit")
        self._scanner = scanner
        self._clock = clock
        self._next_due = first_slot
        self._max_runs_per_tick = max_runs_per_tick
        self._running = False

    @property
    def next_due(self) -> datetime:
        """Oldest pending UTC slot, including any interrupted slot."""
        return self._next_due

    async def run_due(self, *, enabled: bool) -> tuple[ScheduledScan, ...]:
        """Attempt due slots in order. Leave excess backlog for a later call.

        Concurrent calls return immediately. Partial channel reports consume a
        scheduled attempt. An exception or cancellation leaves that slot due,
        so a retry uses the same cycle and can resume durable scanner progress.
        If a scan fails after earlier slots returned reports, ScheduledScanError
        carries those reports and chains the original exception. Cancellation
        propagates directly.
        """
        if not enabled or self._running:
            return ()
        self._running = True
        try:
            now = _utc(self._clock())
            reports = []
            for _ in range(self._max_runs_per_tick):
                slot = self._next_due
                if slot > now:
                    break
                try:
                    channels = await self._scanner.scan(cycle=slot.strftime("scheduled-%Y%m%dT%HZ"))
                except Exception as error:
                    if not reports:
                        raise
                    raise ScheduledScanError(slot, tuple(reports)) from error
                self._next_due = slot + _INTERVAL
                reports.append(ScheduledScan(slot, channels))
            return tuple(reports)
        finally:
            self._running = False


@dataclass(frozen=True)
class CreatorSlot:
    index: int
    scheduled_at: datetime
    channel_id: str


@dataclass(frozen=True)
class CreatorAttempt:
    slot: CreatorSlot
    outcome: str
    report: ScanReport | None = None


class StaggeredDiscoveryScheduler:
    """One bounded UTC window. The caller drives ticks; there is no internal loop."""

    def __init__(
        self,
        scanner: OneShotScanner,
        *,
        clock: Callable[[], datetime],
        first_slot: datetime,
        channel_ids: tuple[str, ...],
        deadline: datetime,
    ):
        start = _utc(first_slot)
        end = _utc(deadline)
        ids = tuple(channel_ids)
        if (
            not 1 <= len(ids) <= 9
            or len(ids) != len(set(ids))
            or any(not key.startswith("UC") or normalize(key) != key for key in ids)
        ):
            raise ValueError("invalid_creator_rotation")
        if start >= end or end - start > timedelta(days=1) or start.microsecond:
            raise ValueError("invalid_staggered_window")
        seconds, remainder = divmod(int(_INTERVAL.total_seconds()), len(ids))
        if remainder:
            raise ValueError("non_integral_slot_spacing")
        self.spacing = timedelta(seconds=seconds)
        self.slots = tuple(
            CreatorSlot(index, start + self.spacing * index, ids[index % len(ids)])
            for index in range(timedelta(days=1) // self.spacing)
            if start + self.spacing * index < end
        )
        self._end = end
        self._clock = clock
        self._scanner = scanner
        self._running = False
        self._index = 0

    @property
    def next_slot(self) -> CreatorSlot | None:
        return self.slots[self._index] if self._index < len(self.slots) else None

    async def run_due(self, *, enabled: bool) -> tuple[CreatorAttempt, ...]:
        """Consume missed/busy slots, dispatch at most one scan, never advance after expiry."""
        if not enabled:
            return ()
        now = _utc(self._clock())
        receipts = []
        while (slot := self.next_slot) and slot.scheduled_at <= now:
            self._index += 1
            if now >= self._end or now >= slot.scheduled_at + self.spacing:
                receipts.append(CreatorAttempt(slot, "missed"))
                continue
            if self._running:
                receipts.append(CreatorAttempt(slot, "busy"))
                break
            self._running = True
            try:
                cycle = slot.scheduled_at.strftime("stagger-%Y%m%dT%H%M%SZ")
                report = await self._scanner.scan_one(channel_id=slot.channel_id, cycle=cycle)
                receipts.append(
                    CreatorAttempt(slot, report.state if report else "ineligible", report)
                )
            finally:
                self._running = False
            break
        return tuple(receipts)
