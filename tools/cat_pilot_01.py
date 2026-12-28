"""CAT-PILOT-01 offline rehearsal. No live provider, Telegram client or background loop."""

import argparse
import asyncio
import fcntl
import json
import os
import resource
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import URL

from cats_channel.discovery.cli import _CHANNELS, _OPERATOR, FixtureSource
from cats_channel.discovery.domain import ProviderConfiguration
from cats_channel.discovery.scanner import OneShotScanner
from cats_channel.discovery.scheduler import OfflineDiscoveryScheduler, StaggeredDiscoveryScheduler
from cats_channel.discovery.service import WatchlistService
from cats_channel.persistence import Database
from cats_channel.pilot.metrics import summarize  # noqa: F401 - compatibility export for the two-creator rehearsal

# A fixed synthetic UTC epoch makes a later invocation unable to renew the window.
START = datetime(2026, 1, 1, tzinfo=UTC)
STEP = timedelta(hours=4)
END = START + timedelta(hours=24)
SLOTS = 6
PLAN = {
    "pilot": "CAT-PILOT-01",
    "mode": "fixture_only",
    "start_virtual": START.isoformat(),
    "deadline_virtual": END.isoformat(),
    "interval_hours": 4,
    "creator_limit": 2,
    "rows_per_creator": 30,
    "acquisition_limit": 0,
    "publication_limit": 0,
    "network": "no external adapters",
}


def _rotation():
    manifest = Path(__file__).resolve().parents[1] / "docs/discovery/cat-pilot-01/plan.json"
    plan = json.loads(manifest.read_text())["nine_creator_discovery"]
    creators = plan["creators_in_slot_order"]
    if (
        len({c["channel_id"] for c in creators}) != plan["creator_count"]
        or len({c["handle"].casefold() for c in creators}) != 9
        or len(creators) != 9
        or plan["interval_hours"] * 3600 != STEP.total_seconds()
        or plan["enabled"] is not False
        or plan["max_concurrent_scans"] != 1
        or plan["missed_slots"] != "skip"
        or plan["publication_limit"] != 0
        or plan["acquisition_limit"] != 0
    ):
        raise ValueError("invalid disabled discovery schedule")
    return {c["channel_id"]: c["handle"] for c in creators}


def _slot_row(slot, rotation):
    return {
        "creator": rotation[slot.channel_id],
        "channel_id": slot.channel_id,
        "cycle": slot.index // len(rotation),
        "offset_seconds": int((slot.scheduled_at - START).total_seconds()),
    }


def _scheduler(scanner, clock, rotation):
    return StaggeredDiscoveryScheduler(
        scanner, first_slot=START, deadline=END, clock=clock, channel_ids=tuple(rotation)
    )


def staggered_preview():
    rotation = _rotation()
    scheduler = _scheduler(None, lambda: START, rotation)
    return [_slot_row(slot, rotation) for slot in scheduler.slots]


async def dry_run_nine():
    """Execute the actual targeted scanner with synthetic rows in a disposable SQLite DB."""
    rotation = _rotation()
    db = Database("sqlite+aiosqlite:///:memory:")
    try:
        await db.create_schema_for_tests()
        provider = FixtureSource(channels=tuple(rotation))
        watchlist = WatchlistService(db.unit_of_work, authorization=provider, resolver=provider)
        for channel_id in rotation:
            await watchlist.register(channel_id, operator=_OPERATOR)
        scanner = OneShotScanner(
            db.unit_of_work, provider, configuration=ProviderConfiguration("synthetic")
        )
        now = START
        scheduler = _scheduler(scanner, lambda: now, rotation)
        receipts = []
        while slot := scheduler.next_slot:
            now = slot.scheduled_at
            (result,) = await scheduler.run_due(enabled=True)
            if result.outcome != "completed" or not result.report:
                raise RuntimeError("creator scan failed")
            receipts.append(
                {
                    **_slot_row(slot, rotation),
                    "watchlist_id": result.report.watchlist_id,
                    "items": result.report.items,
                    "state": result.outcome,
                }
            )
        async with db.engine.connect() as conn:
            # Compare actual ledger ownership with the planned slot, independent of registration order.
            entries = dict(
                (await conn.execute(text("select id,channel_id from watched_channels"))).all()
            )
            runs = (
                await conn.execute(text("select count(*) from discovery_scan_runs"))
            ).scalar_one()
            unique = (
                await conn.execute(text("select count(*) from discovery_candidates"))
            ).scalar_one()
            published = (await conn.execute(text("select count(*) from publications"))).scalar_one()
        for row in receipts:
            if entries[row.pop("watchlist_id")] != row["channel_id"]:
                raise RuntimeError("wrong creator")
        if runs != len(receipts) or published:
            raise RuntimeError("unexpected scanner effects")
        return {
            "mode": "offline_synthetic",
            "virtual_hours": 24,
            "creators": len(rotation),
            "scan_runs": runs,
            "unique_fixture_ids": unique,
            "publications": published,
            "acquisitions": 0,
            "external_requests": 0,
            "slots": receipts,
        }
    finally:
        await db.dispose()


async def fixture_tick(directory: Path, index: int):
    """Use a new database connection each tick to exercise restart behavior."""
    path = directory / "fixture.sqlite"
    url = URL.create("sqlite+aiosqlite", database=str(path))
    database = Database(url.render_as_string(hide_password=False))
    try:
        if index == 0:
            await database.create_schema_for_tests()
        provider = FixtureSource()
        watchlist = WatchlistService(
            database.unit_of_work, authorization=provider, resolver=provider
        )
        known = {item.reference for item in await watchlist.list()}
        if not known.issubset(_CHANNELS):
            raise ValueError("unexpected fixture watchlist")
        for channel in _CHANNELS:
            if channel not in known:
                await watchlist.register(channel, operator=_OPERATOR)
        scanner = OneShotScanner(
            database.unit_of_work, provider, configuration=ProviderConfiguration("synthetic")
        )
        slot = START + STEP * index
        scheduler = OfflineDiscoveryScheduler(
            scanner, first_slot=slot, clock=lambda: slot, max_runs_per_tick=1
        )
        (scan,) = await scheduler.run_due(enabled=True)
        if len(scan.channels) != 2 or any(
            report.state != "completed" or report.items > 30 for report in scan.channels
        ):
            raise RuntimeError("incomplete synthetic cycle")
        return [r.items for r in scan.channels]
    finally:
        await database.dispose()


def rehearse(directory: Path, *, resume=False, ticks=SLOTS):
    """A private single-host fixture with a six-slot ceiling and terminal stop."""
    directory = directory.absolute()
    if type(ticks) is not int or ticks < 1:
        raise ValueError("positive tick count required")
    if not resume:
        directory.mkdir(mode=0o700)
    if (
        directory.is_symlink()
        or directory.stat().st_uid != os.getuid()
        or directory.stat().st_mode & 0o077
    ):
        raise ValueError("private fixture directory required")
    state = directory / "control.sqlite"
    for artifact in (state, directory / "worker.lock", directory / "fixture.sqlite"):
        if artifact.is_symlink() or (
            artifact.exists() and (not artifact.is_file() or artifact.stat().st_nlink != 1)
        ):
            raise ValueError("unsafe fixture artifact")
    if resume and not state.is_file():
        raise ValueError("missing rehearsal")
    with (directory / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(sqlite3.connect(state)) as ledger:
            if not resume:
                ledger.execute("create table manifest (plan text, stopped integer)")
                ledger.execute("create table failures (slot integer, category text)")
                ledger.execute("create table slots (slot integer primary key, receipt text)")
                ledger.execute("insert into manifest values (?,0)", (json.dumps(PLAN),))
                ledger.commit()
            plan, stopped = ledger.execute("select * from manifest").fetchone()
            if json.loads(plan) != PLAN:
                raise ValueError("plan changed")
            receipts = [
                json.loads(row[0])
                for row in ledger.execute("select receipt from slots order by slot")
            ]
            if [r["slot"] for r in receipts] != list(range(len(receipts))) or len(receipts) > SLOTS:
                raise ValueError("invalid cursor")
            if receipts and not (directory / "fixture.sqlite").is_file():
                raise ValueError("missing fixture")
            for index in range(len(receipts), min(len(receipts) + ticks, SLOTS)):
                if stopped or (directory / "STOP").exists():
                    ledger.execute("update manifest set stopped=1")
                    ledger.commit()
                    stopped = True
                    break
                due = START + STEP * index
                if due >= END:
                    break
                started = time.monotonic()
                cpu = time.process_time()
                try:
                    counts = asyncio.run(fixture_tick(directory, index))
                except Exception as error:
                    ledger.execute(
                        "insert into failures values (?,?)", (index, type(error).__name__)
                    )
                    ledger.execute("update manifest set stopped=1")
                    ledger.commit()
                    raise
                with closing(
                    sqlite3.connect((directory / "fixture.sqlite").as_uri() + "?mode=ro", uri=True)
                ) as db:
                    unique = db.execute("select count(*) from discovery_candidates").fetchone()[0]
                    if db.execute("select count(*) from publications").fetchone()[0]:
                        raise RuntimeError("fixture isolation violation")
                receipt = {
                    "slot": index,
                    "virtual_utc": due.isoformat(),
                    "examined": counts,
                    "unique_total": unique,
                    "published": 0,
                    "acquired": 0,
                    "network_requests": 0,
                    "cpu_seconds": time.process_time() - cpu,
                    "elapsed_seconds": time.monotonic() - started,
                    "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    "fixture_db_bytes": (directory / "fixture.sqlite").stat().st_size,
                }
                ledger.execute("insert into slots values (?,?)", (index, json.dumps(receipt)))
                ledger.commit()
                receipts.append(receipt)
            return {
                "plan": PLAN,
                "cycles": receipts,
                "stopped": bool(stopped),
                "complete": len(receipts) == SLOTS,
                "failures": ledger.execute("select * from failures").fetchall(),
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--state-dir", type=Path)
    modes.add_argument("--preview-nine", action="store_true", help="Print relative due times only")
    modes.add_argument(
        "--dry-run-nine",
        action="store_true",
        help="Run nine synthetic creator scans per virtual cycle",
    )
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.resume and not args.state_dir:
        parser.error("--resume requires --state-dir")
    if args.preview_nine:
        result = staggered_preview()
    elif args.dry_run_nine:
        result = asyncio.run(dry_run_nine())
    else:
        result = rehearse(args.state_dir.absolute(), resume=args.resume)
    print(json.dumps(result, indent=2, ensure_ascii=False))
