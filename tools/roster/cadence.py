"""One MeTube flat list per channel. Pending only. Refuse any concurrent queue activity."""

import datetime
import fcntl
import json
import os
import re
import resource
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import requests

from tools.roster.runtime import authorize, launch_child, production
from tools.roster.runtime import state as root
from tools.roster.schedule import creators, validate

u = "http://127.0.0.1:8081/"
session = requests.Session()
session.trust_env = False


def history():
    r = session.get(u + "history", timeout=6, allow_redirects=False)
    r.raise_for_status()
    return r.json()


def stamp():
    return datetime.datetime.now(datetime.UTC).isoformat()


def key(v):
    return v["id"]


window = root / "window"
cfg = json.loads((window / "plan.json").read_text())
validate(cfg, json.loads((window / "cadence.json").read_text()))
deadline = cfg["deadline"]


def read(p):
    return json.loads(p.read_bytes())


def rows(p):
    return list(map(json.loads, p.read_bytes().splitlines())) if p.is_file() else []


def write(p, d):
    with p.open("x") as f:
        json.dump(d, f)
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(p.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def event(kind, **extra):
    with (window / "operations.jsonl").open("a") as f:
        print(json.dumps(dict(utc=stamp(), event=kind, **extra)), file=f, flush=True)
        os.fsync(f.fileno())


def sample():
    mem = {
        k: int(v.split()[0])
        for k, v in (x.split(":", 1) for x in Path("/proc/meminfo").read_text().splitlines())
    }
    net = [
        x.split(":")[1].split()
        for x in Path("/proc/net/dev").read_text().splitlines()[2:]
        if not x.strip().startswith("lo:")
    ]
    event(
        "resources",
        load1=round(os.getloadavg()[0], 2),
        rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        ram_available_kib=mem["MemAvailable"],
        swap_used_kib=mem["SwapTotal"] - mem["SwapFree"],
        disk_free_bytes=shutil.disk_usage(root).free,
        host_rx_bytes=sum(int(x[0]) for x in net),
        host_tx_bytes=sum(int(x[8]) for x in net),
        cpu_s=round(time.process_time(), 2),
        child_cpu_s=round(sum(resource.getrusage(resource.RUSAGE_CHILDREN)[:2]), 2),
    )
    if mem["MemAvailable"] < 420000 or shutil.disk_usage(root).free < 2 * 1024**3:
        raise RuntimeError("pressure")


def check():
    authorize()
    if (
        any(os.path.lexists(n) for n in (root / "STOP", window / "STOP"))
        or time.time() >= deadline - 10
    ):
        raise InterruptedError
    if (
        read(window / "plan.json") != cfg
        or time.time() < cfg["start"]
        or abs(time.time() - time.monotonic() - baseline) > 5
    ):
        raise RuntimeError("configuration or clock changed")


class ValidatorUnavailable(RuntimeError):
    """The operator must repair the validator environment before resuming."""


def require_validators():
    """Stop before consuming a slot when the media tools are unavailable."""
    for name in ("ffmpeg", "ffprobe"):
        path = shutil.which(name)
        if not path:
            event("validator_unavailable", tool=name)
            raise ValidatorUnavailable(f"validator_unavailable:{name}")
        try:
            result = subprocess.run(
                [path, "-version"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            event("validator_unavailable", tool=name)
            raise ValidatorUnavailable(f"validator_unavailable:{name}") from error
        if result.returncode:
            event("validator_unavailable", tool=name)
            raise ValidatorUnavailable(f"validator_unavailable:{name}")


def release():
    with sqlite3.connect((root / "live-only.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("pragma quick_check").fetchone() == ("ok",)
        assert (
            db.execute("select count(*) from publications where state!='confirmed'").fetchone()[0]
            == 0
        )
        assert (
            db.execute(
                "select count(*) from publication_attempts where outcome!='confirmed' or outcome is null"
            ).fetchone()[0]
            == 0
        )
        n = db.execute("select count(*) from publications").fetchone()[0]
        checks = [
            read(root / "confirmed.json"),
            *[read(j) for j in window.glob("*/confirmed.json")],
        ]
        refs = {
            row[0]
            for row in db.execute(
                "select message_id from telegram_message_refs where purpose='destination'"
            )
        }
        assert all(d["status"] == "confirmed" for d in checks)
        assert len(refs) == n and refs == {d["id"] for d in checks}
        assert n <= 9 and n == len(list(window.glob("*/confirmed.json"))) + 1
        assert (
            n
            == db.execute(
                "select count(*) from telegram_message_refs where purpose='destination' and message_id>0"
            ).fetchone()[0]
        )
        return n


def fetch_metadata(vid):
    assert re.fullmatch("[a-zA-Z0-9_-]{11}", vid)
    check()
    start = time.monotonic()
    try:
        r = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "yt_dlp",
                "--ignore-config",
                "--no-cache-dir",
                "--skip-download",
                "--simulate",
                "--no-playlist",
                "--no-write-thumbnail",
                "--no-write-subs",
                "--ignore-no-formats-error",
                "--socket-timeout",
                "8",
                "--extractor-retries",
                "0",
                "--retries",
                "0",
                "-J",
                "https://www.youtube.com/watch?v=" + vid,
            ],
            check=False,
            capture_output=True,
            timeout=22,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        event("metadata_lookup_failed", category="extractor_unavailable", video=vid)
        raise RuntimeError("metadata lookup failed; stop and inspect") from error
    if r.returncode or r.stderr:
        event("metadata_lookup_failed", category="extractor_failure", video=vid)
        raise RuntimeError("metadata lookup failed; stop and inspect")
    try:
        data = json.loads(r.stdout)
        if not isinstance(data, dict) or data.get("id") != vid:
            raise ValueError("metadata identity mismatch")
    except (ValueError, UnicodeDecodeError) as error:
        event("metadata_lookup_failed", category="invalid_metadata", video=vid)
        raise RuntimeError("metadata lookup failed; stop and inspect") from error
    return {
        "video": vid,
        "utc": stamp(),
        "live_status": data.get("live_status"),
        "title": data.get("title"),
        "duration": data.get("duration"),
        "channel_id": data.get("channel_id"),
        "upload_date": data.get("upload_date"),
        "view_count": data.get("view_count"),
        "caption_available": bool(data.get("subtitles") or data.get("automatic_captions")),
        "metadata_only": True,
        "elapsed": round(time.monotonic() - start, 2),
    }


def discover(c, idx):
    check()
    before = history()
    known = {key(v) for bucket in before.values() for v in bucket}
    if (
        before["queue"]
        or len(known) > 300
        or any(x["status"] != "pending" for x in before["pending"])
    ):
        raise RuntimeError("shared queue occupied")
    payload = {
        "url": "https://www.youtube.com/channel/" + c["channel_id"] + "/shorts",
        "download_type": "video",
        "codec": "auto",
        "format": "mp4",
        "quality": "360",
        "playlist_item_limit": 3,
        "auto_start": False,
        "split_by_chapters": False,
    }
    t = time.monotonic()
    check()
    res = session.post(u + "add", json=payload, timeout=32, allow_redirects=False)
    latency = round(time.monotonic() - t, 3)
    h = history()
    assert not h["queue"] and {key(v) for v in before["done"]} == {key(v) for v in h["done"]}
    current = [x for x in h["pending"] if key(x) not in known]
    if any(v not in h["pending"] for v in before["pending"]):
        raise RuntimeError("unrelated pending row changed")
    assert len(current) <= 3 and all(
        x["status"] == "pending"
        and x["playlist_item_limit"] == 3
        and (x["quality"] == "360")
        and re.fullmatch("[A-Za-z0-9_-]{11}", x["id"])
        and (x["id"] in x["url"])
        and x["url"].startswith("https://www.youtube.com/")
        for x in current
    )
    vids = [x["id"] for x in current]
    by_id = {x["id"]: x for x in current}
    assert len(by_id) == len(current) and known == {
        key(v) for group in h.values() for v in group if key(v) not in by_id
    }
    ack = res.json().get("status") if res.status_code == 200 else "http_error"
    write(
        window / f"list-{idx:03}.json",
        {
            "at": stamp(),
            "http": res.status_code,
            "ack": "ok" if ack == "ok" else "error",
            "videos": vids,
            "elapsed": latency,
            "source": c["handle"],
            "auto_start": False,
        },
    )
    if vids:
        final = history()
        if final != h or ack != "ok":
            raise RuntimeError("concurrent change or ambiguous MeTube response")
        check()
        response = session.post(
            u + "delete",
            json={"where": "queue", "ids": [x["url"] for x in current]},
            timeout=10,
            allow_redirects=False,
        )
        final = history()
        assert (
            response.status_code == 200
            and known == {key(v) for bucket in final.values() for v in bucket}
            and (not final["queue"])
        )
    assert res.status_code not in (401, 403, 429) and res.status_code < 500
    if ack != "ok":
        raise RuntimeError("uncertain add")
    write(window / f"settled-{idx:03}.json", {"clean": True, "utc": stamp()})
    return vids


def child(script, vid, max_s):
    check()
    assert time.time() + max_s + 15 < deadline and re.fullmatch("[A-Za-z0-9_-]{11}", vid)
    t = time.monotonic()
    try:
        r = launch_child(script, vid, max_s, owner)
    except subprocess.TimeoutExpired:
        event("timeout", video=vid, stage=script)
        raise
    event(
        "worker",
        video=vid,
        operation=script,
        exit=r.returncode,
        elapsed=round(time.monotonic() - t, 2),
    )
    if r.returncode:
        raise RuntimeError("one-shot failed")


def rejected_download(folder):
    report = folder / "retrieved-media.json"
    if not report.is_file():
        return False
    data = read(report)
    if data.get("state") != "rejected" or data.get("category") not in (
        "format_unavailable",
        "media_validation",
        "upload_limit",
        "download_output",
    ):
        return False
    if any(
        (folder / name).exists()
        for name in (
            "downloader-paused.json",
            "submission-ready.json",
            "intent-placed.json",
            "dispatch-reservation.json",
            "telegram-receipt.json",
            "confirmed.json",
        )
    ):
        return False
    with sqlite3.connect(
        (root / "live-only.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        return (
            db.execute(
                "select 1 from cat_video_submissions where source_media_id=?", (folder.name,)
            ).fetchone()
            is None
        )


def run_item(c, vid, vids, meta, idx):
    if not eligible(c, vid, meta):
        raise ValueError("ineligible item")
    check()
    require_validators()
    if release() >= 9 or time.time() + 500 > deadline:
        return
    if vid not in vids or len(vids) > 3:
        raise ValueError("outside discovered list")
    assert not list(window.glob("*/downloader-paused.json"))
    for file in window.glob("*/owner-item.json"):
        q = read(file)
        if (q["channel_id"] == c["channel_id"] and not rejected_download(file.parent)) or vid == q[
            "video_id"
        ]:
            return
    with sqlite3.connect(production.as_uri() + "?mode=ro", uri=True) as db:
        if db.execute(
            "select 1 from cat_video_submissions where source_media_id=?", (vid,)
        ).fetchone():
            return
    dest = window / vid
    dest.mkdir(mode=448)
    write(
        dest / "owner-item.json",
        {
            "video_id": vid,
            "channel_id": c["channel_id"],
            "handle": c["handle"],
            "playlist": vids,
            "rights": True,
            "slot": idx,
            "duration": meta.get("duration"),
        },
    )
    write(dest / "info-only.jsonl", meta)
    event("candidate", source=c["handle"], video=vid, slot=idx)
    try:
        child("request_roster.py", vid, 255)
    except RuntimeError:
        require_validators()
        if not rejected_download(dest):
            raise
        release()
        event("download_rejected", video=vid, source=c["handle"], slot=idx)
        return
    m = read(dest / "retrieved-media.json")
    assert m["state"] == "verified" and m["id"] == vid and (m["bytes"] > 0)
    assert m["playback"]["video_codec"] == "h264" and m["playback"]["audio_codecs"] == ["aac"]
    assert m["sha256"] != read(root / "retrieved-media.json")["sha256"]
    assert not any(
        m["sha256"] == read(q)["sha256"]
        for q in window.glob("*/retrieved-media.json")
        if q.parent != dest and read(q).get("state") == "verified"
    )
    child("dispatch_roster.py", vid, 200)
    receipt = read(dest / "telegram-receipt.json")
    final = read(dest / "confirmed.json")
    assert (
        final["status"] == "confirmed"
        and final["item"] == vid
        and (receipt["id"] == final["id"])
        and receipt["video"]
        and (receipt["size"] == m["bytes"])
    )
    event(
        "receipt", slot=idx, item=vid, source=c["handle"], message_id=receipt["id"], total=release()
    )


def initial():
    data = [
        r
        for name in ["metube-feeds.jsonl", "metube-last.jsonl"]
        for r in rows(root / name)
        if "result" in r
    ]
    assert [r["id"] for r in data] == cfg["channels"] and len(data) == 9
    return data


def used():
    return {
        read(x)["channel_id"]
        for x in window.glob("*/confirmed.json")
        for x in [x.parent / "owner-item.json"]
    }


def eligible(c, v, meta):
    return (
        meta.get("video") == v
        and bool(meta.get("title"))
        and (meta.get("metadata_only") is True)
        and (meta.get("channel_id") == c["channel_id"])
        and (meta.get("duration") is None or 0 < meta["duration"] <= 60)
        and (meta.get("live_status") not in ("is_live", "is_upcoming"))
    )


def candidate(c, vids, idx):
    check()
    if c["channel_id"] in used() or release() >= 9:
        return False
    past = {read(p)["video_id"] for p in window.glob("*/owner-item.json")} | {
        read(root / "confirmed.json")["item"]
    }
    for v in vids[:3]:
        if v in past or (window / v).exists():
            continue
        with sqlite3.connect(production.as_uri() + "?mode=ro", uri=True) as db:
            if db.execute(
                "select 1 from cat_video_submissions where source_media_id=? or cast(provenance as text) like ?",
                (v, "%" + v + "%"),
            ).fetchone():
                continue
        with sqlite3.connect((root / "live-only.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
            if db.execute(
                "select 1 from cat_video_submissions where source_media_id=?", (v,)
            ).fetchone():
                continue
        meta = fetch_metadata(v)
        write(window / f"metadata-{idx:03}-{v}.json", meta)
        if not eligible(c, v, meta):
            event("metadata_ineligible", video=v, source=c["handle"], slot=idx)
            continue
        event("selected", source=c["handle"], video=v, slot=idx, rank_in_list=vids.index(v) + 1)
        before = release()
        run_item(c, v, vids, meta, idx)
        if rejected_download(window / v):
            assert release() == before
            continue
        if release() != before + 1:
            raise RuntimeError("unconfirmed publication")
        write(
            window / f"published-{idx:03}.json",
            {
                "video": v,
                "message": read(window / v / "confirmed.json")["id"],
                "time": stamp(),
                "source": c["handle"],
            },
        )
        return True
    return False


def process(idx, j):
    c = creators[j]
    assert c["channel_id"] not in used()
    check()
    require_validators()
    sample()
    write(
        window / f"slot-{idx:03}.json",
        {
            "start": stamp(),
            "slot": idx,
            "source": c["handle"],
            "due": read(window / "cadence.json")["due"][idx - 1],
        },
    )
    vids = discover(c, idx)
    event("discovery", slot=idx, handle=c["handle"], items=len(vids))
    return candidate(c, vids, idx)


def audit():
    check()
    assert (
        release() <= 9
        and cfg["deadline"] - cfg["start"] == 86400
        and (cfg["max_publications"] == 9)
    )
    assert (window / "cadence.json").exists()
    assert not list(window.glob("*/downloader-paused.json"))
    for x in window.glob("*/dispatch-reservation.json"):
        assert (x.parent / "confirmed.json").is_file() or rejected_download(x.parent)
    for x in window.glob("*/retrieve-existing.json"):
        assert (x.parent / "confirmed.json").is_file() or rejected_download(x.parent)
    for x in window.glob("*/owner-item.json"):
        assert (x.parent / "confirmed.json").is_file() or rejected_download(x.parent)
    for x in window.glob("slot-*.json"):
        assert (window / x.name.replace("slot-", "settled-")).is_file()


def program():
    validate(cfg, read(window / "cadence.json"))
    initial()
    plan = read(window / "cadence.json")
    assert (
        plan["deadline"] == deadline and plan["start"] == cfg["start"] and (len(plan["due"]) == 7)
    )
    assert len(set(plan["order"])) == 7
    assert (
        all((b - a >= 3600 for a, b in zip(plan["due"], plan["due"][1:])))
        and plan["due"][-1] < deadline - 720
    )
    audit()
    if release() < 2 or creators[8]["channel_id"] not in used() or len(used()) != release() - 1:
        raise RuntimeError("missing opening receipts")
    event(
        "RUNNING",
        policy="latest unposted per source, one at a time",
        end=deadline,
        confirmed=release(),
    )
    for k, (due, j) in enumerate(zip(plan["due"], plan["order"]), 1):
        if release() >= 9:
            break
        checkpoint = window / f"published-{k:03}.json"
        if checkpoint.exists():
            posted = read(checkpoint)
            assert re.fullmatch("[a-zA-Z0-9_-]{11}", posted["video"])
            folder = window / posted["video"]
            assert read(folder / "confirmed.json")["id"] == posted["message"]
            assert read(folder / "confirmed.json")["item"] == posted["video"]
            assert read(folder / "owner-item.json")["channel_id"] == creators[j]["channel_id"]
            continue
        if (window / f"empty-{k:03}.json").exists():
            continue
        if (window / f"slot-{k:03}.json").exists():
            raise RuntimeError("reserved slot needs inspection")
        if creators[j]["channel_id"] in used():
            raise RuntimeError("unmatched prior receipt")
        event("next", source=creators[j]["handle"], slot=k, due=due)
        while time.time() < due:
            check()
            time.sleep(min(12, max(0, due - time.time())))
        check()
        if time.time() > due + 300:
            event("missed", slot=k)
            continue
        audit()
        if not process(k, j):
            event("no_eligible_item", slot=k, source=creators[j]["handle"])
            write(window / f"empty-{k:03}.json", {"at": stamp()})
    while time.time() < deadline - 11 and release() < 9:
        check()
        time.sleep(max(0, min(15, deadline - time.time() - 11)))
    event("COMPLETED", confirmed=release(), reason="cap" if release() == 9 else "deadline")


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    os.umask(63)
    global owner, baseline
    baseline = time.time() - time.monotonic()
    with (root / "worker.lock").open("a") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any(
            row["event"] in ("COMPLETED", "FAILED", "STOPPED")
            for row in rows(window / "operations.jsonl")
        ):
            raise RuntimeError("terminal window")
        try:
            program()
        except ValidatorUnavailable:
            # A manual restart still checks the lock, scope, ledger and slot journal.
            # An already claimed slot remains fenced by audit().
            raise SystemExit(2) from None
        except InterruptedError:
            event("STOPPED", cause="operator_or_cutoff")
        except Exception as e:  # noqa: BLE001 - record terminal worker failure
            import traceback

            event(
                "FAILED",
                error=type(e).__name__,
                line=traceback.extract_tb(e.__traceback__)[-1].lineno,
            )
            raise SystemExit(2)
