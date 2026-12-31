"""On-demand virtual pilot. No timers, live transports, credential loading or publication CLI."""

import fcntl
import hashlib
import json
import os
import resource
import sqlite3
import subprocess
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

from sqlalchemy.engine import URL

from ..discovery.cli import _OPERATOR, FixtureSource
from ..discovery.domain import ProviderConfiguration
from ..discovery.scanner import OneShotScanner
from ..discovery.scheduler import StaggeredDiscoveryScheduler
from ..discovery.service import WatchlistService
from ..persistence import Database
from .flow import exercise
from .metrics import summarize

START = datetime(2026, 1, 1, tzinfo=UTC)
END = START + timedelta(days=1)
PROFILE = Path(__file__).resolve().parents[2] / "docs/discovery/cat-pilot-01/plan.json"


def _revision():
    try:
        version = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=PROFILE.parents[3],
            env={"PATH": os.defpath},
            capture_output=True,
            timeout=4,
            check=True,
            text=True,
        )
        return version.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unavailable"


def manifest():
    raw = PROFILE.read_bytes()
    data = json.loads(raw)
    profile = data["nine_creator_discovery"]
    simulation = profile["rehearsal"]
    slots = simulation["send_slots"]
    per_cycle = simulation["cycle_limit"]
    total = simulation["total_limit"]
    if (
        type(per_cycle) is not int
        or not 0 <= per_cycle <= 2
        or type(total) is not int
        or not 0 <= total <= 12
        or not isinstance(slots, list)
        or any(type(i) is not int or not 0 <= i < 54 for i in slots)
        or slots != sorted(set(slots))
        or any(b - a < (4 if a // 9 == b // 9 else 3) for a, b in pairwise(slots))
        or any(data[k] != 0 for k in ("effective_publications", "effective_acquisitions"))
        or profile["creator_count"] != 9
        or data["duration_hours"] != 24
        or data["mode"] != "discovery_only_proposed"
        or data["status"] != "BLOCKED"
        or data["max_shorts_per_creator"] != 30
        or data["max_video_bytes"] != 20 * 1024**2
        or data["max_duration_seconds"] != 60
        or data["acquisition_concurrency"] != 1
        or data["require_hosted_telegram_reference"] is not True
        or any(
            data[k] is not False
            for k in (
                "ffmpeg",
                "local_media",
                "payments",
                "auto_approve",
                "retry_ambiguous",
                "media_downloads_allowed",
            )
        )
    ):
        raise ValueError("unsafe_plan")
    entries = profile["creators_in_slot_order"]
    rotation = {r["channel_id"]: r["handle"] for r in entries}
    if (
        len(rotation) != 9
        or len(entries) != 9
        or len(set(rotation.values())) != 9
        or data["enabled"] is not False
        or profile["enabled"] is not False
        or profile["interval_hours"] != 4
        or profile["max_concurrent_scans"] != 1
        or profile["missed_slots"] != "skip"
        or profile["publication_limit"] != 0
        or profile["acquisition_limit"] != 0
        or data["permitted_live_requests"] != 0
    ):
        raise ValueError("unsafe_plan")
    return {
        "mode": "offline_only",
        "creators": entries,
        "start": START.isoformat(),
        "deadline": END.isoformat(),
        "spacing_seconds": 1600,
        "max_entries": data["max_shorts_per_creator"],
        "mock_cycle_limit": per_cycle,
        "mock_send_slots": slots,
        "mock_total_limit": total,
        "live_limit": 0,
        "size_bytes": data["max_video_bytes"],
        "duration_seconds": data["max_duration_seconds"],
        "review": "synthetic_admin",
        "destination": "fixture_only",
        "revision": _revision(),
        "plan_sha256": hashlib.sha256(raw).hexdigest(),
        "pilot_sha256": hashlib.sha256(
            b"".join(p.read_bytes() for p in sorted(Path(__file__).parent.glob("*.py")))
        ).hexdigest(),
        "modeled_limits": {
            "duration_hours": 24,
            "creators": 9,
            "max_observations_per_creator": 30,
            "telegram_reupload": False,
            "local_media": False,
            "ffmpeg": False,
            "payment": False,
            "acquisition_concurrency": 1,
        },
    }


def allowed(row):
    if any(row.get(flag) is not True for flag in ("rights", "matched", "short")):
        return "unverified"
    if (
        not all(
            type(row.get(k)) is int and row[k] >= 0
            for k in ("views", "likes", "comments", "age_hours")
        )
        or not row["views"]
        or not row["age_hours"]
    ):
        return "missing_metrics"
    if not isinstance(row.get("media_key"), str) or not row["media_key"].strip():
        return "unknown_media"
    for field, cap in [("duration", 60), ("bytes", 20 * 1024**2)]:
        if type(row.get(field)) is not int or not 0 < row[field] <= cap:
            return "invalid_" + field
    return None


TITLES = (
    "Cat 🐈 & friends#cats#fun",
    "A quiet morning",
    "#Кот #猫",
    "A < B & C #kitten",
    "Paws#sleepy#猫",
    "Snack time #food #catlife",
)


def fixture_candidates(ids, creator, channel, index):
    # Synthetic metrics are deliberately independent of the public creators.
    for n, key in enumerate(sorted(set(ids))):
        yield {
            "video_id": key,
            "channel_id": channel,
            "creator": creator,
            "slot": index,
            "title": TITLES[(index // 9 + index % 9) % len(TITLES)],
            "views": 1000 + n,
            "likes": 12,
            "comments": 3,
            "age_hours": 2,
            "duration": 30,
            "bytes": 1048576,
            "media_key": "fixture-" + key,
            "short": True,
            "matched": True,
            "rights": True,
        }


def rank(row):
    return (
        -row["views"] / row["age_hours"],
        -(row["likes"] + row["comments"]) / row["views"],
        row["video_id"],
    )


def guard(folder, now):
    if (folder / "STOP").exists() or not START <= now < END:
        raise RuntimeError("pilot_stopped")


def reserve(conn, clip):
    """Durably consume both budgets before the one simulated send."""
    cycle = clip["slot"] // 9
    with conn:
        conn.execute("begin immediate")
        cfg = json.loads(conn.execute("select manifest from config").fetchone()[0])
        total, used = conn.execute(
            "select count(*),count(case when cycle=? then 1 end) from sends", (cycle,)
        ).fetchone()
        if total >= cfg["mock_total_limit"] or used >= cfg["mock_cycle_limit"]:
            raise RuntimeError("quota_exhausted")
        conn.execute(
            "insert into sends values(?,?,?,?,?,null)",
            (clip["slot"], cycle, clip["channel_id"], clip["video_id"], "sending"),
        )


def result(db):
    row = db.execute("select manifest,stopped,run_id from config").fetchone()
    receipts = [json.loads(r[0]) for r in db.execute("select receipt from ticks order by slot")]
    sends = [
        {
            "slot": x[0],
            "cycle": x[1],
            "creator": x[2],
            "video_id": x[3],
            "status": x[4],
            "receipt": json.loads(x[5]) if x[5] else None,
        }
        for x in db.execute("select * from sends order by slot")
    ]
    summary = {}
    for tick in receipts:
        if "statistics" in tick:
            summary[tick["creator"]] = tick["statistics"]
    return {
        "latest_fixture_statistics": summary,
        "cycles": [
            {
                "cycle": n,
                "checks": sum(x["cycle"] == n for x in receipts),
                "observed": sum(x["cycle"] == n and x["state"] == "observed" for x in receipts),
                "reserved": sum(x["cycle"] == n for x in sends),
                "confirmed": sum(x["cycle"] == n and x["status"] == "confirmed" for x in sends),
            }
            for n in sorted({x["cycle"] for x in receipts})
        ],
        "run_id": row[2],
        "manifest": json.loads(row[0]),
        "stop_reason": row[1],
        "slots": receipts,
        "attempts": sends,
        "live_sends": 0,
        "live_acquisitions": 0,
        "external_bytes": 0,
        "review_required": [s["slot"] for s in sends if s["status"] != "confirmed"],
    }


def inspect(folder, *, stop=False):
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise ValueError("private_directory_required")
    if (folder / "audit.sqlite").is_symlink() or not (folder / "audit.sqlite").is_file():
        raise ValueError("unknown_run")
    db_url = (folder / "audit.sqlite").resolve().as_uri()
    with closing(sqlite3.connect(db_url + "?mode=ro", uri=True)) as db:
        if not db.execute("select 1 from config").fetchone():
            raise ValueError("unknown_run")
        if stop:
            os.close(os.open(folder / "STOP", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600))
        report = result(db)
        report["stop_requested"] = (folder / "STOP").exists()
        return report


@contextmanager
def ownership(folder, resume):
    if not resume:
        folder.mkdir(mode=0o700)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise ValueError("private_directory_required")
    for p in (folder / "audit.sqlite", folder / "fixture.sqlite", folder / "owner.lock"):
        if p.is_symlink() or (p.exists() and (not p.is_file() or p.stat().st_nlink != 1)):
            raise ValueError("unsafe_state")
        if resume and not p.is_file():
            raise ValueError("missing_state")
    with (folder / "owner.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(sqlite3.connect(folder / "audit.sqlite")) as db:
            if not resume:
                db.executescript("""
                    create table config(manifest text,stopped text,run_id text);
                    create table ticks(slot integer primary key,receipt text);
                    create table identities(video_id text primary key,media_key text unique);
                    create table sends(slot integer primary key,cycle integer,creator text,video_id text unique,status text,receipt text);
                """)
                db.execute(
                    "insert into config values (?,null,lower(hex(randomblob(16))))",
                    (json.dumps(manifest()),),
                )
                db.commit()
            if json.loads(db.execute("select manifest from config").fetchone()[0]) != manifest():
                raise ValueError("changed_manifest")
            # A crash across the service/receipt boundary must never trigger automatic resend.
            with db:
                if db.execute("update sends set status='unknown' where status='sending'").rowcount:
                    db.execute("update config set stopped='reconciliation'")
                # Skip unfinished work, retaining dedup keys and any confirmed parent.
                # A reservation whose outcome is unknown still fences the entire run.
                pending = db.execute(
                    "select slot,receipt from ticks where json_extract(receipt,'$.state')='running'"
                ).fetchall()
                for index, raw in pending:
                    tick = json.loads(raw)
                    action = db.execute(
                        "select status,receipt from sends where slot=?", (index,)
                    ).fetchone()
                    tick.update(state="interrupted", reason="crash_skip")
                    if action:
                        tick.update(acquisition="fixture_reference", delivery=action[0])
                        if action[1]:
                            tick["stage_ms"].update(json.loads(action[1])["stage_ms"])
                    db.execute("update ticks set receipt=? where slot=?", (json.dumps(tick), index))
            yield db


async def deliver(conn, database, clip, guard, *, lost_ack=False):
    guard()
    if allowed(clip):
        raise ValueError("inadmissible")
    with conn:
        if not conn.execute(
            "insert or ignore into identities values(?,?)", (clip["video_id"], clip["media_key"])
        ).rowcount:
            return "duplicate"
    last = conn.execute(
        "select receipt from sends where creator=? and status='confirmed' order by slot desc limit 1",
        (clip["channel_id"],),
    ).fetchone()
    parent = json.loads(last[0])["message"] if last else None

    def claim():
        guard()
        reserve(conn, clip)

    receipt = await exercise(database, clip, guard, parent, claim, lost_ack=lost_ack)
    with conn:
        conn.execute(
            "update sends set status='confirmed',receipt=? where slot=? and status='sending'",
            (json.dumps(receipt), clip["slot"]),
        )
    return "confirmed"


async def run(folder, *, resume=False, ticks=54, clock=None, simulate_loss=None):
    if type(ticks) is not int or not 1 <= ticks <= 54:
        raise ValueError("bad_tick_count")
    cfg = manifest()
    eligible_slots = set()
    for cycle in range(6):
        group = [i for i in cfg["mock_send_slots"] if i // 9 == cycle]
        remaining = cfg["mock_total_limit"] - len(eligible_slots)
        eligible_slots.update(group[: min(remaining, cfg["mock_cycle_limit"])])
    rotation = {item["channel_id"]: item["handle"] for item in cfg["creators"]}
    with ownership(folder, resume) as conn:
        prior = result(conn)
        if prior["stop_reason"]:
            return prior
        start = len(prior["slots"])
        if [x["slot"] for x in prior["slots"]] != list(range(start)):
            raise ValueError("bad_cursor")
        path = folder / "fixture.sqlite"
        database = Database(
            URL.create("sqlite+aiosqlite", database=str(path.resolve())).render_as_string(
                hide_password=False
            )
        )
        try:
            if not resume:
                await database.create_schema_for_tests()
            provider = FixtureSource(channels=tuple(rotation))
            service = WatchlistService(
                database.unit_of_work, authorization=provider, resolver=provider
            )
            if not resume:
                for key in rotation:
                    await service.register(key, operator=_OPERATOR)
            ids = {item.id: item.channel_id for item in await service.list()}
            if set(ids.values()) != set(rotation):
                raise ValueError("fixture_roster_changed")
            scanner = OneShotScanner(
                database.unit_of_work, provider, configuration=ProviderConfiguration("synthetic")
            )
            now = START
            schedule = StaggeredDiscoveryScheduler(
                scanner,
                first_slot=START,
                deadline=END,
                clock=lambda: now,
                channel_ids=tuple(rotation),
            )
            for slot in schedule.slots[start : start + ticks]:
                if (folder / "STOP").exists():
                    with conn:
                        conn.execute("update config set stopped='stopped'")
                    break
                now = slot.scheduled_at
                index = slot.index
                channel = slot.channel_id
                receipt = {
                    "slot": index,
                    "virtual_start": now.isoformat(),
                    "permission": "fixture_only",
                    "selection": None,
                    "acquisition": "skipped",
                    "delivery": "skipped",
                    "duplicates": 0,
                    "metrics_available": False,
                    "listing_requests": 0,
                    "stage_ms": {},
                    "cycle": index // 9,
                    "creator": channel,
                    "due": now.isoformat(),
                    "state": "running",
                }
                with conn:
                    conn.execute("insert into ticks values (?,?)", (index, json.dumps(receipt)))
                cpu = time.process_time()
                wall = time.monotonic()

                def check(now=now):
                    guard(folder, clock() if clock else now)

                try:
                    check()
                    *past, attempt = await schedule.run_due(enabled=True)
                    if any(old.outcome != "missed" for old in past) or attempt.slot != slot:
                        raise RuntimeError("cursor_mismatch")
                    scan = attempt.report
                    if (
                        not scan
                        or scan.state != "completed"
                        or ids[scan.watchlist_id] != channel
                        or scan.items > cfg["max_entries"]
                    ):
                        raise RuntimeError("discovery_failed")
                    receipt.update(
                        items=scan.items,
                        pages=scan.page_attempts,
                        discovery_ms=round((time.monotonic() - wall) * 1000, 3),
                    )
                    receipt["listing_requests"] = scan.request_attempts
                    receipt["stage_ms"]["discovery"] = receipt.pop("discovery_ms")
                    ranking_started = time.monotonic()
                    with closing(
                        sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
                    ) as local:
                        videos = local.execute(
                            "select video_id from discovery_candidates where watchlist_id=? order by video_id limit 30",
                            (scan.watchlist_id,),
                        ).fetchall()
                    rows = list(
                        fixture_candidates(
                            [r[0] for r in videos], rotation[channel], channel, index
                        )
                    )
                    receipt["unique"] = len(rows)
                    receipt["metrics_available"] = bool(rows)
                    receipt["synthetic_metrics"] = [
                        {
                            **{
                                k: x[k]
                                for k in ("video_id", "channel_id", "views", "likes", "comments")
                            },
                            "duration_seconds": x["duration"],
                            "published_at": (now - timedelta(hours=x["age_hours"])).isoformat(),
                        }
                        for x in rows
                    ]
                    receipt["statistics"] = summarize(receipt["synthetic_metrics"], now)
                    eligible = [x for x in rows if not allowed(x)]
                    ranked = sorted(eligible, key=rank)
                    receipt.update(
                        state="observed", ranked=len(ranked), excluded=len(rows) - len(eligible)
                    )
                    receipt["stage_ms"]["ranking"] = round(
                        (time.monotonic() - ranking_started) * 1000, 3
                    )
                    if index not in cfg["mock_send_slots"]:
                        receipt["reason"] = "rotation"
                    elif index not in eligible_slots:
                        receipt["reason"] = "quota"
                    else:
                        for row in ranked:
                            receipt["selection"] = {
                                "video_id": row["video_id"],
                                "media_key": row["media_key"],
                                "views_per_hour": row["views"] / row["age_hours"],
                                "engagement_percent": 100
                                * (row["likes"] + row["comments"])
                                / row["views"],
                            }
                            if (
                                await deliver(
                                    conn, database, row, check, lost_ack=index == simulate_loss
                                )
                                == "confirmed"
                            ):
                                receipt.update(
                                    reason="simulated_delivery", video_id=row["video_id"]
                                )
                                break
                            receipt["duplicates"] += 1
                        else:
                            receipt["selection"] = None
                            receipt["reason"] = "duplicate_or_ineligible"
                except Exception as error:  # noqa: BLE001 - fail closed and retain only the exception class
                    code = "failed"
                    if (folder / "STOP").exists():
                        code = "stopped"
                    elif clock and clock() >= END:
                        code = "expired"
                    with conn:
                        if conn.execute(
                            "update sends set status='unknown' where slot=? and status='sending'",
                            (index,),
                        ).rowcount:
                            code = "reconciliation"
                        conn.execute("update config set stopped=?", (code,))
                    receipt.update(state=code, category=type(error).__name__)
                action = conn.execute(
                    "select status,receipt from sends where slot=?", (index,)
                ).fetchone()
                if action:
                    receipt.update(acquisition="fixture_reference", delivery=action[0])
                    if action[1]:
                        receipt["stage_ms"].update(json.loads(action[1])["stage_ms"])
                receipt.update(
                    cpu_seconds=time.process_time() - cpu,
                    elapsed_seconds=time.monotonic() - wall,
                    peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    db_bytes=sum(p.stat().st_size for p in folder.glob("*.sqlite*")),
                    network_bytes=0,
                )
                with conn:
                    conn.execute(
                        "update ticks set receipt=? where slot=?", (json.dumps(receipt), index)
                    )
                if receipt["state"] != "observed":
                    break
            if len(result(conn)["slots"]) == 54:
                with conn:
                    conn.execute("update config set stopped=coalesce(stopped,'deadline')")
            return result(conn)
        finally:
            await database.dispose()
