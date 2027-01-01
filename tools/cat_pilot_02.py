"""CAT-PILOT-02. Standalone Linux metadata worker. No application settings or bot imports."""

import argparse
import csv
import fcntl
import hashlib
import http.client
import json
import math
import os
import re
import shutil
import signal
import sqlite3
import ssl
import subprocess
import time
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from statistics import median

RUNTIME = Path("/usr/bin/python3.11")
ROOT = Path(__file__).resolve().parents[1]
ROSTER = ROOT / "docs/discovery/cat-pilot-01/plan.json"
APPROVAL = Path("/etc/cats-pilot-02")
LIVE = Path("/var/lib/cats-pilot-02")
HOST = "www.googleapis.com"
STEP, CREATORS, DAY = 400, 9, 86400
COUNT = DAY // STEP
WINDOW = COUNT * STEP
RETENTION = 2 * DAY
LIMIT = 30
MAX_BODY = 128 * 1024
GRACE = 120
START_FIXTURE = 1767225600


def roster():
    entries = json.loads(ROSTER.read_bytes())["nine_creator_discovery"]["creators_in_slot_order"]
    keys = [x["channel_id"] for x in entries]
    if (
        len(set(keys)) != CREATORS
        or len(keys) != CREATORS
        or not all(re.fullmatch(r"UC[\w-]{22}", k, re.ASCII) for k in keys)
    ):
        raise ValueError("roster")
    return keys


def utc(t):
    return datetime.fromtimestamp(t, UTC).isoformat()


def plan(start):
    return {
        "pilot": "CAT-PILOT-02",
        "start": start,
        "deadline": start + WINDOW,
        "delete_at": start + RETENTION,
        "operation": "metadata",
        "source": "channel uploads",
        "routes": [HOST + "/youtube/v3/channels", HOST + "/youtube/v3/playlistItems"],
        "creators": roster(),
        "spacing": STEP,
        "duration_seconds": WINDOW,
        "slots": COUNT,
        "rounds": COUNT // CREATORS,
        "slots_per_creator": COUNT // CREATORS,
        "max_pages_per_creator": COUNT // CREATORS - 1,
        "due_utc": [utc(start + i * STEP) for i in range(COUNT)],
        "grace_seconds": GRACE,
        "rows": LIMIT,
        "attempt_cap": COUNT,
        "retries_per_slot": 0,
        "retries_total": 0,
        "machine": hashlib.sha256(Path("/etc/machine-id").read_bytes()).hexdigest(),
        "scope": "isolated channel metadata only",
        "python": hashlib.sha256(RUNTIME.read_bytes()).hexdigest(),
        "code": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "roster_digest": hashlib.sha256(ROSTER.read_bytes()).hexdigest(),
    }


def private(path, owner):
    s = path.lstat()
    if path.is_symlink() or s.st_uid != owner or s.st_mode & 0o077:
        raise ValueError("private_path_required")


INSTALL = Path("/opt/cats-pilot-02/tools/cat_pilot_02.py")


def synced():
    try:
        child = subprocess.run(
            ["/usr/bin/timedatectl", "show", "--property=NTPSynchronized", "--value"],
            capture_output=True,
            env={"PATH": os.defpath},
            timeout=3,
            check=True,
        )
        return child.stdout.strip() == b"yes"
    except (OSError, subprocess.SubprocessError):
        return False


def authorization(now, *, reading=False):
    # This file is installed by the privileged operator separately from the worker.
    if Path(__file__).resolve() != INSTALL:
        raise ValueError("unapproved_installation")
    for directory in (
        ROOT,
        Path(__file__).resolve().parent,
        ROSTER.parent,
        ROSTER,
        Path(__file__).resolve(),
    ):
        if directory.is_symlink() or directory.stat().st_uid or directory.stat().st_mode & 0o022:
            raise ValueError("untrusted_source")
    if os.getuid() == 0:
        raise ValueError("unprivileged_worker_required")
    if not synced():
        raise ValueError("unsynchronized_clock")
    directory = APPROVAL.stat()
    if APPROVAL.is_symlink() or directory.st_uid or directory.st_mode & 0o022:
        raise ValueError("approval_directory")
    file = APPROVAL / "authorization.json"
    if file.is_symlink() or file.stat().st_uid or not file.is_file() or file.stat().st_mode & 0o022:
        raise ValueError("unsafe_authorization")
    data = json.loads(file.read_bytes())
    start = data["plan"]["start"]
    if (
        type(start) is not int
        or json.dumps(data["plan"], sort_keys=True) != json.dumps(plan(start), sort_keys=True)
        or not start - 300 <= now < start + (RETENTION if reading else WINDOW)
        or type(data.get("uid")) is not int
        or data.get("uid") != os.getuid()
        or data.get("decision") != "AUTHORIZE METADATA ONLY"
    ):
        raise ValueError("approval_mismatch")
    return data


class Refused(Exception):
    pass


@contextmanager
def owner(folder):
    private(folder, os.getuid())
    with open(
        folder / "worker.lock",
        "a",
        opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW, 0o600),
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def open_run(folder, cfg, mode, resume):
    file = folder / "checks.sqlite"
    if resume:
        private(file, os.getuid())
        if not file.is_file() or file.stat().st_nlink != 1:
            raise ValueError("invalid_database")
    else:
        os.close(os.open(file, os.O_EXCL | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600))
    db = sqlite3.connect(file.resolve().as_uri() + "?mode=rw", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("pragma synchronous=FULL")
        db.execute("pragma secure_delete=ON")
        db.execute("pragma temp_store=MEMORY")
        if not resume:
            db.executescript("""
            create table config(plan text,mode text,stop text,cooldown real,watermark real,run_id text);
            create table checks(slot integer primary key,creator integer,due integer,state text,started real,finished real,truncated integer,rows_seen integer);
            create table calls(slot integer,attempt integer,at real,category text,http_status integer,
              latency_ms real,request_bytes integer,response_bytes integer,wait_seconds real,
              primary key(slot,attempt));
            create table uploads(creator integer primary key,playlist text unique);
            create table observations(slot integer, creator integer,video text,published integer,
              observed real,kind text,primary key(slot,video));
            create table samples(slot integer primary key,rss_peak_kib integer,available_kib integer,
              total_kib integer,swap_used_kib integer,swap_total_kib integer,cpu_s real,
              disk_free integer,db_bytes integer,host_rx_delta integer,host_tx_delta integer);
            """)
            with db:
                db.execute(
                    "insert into config values(?,?,null,0,?,lower(hex(randomblob(16))))",
                    (json.dumps(cfg), mode, cfg["start"] - 300),
                )
                db.executemany(
                    "insert into checks values(?,?,?,'scheduled',null,null,null,null)",
                    [(i, i % CREATORS, cfg["start"] + i * STEP) for i in range(COUNT)],
                )
        m = db.execute("select * from config").fetchone()
        if json.loads(m["plan"]) != cfg or m["mode"] != mode:
            raise ValueError("immutable_plan")
        return db
    except BaseException:
        db.close()
        raise


def snapshot(folder):
    memory = {
        k: int(v.split()[0])
        for k, v in (l.split(":", 1) for l in Path("/proc/meminfo").read_text().splitlines())
        if k in {"MemAvailable", "MemTotal", "SwapTotal", "SwapFree"}
    }
    rx = tx = 0
    for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
        device, values = line.split(":")
        if device.strip() != "lo":
            cols = values.split()
            rx += int(cols[0])
            tx += int(cols[8])
    return {
        "rss_peak_kib": int(
            next(
                l.split()[1]
                for l in Path("/proc/self/status").read_text().splitlines()
                if l.startswith("VmHWM:")
            )
        ),
        "available_kib": memory["MemAvailable"],
        "total_kib": memory["MemTotal"],
        "swap_used_kib": memory["SwapTotal"] - memory["SwapFree"],
        "swap_total_kib": memory["SwapTotal"],
        "disk_free": shutil.disk_usage(folder).free,
        "db_bytes": sum(i.stat().st_size for i in folder.glob("checks.sqlite*")),
        "cpu": time.process_time(),
        "rx": rx,
        "tx": tx,
    }


def record_sample(db, slot, before, after):
    def delta(k):
        n = after[k] - before[k]
        return n if n >= 0 else None

    db.execute(
        "insert or replace into samples values(?,?,?,?,?,?,?,?,?,?,?)",
        (
            slot,
            after["rss_peak_kib"],
            after["available_kib"],
            after["total_kib"],
            after["swap_used_kib"],
            after["swap_total_kib"],
            delta("cpu"),
            after["disk_free"],
            after["db_bytes"],
            delta("rx"),
            delta("tx"),
        ),
    )


def retry_after(raw, now):
    if raw is None:
        return 0
    try:
        if raw.isdigit() and len(raw) < 10:
            return int(raw)
        return max(0, math.ceil(parsedate_to_datetime(raw).timestamp() - now))
    except (ValueError, TypeError, OverflowError, OSError):
        return DAY


def decode(status, raw, channel, now, delay, *, resolving=False):
    if status != 200:
        try:
            reason = json.loads(raw)["error"]["errors"][0]["reason"]
        except (ValueError, TypeError, IndexError, KeyError):
            reason = None
        if reason in ("quotaExceeded", "dailyLimitExceeded"):
            return "quota", [], False, 0
        if status == 429 or reason in ("rateLimitExceeded", "userRateLimitExceeded"):
            return "throttled", [], False, max(3600, delay)
        if status == 404:
            return "unavailable", [], False, delay
        if 500 <= status < 600:
            return "upstream", [], False, max(15, delay)
        return ("access" if status in (401, 403) else "rejected"), [], False, 0
    if delay:
        return "throttled", [], False, delay
    try:
        doc = json.loads(raw)
        items = doc["items"]
        if not isinstance(items, list) or len(items) > LIMIT:
            raise ValueError
        if resolving:
            if len(items) != 1 or items[0]["id"] != channel:
                return "owner_mismatch", [], False, 0
            uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
            if not isinstance(uploads, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", uploads):
                raise ValueError
            return "resolved", uploads, False, 0
        found = []
        for item in items:
            if item["snippet"]["videoOwnerChannelId"] != channel:
                return "owner_mismatch", [], False, 0
            info = item["contentDetails"]
            video = info["videoId"]
            if not isinstance(video, str) or not re.fullmatch(r"[\w-]{11}", video, re.ASCII):
                raise ValueError
            published = info.get("videoPublishedAt")
            when = None
            if published is not None:
                stamp = datetime.fromisoformat(published)
                if stamp.tzinfo is None:
                    raise ValueError
                when = int(stamp.timestamp())
            found.append((video, when))
        return "ok", found, bool(doc.get("nextPageToken")), 0
    except (ValueError, TypeError, KeyError, OverflowError, OSError, IndexError, RecursionError):
        return "schema", [], False, 0


def read_key():
    key_path = APPROVAL / "api-key"
    private(key_path, os.getuid())
    if not key_path.is_file() or key_path.stat().st_nlink != 1:
        raise Refused
    key = key_path.read_text().strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{20,128}", key):
        raise Refused
    return key


def request(channel, folder, now, playlist, gate, due):
    """Fixed HTTPS destination. One connection, one page, no redirect, no media."""
    from urllib.parse import urlencode

    if playlist is None:
        route = "channels"
        params = {
            "part": "contentDetails",
            "id": channel,
            "fields": "items(id,contentDetails/relatedPlaylists/uploads)",
        }
    else:
        route = "playlistItems"
        params = {
            "part": "snippet,contentDetails",
            "playlistId": playlist,
            "maxResults": LIMIT,
            "fields": "nextPageToken,items(snippet(videoOwnerChannelId),contentDetails(videoId,videoPublishedAt))",
        }
    url = "/youtube/v3/" + route + "?" + urlencode(params)
    conn = http.client.HTTPSConnection(HOST, timeout=10, context=ssl.create_default_context())

    def expired(*_):
        raise TimeoutError

    previous = signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, 15)
        try:
            gate()
            key = read_key()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise Refused from exc
        if os.path.lexists(folder / "STOP") or not due <= now() < due + GRACE - 16:
            raise Refused
        conn.request("GET", url, headers={"X-Goog-Api-Key": key, "Accept-Encoding": "identity"})
        response = conn.getresponse()
        delay = retry_after(response.getheader("Retry-After"), now())
        body = response.read(MAX_BODY + 1)
        if len(body) > MAX_BODY:
            return ("oversize", [], False, 0), response.status, len(url), len(body)
        return (
            decode(response.status, body, channel, now(), delay, resolving=playlist is None),
            response.status,
            len(url),
            len(body),
        )
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        conn.close()


def synthetic(channel, folder, now, playlist, gate, due):
    i = roster().index(channel)
    if playlist is None:
        return ("resolved", f"fixture-{i}", False, 0), 200, 0, 0
    # Historical baseline plus a distinct item for every later scheduled observation.
    stamps = [START_FIXTURE - 600]
    offset = i * STEP
    while START_FIXTURE + offset <= now():
        if offset:
            stamps.append(START_FIXTURE + offset - 60)
        offset += STEP * CREATORS
    entries = [
        {
            "snippet": {"videoOwnerChannelId": channel},
            "contentDetails": {
                "videoId": f"test{i}{k:06d}",
                "videoPublishedAt": utc(stamp),
            },
        }
        for k, stamp in enumerate(stamps)
    ]
    raw = json.dumps({"items": entries}).encode()
    return decode(200, raw, channel, now(), 0), 200, 0, 0


def observe(db, tick, rows, now, start):
    seen = set()
    for video, pub in rows:
        prior = db.execute(
            "select published from observations where creator=? and video=? limit 1",
            (tick["creator"], video),
        ).fetchone()
        if prior and prior[0] != pub:
            raise Refused
        if video in seen:
            continue
        seen.add(video)
        if prior:
            kind = "repeat"
        elif pub is None or pub > now:
            kind = "unknown_time"
        elif pub < start:
            kind = "historical"
        else:
            kind = "new_publication"
        db.execute(
            "insert into observations values(?,?,?,?,?,?)",
            (tick["slot"], tick["creator"], video, pub, now, kind),
        )


def run(db, folder, provider, now, sleep, gate=lambda: None, *, virtual=False):
    cfg = json.loads(db.execute("select plan from config").fetchone()[0])
    if cfg != plan(cfg["start"]):
        raise ValueError("invalid_schedule")
    deadline = cfg["deadline"]
    baseline = now() - time.monotonic()
    with db:
        # A committed call may have reached the provider even if the process died.
        if db.execute("update calls set category='unknown' where category='pending'").rowcount:
            db.execute("update config set stop='unresolved_call'")
        db.execute("update checks set state='interrupted' where state='running'")

    def check():
        t = now()
        if db.execute("select stop from config").fetchone()[0]:
            return False
        why = None
        if os.path.lexists(folder / "STOP"):
            why = "operator"
        elif t >= deadline:
            why = "deadline"
        elif not virtual and abs(t - time.monotonic() - baseline) > 3:
            why = "clock_jump"
        elif t < db.execute("select watermark from config").fetchone()[0] - 1:
            why = "clock_regression"
        elif shutil.disk_usage(folder).free < 256 * 1024**2:
            why = "disk_pressure"
        else:
            try:
                gate()
            except (OSError, ValueError, TypeError, KeyError, Refused):
                why = "authorization"
        with db:
            previous = db.execute("select watermark from config").fetchone()[0]
            if why or (not virtual and t - previous >= 60):
                db.execute("update config set watermark=max(watermark,?),stop=?", (t, why))
        return not why

    def wait(t):
        while check():
            if now() >= t:
                return True
            sleep(max(0, min(DAY if virtual else 15, t - now())))
        return False

    for tick in db.execute("select * from checks where state='scheduled' order by slot").fetchall():
        slot = tick["slot"]
        due = tick["due"]
        if not wait(due):
            break
        end = due + GRACE
        if now() >= end:
            with db:
                db.execute("update checks set state='missed' where slot=?", (slot,))
            continue
        cooldown = db.execute("select cooldown from config").fetchone()[0]
        if cooldown >= end:
            with db:
                db.execute("update checks set state='backoff' where slot=?", (slot,))
            continue
        if not wait(cooldown):
            break
        before = snapshot(folder)
        with db:
            db.execute("update config set watermark=max(watermark,?)", (now(),))
            db.execute("update checks set state='running',started=? where slot=?", (now(), slot))
        state = "missed"
        for attempt in range(cfg["retries_per_slot"] + 1):
            if not check() or now() + 16 >= min(deadline, end):
                break
            with db:
                db.execute("begin immediate")
                total, retries = db.execute(
                    "select count(*),coalesce(sum(attempt),0) from calls"
                ).fetchone()
                if total >= cfg["attempt_cap"] or (attempt and retries >= cfg["retries_total"]):
                    break
                db.execute(
                    "insert into calls values(?,?,?,'pending',null,null,null,null,null)",
                    (slot, attempt, now()),
                )
            if not check() or now() + 16 >= min(deadline, end):
                with db:
                    db.execute("delete from calls where slot=? and attempt=?", (slot, attempt))
                break
            mapping = db.execute(
                "select playlist from uploads where creator=?", (tick["creator"],)
            ).fetchone()
            started = time.monotonic()
            status = sent = received = None
            try:
                parsed, status, sent, received = provider(
                    cfg["creators"][tick["creator"]],
                    folder,
                    now,
                    mapping[0] if mapping else None,
                    gate,
                    due,
                )
                state, items, truncated, delay = parsed
            except TimeoutError:
                state, delay = "timeout", 30
            except Refused:
                state, delay = "revoked", 0
            except ssl.SSLError:
                state, delay = "security", 0
            except (OSError, http.client.HTTPException):
                state, delay = "transport", 30
            except Exception:  # noqa: BLE001 - response and credential-bearing errors stay private
                state, delay = "internal", 0
            latency = round(1000 * (time.monotonic() - started), 3)
            finished = now()
            with db:
                if state == "resolved":
                    db.execute("insert into uploads values(?,?)", (tick["creator"], items))
                if state == "ok":
                    db.execute("savepoint page")
                    try:
                        observe(db, tick, items, finished, cfg["start"])
                    except Refused:
                        db.execute("rollback to page")
                        state = "identity_conflict"
                    db.execute("release page")
                db.execute(
                    "update calls set category=?,http_status=?,latency_ms=?,request_bytes=?,response_bytes=?,wait_seconds=? where slot=? and attempt=?",
                    (state, status, latency, sent, received, delay, slot, attempt),
                )
                if delay:
                    db.execute("update config set cooldown=max(cooldown,?)", (finished + delay,))
                if state not in {
                    "ok",
                    "resolved",
                    "unavailable",
                    "upstream",
                    "timeout",
                    "transport",
                    "throttled",
                }:
                    db.execute("update config set stop=?", (state,))
                if state == "resolved":
                    db.execute(
                        "update checks set state='resolved',finished=? where slot=?",
                        (finished, slot),
                    )
                if state == "ok":
                    db.execute(
                        "update checks set state='ok',truncated=?,rows_seen=?,finished=? where slot=?",
                        (int(truncated), len(items), finished, slot),
                    )
            if (
                state not in {"upstream", "timeout", "transport"}
                or attempt
                or finished + delay + 16 >= end
                or retries >= cfg["retries_total"]
                or not wait(finished + delay)
            ):
                break
        with db:
            if state not in {"ok", "resolved"}:
                db.execute(
                    "update checks set state=?,finished=? where slot=?", (state, now(), slot)
                )
            record_sample(db, slot, before, snapshot(folder))
            last = db.execute(
                "select state from checks where started is not null order by slot desc limit 3"
            ).fetchall()
            if len(last) == 3 and all(x[0] in ("upstream", "timeout", "transport") for x in last):
                db.execute("update config set stop=coalesce(stop,'provider_outage')")
    if wait(deadline):
        raise AssertionError("deadline crossed")
    with db:
        db.execute("update checks set state='missed' where state='scheduled' and due<=?", (now(),))
    return db.execute("select stop from config").fetchone()[0]


def spread(xs):
    values = sorted(x for x in xs if x is not None)
    if not values:
        return None
    return {
        "n": len(values),
        "min": values[0],
        "median": median(values),
        "p95": values[math.ceil(0.95 * len(values)) - 1],
        "max": values[-1],
    }


def bounds(success, n):
    if not n:
        return None
    z = 1.96
    p = success / n
    scale = 1 + z * z / n
    center = (p + z * z / (2 * n)) / scale
    margin = z / scale * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(max(0, center - margin), 4), round(min(1, center + margin), 4)]


def report(db, folder):
    config = db.execute("select * from config").fetchone()
    cfg = json.loads(config["plan"])

    checks = [dict(row) for row in db.execute("select * from checks order by slot")]
    calls = [dict(row) for row in db.execute("select * from calls order by slot,attempt")]
    samples = [dict(row) for row in db.execute("select * from samples order by slot")]
    creators = []
    for i, channel in enumerate(cfg["creators"]):
        ticks = [t for t in checks if t["creator"] == i]
        attempts = [a for a in calls if a["slot"] % CREATORS == i]
        ok = sum(t["state"] == "ok" for t in ticks)
        creators.append(
            {
                "creator": i,
                "channel_id": channel,
                "scheduled": len(ticks),
                "started": sum(t["started"] is not None for t in ticks),
                "ok": ok,
                "nonempty": sum(bool(t["rows_seen"]) for t in ticks),
                "limited_pages": sum(bool(t["truncated"]) for t in ticks),
                "attempts": len(attempts),
                "median_latency_ms": (spread(a["latency_ms"] for a in attempts) or {}).get(
                    "median"
                ),
                "coverage": ok / (len(ticks) - 1),
                "coverage_wilson95": bounds(ok, len(ticks) - 1),
            }
        )

        if config["mode"] == "synthetic":
            rows = db.execute(
                "select video,kind from observations where creator=?", (i,)
            ).fetchall()
            counts = Counter(r["kind"] for r in rows)
            creators[-1].update(
                unique=len({r["video"] for r in rows}),
                observations=len(rows),
                historical=counts["historical"],
                new_publications=counts["new_publication"],
                unknown_time=counts["unknown_time"],
                repeats=counts["repeat"],
                within_page_duplicates=sum(t["rows_seen"] or 0 for t in ticks) - len(rows),
            )

    def measured_sum(values):
        return None if not values or None in values else sum(values)

    infra = {
        key: spread(s[key] for s in samples)
        for key in (
            "rss_peak_kib",
            "available_kib",
            "total_kib",
            "swap_used_kib",
            "swap_total_kib",
            "disk_free",
            "db_bytes",
        )
    }
    for key in ("cpu_s", "host_rx_delta", "host_tx_delta"):
        infra[key] = measured_sum([s[key] for s in samples])
    for key in ("request_bytes", "response_bytes"):
        infra[key] = measured_sum([c[key] for c in calls])
    infra["sample_count"] = len(samples)
    infra["scope"] = (
        "Active checks only. Host counters include other users. URL path and payload bytes exclude headers and TLS. Unknown if interrupted."
    )
    if len(samples) != sum(t["started"] is not None for t in checks):
        for k in ("cpu_s", "host_rx_delta", "host_tx_delta"):
            infra[k] = None
    per_hour = []
    for hour in range(cfg["rounds"]):
        batch = checks[hour * CREATORS : (hour + 1) * CREATORS]
        reservations = [a for a in calls if a["slot"] // CREATORS == hour]
        per_hour.append(
            {
                "hour": hour + 1,
                "start_utc": utc(cfg["start"] + hour * STEP * CREATORS),
                "checks": len(batch),
                "ok": sum(t["state"] == "ok" for t in batch),
                "missed": sum(t["state"] == "missed" for t in batch),
                "backoff": sum(t["state"] == "backoff" for t in batch),
                "not_started": sum(t["started"] is None for t in batch),
                "attempts": len(reservations),
                "p95_latency_ms": (spread(a["latency_ms"] for a in reservations) or {}).get("p95"),
                "truncated": sum(bool(t["truncated"]) for t in batch),
                "resolved": sum(t["state"] == "resolved" for t in batch),
            }
        )
    report_data = {
        "run_id": config["run_id"],
        "mode": config["mode"],
        "plan": {k: v for k, v in cfg.items() if k != "machine"},
        "state": lifecycle(config["stop"], all(t["state"] in {"ok", "resolved"} for t in checks)),
        "stop": config["stop"],
        "clock": "accelerated" if config["mode"] == "synthetic" else "UTC",
        "media_operations": 0,
        "publications": 0,
        "start_utc": utc(cfg["start"]),
        "deadline_utc": utc(cfg["deadline"]),
        "delete_at_utc": utc(cfg["delete_at"]),
        "creators": creators,
        "hours": per_hour,
        "resources": infra,
        "reliability": {
            "checks": Counter(t["state"] for t in checks),
            "calls": Counter(a["category"] for a in calls),
            "retries": sum(a["attempt"] for a in calls),
            "response_ms": spread(a["latency_ms"] for a in calls),
        },
        "uncertainty": "24 slots per source including uploads resolution. Checks share an endpoint, network and project. Coverage bounds are descriptive. No recall or Shorts classification is inferred.",
        "decision": "OFFLINE ONLY"
        if config["mode"] == "synthetic"
        else "Manual verification required. No media or delivery authorization.",
    }
    out = folder / "reports"
    out.mkdir(mode=0o700, exist_ok=True)
    private(out, os.getuid())

    def save(name, write):
        final = out / name
        tmp = out / (name + ".tmp")
        tmp.unlink(missing_ok=True)
        with tmp.open("x", encoding="utf-8", newline="") as stream:
            write(stream)
        tmp.replace(final)

    def export(rows, stream):
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    for name, rows in [
        ("creators", creators),
        ("hours", per_hour),
        ("checks", checks),
        ("attempts", calls),
        ("resources", samples),
    ]:
        if rows:
            save(name + ".csv", lambda f, rows=rows: export(rows, f))
    save("results.json", lambda f: json.dump(report_data, f, indent=2, allow_nan=False))
    return {
        "mode": config["mode"],
        "state": report_data["state"],
        "stop": config["stop"],
        "checks": len(checks),
        "attempts": len(calls),
        "observed": sum(t["state"] == "ok" for t in checks),
        "resolved": sum(t["state"] == "resolved" for t in checks),
    }


def lifecycle(reason, complete):
    if reason is None:
        return "RUNNING"
    if reason == "deadline" and complete:
        return "COMPLETED"
    if reason in {"operator", "authorization", "deadline", "revoked"}:
        return "STOPPED"
    return "FAILED"


def ready():
    now = time.time()
    cfg = authorization(now)["plan"]
    private(LIVE, os.getuid())
    if any(os.path.lexists(LIVE / name) for name in ("activation", "STOP", "checks.sqlite")):
        raise Refused
    if now >= cfg["start"] + GRACE - 16:
        raise Refused
    if shutil.disk_usage(LIVE).free < 256 * 1024**2:
        raise Refused
    read_key()
    return cfg


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    actions = parser.add_subparsers(dest="op", required=True)
    actions.add_parser("preflight")
    actions.add_parser("check-approval")
    actions.add_parser("live").add_argument("--mode", required=True, choices=["metadata"])
    actions.add_parser("resume").add_argument("--mode", required=True, choices=["metadata"])
    actions.add_parser("results")
    actions.add_parser("status")
    actions.add_parser("purge")
    actions.add_parser("fixture").add_argument("state", type=Path)
    actions.add_parser("proposal").add_argument("utc_start", type=int)
    args = parser.parse_args()
    if args.op == "preflight":
        try:
            ready()
            state = "READY"
        except (OSError, ValueError, TypeError, KeyError, Refused):
            state = "TECHNICAL_BLOCKED"
        print(
            json.dumps(
                {
                    "state": state,
                    "operation": "metadata",
                    "checks": COUNT,
                    "creators": len(roster()),
                    "max_attempts": COUNT,
                    "window_seconds": WINDOW,
                    "spacing_seconds": STEP,
                    "provider_requests": 0,
                    "clock_synchronized": synced(),
                    "resources": snapshot(Path.cwd()),
                },
                indent=2,
            )
        )
        return 0 if state == "READY" else 2
    if args.op == "proposal":
        print(json.dumps(plan(args.utc_start), indent=2))
        return 0
    if args.op == "check-approval":
        cfg = ready()
        print(
            json.dumps(
                {
                    "state": "READY",
                    "provider_requests": 0,
                    "start_utc": utc(cfg["start"]),
                    "deadline_utc": utc(cfg["deadline"]),
                    "checks": cfg["slots"],
                    "attempt_cap": cfg["attempt_cap"],
                }
            )
        )
        return 0
    if args.op == "fixture":
        folder = args.state
        folder.mkdir(mode=0o700)
        clock = [START_FIXTURE]

        def advance(seconds):
            clock[0] += seconds

        with (
            owner(folder),
            closing(open_run(folder, plan(START_FIXTURE), "synthetic", False)) as db,
        ):
            run(db, folder, synthetic, lambda: clock[0], advance, virtual=True)
            data = report(db, folder)
    elif args.op == "status":
        ticket = authorization(time.time(), reading=True)
        private(LIVE, os.getuid())
        path = LIVE / "checks.sqlite"
        private(path, os.getuid())
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as reader:
            reader.execute("begin")
            manifest, mode, reason, limit = reader.execute(
                "select plan,mode,stop,cooldown from config"
            ).fetchone()
            if mode != "live" or json.loads(manifest) != ticket["plan"]:
                raise Refused
            if os.path.lexists(LIVE / "STOP"):
                reason = "operator"
            print(
                json.dumps(
                    {
                        "state": lifecycle(
                            reason,
                            not reader.execute(
                                "select 1 from checks where state not in ('ok','resolved')"
                            ).fetchone(),
                        ),
                        "states": dict(
                            reader.execute("select state,count(*) from checks group by state")
                        ),
                        "reserved": reader.execute("select count(*) from calls").fetchone()[0],
                        "next_due": reader.execute(
                            "select min(due) from checks where state='scheduled'"
                        ).fetchone()[0],
                        "cooldown_until": limit,
                        "stop": reason,
                        "deadline": ticket["plan"]["deadline"],
                    }
                )
            )
        return 0
    elif args.op == "purge":
        with owner(LIVE):
            (LIVE / "STOP").touch(mode=0o600)
            for name in (
                "checks.sqlite",
                "checks.sqlite-journal",
                "checks.sqlite-shm",
                "checks.sqlite-wal",
            ):
                (LIVE / name).unlink(missing_ok=True)
            if (LIVE / "reports").is_dir():
                shutil.rmtree(LIVE / "reports")
        return 0
    else:
        approval = authorization(time.time(), reading=args.op == "results")
        cfg = approval["plan"]

        def gate():
            read_key()
            if authorization(time.time()) != approval:
                raise Refused

        with owner(LIVE):
            if os.path.lexists(LIVE / "STOP"):
                raise Refused
            if args.op != "results":
                read_key()
            pin = LIVE / "activation"
            stamp = hashlib.sha256(json.dumps(approval, sort_keys=True).encode()).hexdigest()
            if args.op == "live":
                if ready() != cfg:
                    raise Refused
                with pin.open("x") as f:
                    f.write(stamp)
                    f.flush()
                    os.fsync(f.fileno())
                directory_fd = os.open(LIVE, os.O_DIRECTORY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            if pin.is_symlink() or pin.read_text() != stamp:
                raise Refused
            with closing(open_run(LIVE, cfg, "live", args.op != "live")) as db:
                if args.op != "results":
                    run(db, LIVE, request, time.time, time.sleep, gate)
                if authorization(time.time(), reading=True) != approval:
                    raise Refused
                if time.time() >= cfg["delete_at"] or os.path.lexists(LIVE / "STOP"):
                    raise Refused
                data = report(db, LIVE)
    print(json.dumps(data, indent=2))
    return 0 if data["state"] == "COMPLETED" else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - never emit private provider details
        print(json.dumps({"state": "TECHNICAL_BLOCKED", "error": type(exc).__name__}))
        raise SystemExit(2) from None
