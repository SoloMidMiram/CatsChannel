import csv
import datetime
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import zipfile
from pathlib import Path

from tools.roster.runtime import production, publication_scope
from tools.roster.runtime import state as p
from tools.roster.schedule import REPO

w = p / "window"
out = p / "active-evidence"
if out.is_symlink():
    raise PermissionError("unsafe report target")
out.mkdir(exist_ok=True, mode=0o700)


def read(q):
    return json.loads(q.read_text())


def lines(q):
    return list(map(json.loads, q.read_text().splitlines())) if q.exists() else []


def digest(q):
    return hashlib.sha256(q.read_bytes()).hexdigest()


def emit(n, data):
    file = out / n
    tmp = file.with_suffix(file.suffix + ".tmp")
    if tmp.is_symlink():
        raise PermissionError("unsafe report target")
    if isinstance(data, list) and n.endswith(".csv"):
        with tmp.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=data[0].keys() if data else [])
            writer.writeheader()
            for row in data:
                writer.writerow(
                    {
                        k: (
                            "'" + v
                            if isinstance(v, str) and v.startswith(("=", "+", "-", "@"))
                            else v
                        )
                        for k, v in row.items()
                    }
                )
    else:
        tmp.write_text(
            data if isinstance(data, str) else json.dumps(data, indent=2, ensure_ascii=False)
        )
    tmp.replace(file)


def utc(t):
    return datetime.datetime.fromtimestamp(t, datetime.UTC).isoformat()


cfg = read(w / "plan.json")
events = lines(w / "operations.jsonl")
snapshots = [x for x in events if x["event"] == "resources"]
initial = [
    x for f in ["metube-feeds.jsonl", "metube-last.jsonl"] for x in lines(p / f) if "result" in x
]
roster = {x["id"]: x["source"] for x in initial}
assert list(roster) == cfg["channels"]
scope = {v["source"]: v["id"] for v in initial}
all_lists = [
    {
        "source": d["source"],
        "at": d["time"],
        "videos": d["videos"],
        "elapsed": d.get("elapsed_s"),
        "slot": i,
    }
    for i, d in enumerate(initial)
]
for f in sorted(w.glob("list-*.json")):
    x = read(f)
    all_lists.append(
        {
            "source": x["source"],
            "at": x["at"],
            "videos": x["videos"],
            "elapsed": x.get("elapsed"),
            "slot": int(f.stem.split("-")[1]),
        }
    )
items = {}
for q in sorted(w.glob("*/owner-item.json")):
    items.setdefault(read(q)["handle"], []).append(q.parent)
dl = []
pub = []
receipt_evidence = []
counts = []
fail = []
observations = []
meta = {d["video"]: d for file in ("info-only.jsonl", "info-roster.jsonl") for d in lines(p / file)}
for f in w.glob("metadata-*.json"):
    d = read(f)
    if "video" in d:
        meta[d["video"]] = d


def stats(label, scope_id, path):
    file = path / "retrieved-media.json"
    v = read(file) if file.exists() else {}
    media = v.get("playback", {})
    ack = path / "telegram-receipt.json"
    receipt = read(ack) if ack.exists() else {}
    clock = path / "confirmed.json"
    confirmed = read(clock) if clock.exists() else {}
    dest = path / "dispatch-reservation.json"
    proof = path / "independent-receipt.json" if path != p else p / "independent-receipt.json"
    if confirmed:
        assert confirmed["id"] == receipt["id"] and confirmed["status"] == "confirmed"
        if proof.exists():
            independent = read(proof)
            if (
                independent.get("verified_id") == confirmed["id"]
                and independent.get("verified_channel") is True
                and independent.get("mp4") is True
            ):
                receipt_evidence.append(
                    {
                        "message_id": confirmed["id"],
                        "reference": proof.relative_to(p).as_posix(),
                        "sha256": digest(proof),
                    }
                )
    dl.append(
        {
            "source": label,
            "scope": scope_id,
            "id": v.get("id"),
            "downloader": "Telegram downloader bot",
            "status": v.get("state", "reserved"),
            "failure_category": v.get("category"),
            "started": v.get("start"),
            "ended": v.get("end"),
            "duration_s": v.get("elapsed"),
            "transfer_and_validation_s": v.get("total"),
            "size_bytes": v.get("bytes"),
            "video_seconds": media.get("duration_seconds"),
            "width": media.get("width"),
            "height": media.get("height"),
            "video_codec": media.get("video_codec"),
            "audio": ",".join(media.get("audio_codecs", [])),
            "sha256": v.get("sha256"),
            "full_decode": media.get("full_decode"),
        }
    )
    pub.append(
        {
            "source": label,
            "scope": scope_id,
            "attempts": int(dest.exists()),
            "submitted_video": v.get("id"),
            "status": confirmed.get(
                "status", "reconcile before retry" if dest.exists() else "not dispatched"
            ),
            "confirmed": int(bool(confirmed)),
            "telegram_message_id": confirmed.get("id"),
            "utc": receipt.get("at"),
            "telegram_type": "video" if receipt.get("video") else None,
            "delivery_latency_s": receipt.get("latency"),
            "file_size": receipt.get("size"),
            "receipt_db_match": bool(confirmed),
            "independent_check": None,
            "independent_receipt_present": proof.exists(),
            "streamable": read(proof).get("streaming") if proof.exists() else None,
        }
    )


stats("Owner Short", "separate qualification", p)
for row in dl + pub:
    if row["source"].startswith("@"):
        row["source"] = row["source"].lstrip("@")
for cid, handle in roster.items():
    batch = [r for r in all_lists if r["source"] == handle]
    videos = [v for x in batch for v in x["videos"]]
    for row in batch:
        if not row["videos"]:
            fail.append(
                {
                    "source": handle,
                    "slot": row["slot"],
                    "utc": row["at"],
                    "stage": "MeTube",
                    "reason": "no IDs",
                }
            )
        for j, vid in enumerate(row["videos"]):
            info = meta.get(vid, {})
            observations.append(
                {
                    "source": handle.lstrip("@"),
                    "channel_id": cid,
                    "slot": row["slot"],
                    "position": j + 1,
                    "source_utc": row["at"],
                    "video": vid,
                    "url": "https://www.youtube.com/shorts/" + vid,
                    "metadata_backend": "yt-dlp" if info else "",
                    "title": info.get("title"),
                    "views": info.get("view_count"),
                    "upload_date": info.get("upload_date"),
                    "caption_available": info.get("caption_available"),
                    "observed_by": "MeTube",
                    "prior_observation": any(
                        d["slot"] < row["slot"] and vid in d["videos"] for d in batch
                    ),
                }
            )
    folders = items.get(handle, [])
    for folder in folders:
        stats(handle.lstrip("@"), "roster", folder)
    downloads = [x for x in dl if x["source"] == handle.lstrip("@")]
    posts = [x for x in pub if x["source"] == handle.lstrip("@")]
    confirmed_posts = [x for x in posts if x["confirmed"]]
    assert len(confirmed_posts) <= 1
    post = confirmed_posts[0] if confirmed_posts else (posts[-1] if posts else {})
    m = next((x for x in downloads if x["id"] == post.get("submitted_video")), {})
    if not m and downloads:
        m = downloads[-1]
    counts.append(
        {
            "handle": handle.lstrip("@"),
            "channel_id": cid,
            "source_url": "https://www.youtube.com/channel/" + cid + "/shorts",
            "list_attempts": len(batch),
            "lists_with_ids": sum(bool(b["videos"]) for b in batch),
            "distinct_videos": len(set(videos)),
            "reobserved": len(videos) - len(set(videos)),
            "head_metadata": sum(bool(meta.get(v, {}).get("title")) for v in set(videos)),
            "last_good": max((x["at"] for x in batch if x["videos"]), default=None),
            "last_list_seconds": batch[-1]["elapsed"],
            "downloader_requests": sum(
                (folder / "bot-requested.json").exists() for folder in folders
            ),
            "verified_downloads": sum(x.get("status") == "verified" for x in downloads),
            "download_errors": sum(x.get("status") == "rejected" for x in downloads),
            "transfer_s": m.get("duration_s"),
            "size_bytes": m.get("size_bytes"),
            "duration_s": m.get("video_seconds"),
            "publication_attempts": sum(x["attempts"] for x in posts),
            "confirmed": sum(x["confirmed"] for x in posts),
            "message_id": post.get("telegram_message_id"),
            "latency_s": post.get("delivery_latency_s"),
        }
    )
with sqlite3.connect(production.as_uri() + "?mode=ro", uri=True) as db:
    scope = publication_scope()
    tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
    shared = (
        "publication_capacity_scopes" in tables
        and db.execute("select 1 from publication_capacity_scopes where id=?", (scope,)).fetchone()
        is not None
    )
    if shared:
        records = db.execute(
            "select u.state,r.message_id from publication_capacity_reservations c "
            "left join cat_posts p on p.submission_id=c.submission_id "
            "left join publications u on u.post_id=p.id and u.destination_chat_id=c.destination_chat_id "
            "left join telegram_message_refs r on r.post_id=p.id and r.chat_id=c.destination_chat_id "
            "and r.purpose='destination' where c.scope_id=?",
            (scope,),
        ).fetchall()
    else:
        # Read-only historical evidence remains available before any cutover.
        with sqlite3.connect((p / "live-only.sqlite3").as_uri() + "?mode=ro", uri=True) as legacy:
            records = legacy.execute(
                "select u.state,r.message_id from publications u "
                "left join telegram_message_refs r on r.post_id=u.post_id "
                "and r.chat_id=u.destination_chat_id and r.purpose='destination'"
            ).fetchall()
    states = {}
    for state, _ in records:
        states[state] = states.get(state, 0) + 1
    references = {message for state, message in records if state == "confirmed" and message}
    for row in pub:
        row["receipt_db_match"] = bool(
            row["confirmed"] and row["telegram_message_id"] in references
        )
        if row["confirmed"] and not row["receipt_db_match"]:
            raise RuntimeError("receipt absent from ledger")
    confirmed_count = states.get("confirmed", 0)
    assert confirmed_count <= 9 and confirmed_count == len(references)
    if sum(row["confirmed"] for row in pub) != confirmed_count:
        fail.append(
            {
                "stage": "qualification",
                "reason": "some items incomplete, inspect reservation before recovery",
            }
        )

for q in events:
    if q["event"] in ("FAILED", "timeout", "missed", "validator_unavailable"):
        fail.append(q)
tick = datetime.datetime.now(datetime.UTC).isoformat()
head = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True).strip()
deployed = {k.name: digest(k) for k in Path(__file__).parent.glob("*.py")}
state = next(
    (
        e["event"]
        for e in events[::-1]
        if e["event"] in ("RUNNING", "FAILED", "STOPPED", "COMPLETED", "validator_unavailable")
    ),
    "preflight",
)
unit = os.environ.get("ROSTER_UNIT")
health = "unknown"
if unit and shutil.which("systemctl"):
    health = (
        subprocess.run(
            ["systemctl", "--user", "is-active", "--", unit],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        or "unknown"
    )
fence = read(p / "unstage-proof.json")
provenance_file = p / "evidence-provenance.json"
try:
    declaration = read(provenance_file) if provenance_file.is_file() else {}
except (OSError, ValueError):
    declaration = {}
if not isinstance(declaration, dict):
    declaration = {}
kind = declaration.get("kind")
review = declaration.get("independent_review_reference")
if kind == "synthetic":
    provenance = {"kind": "synthetic", "receipt_evidence": []}
else:
    provenance = {"kind": "unverified", "receipt_evidence": receipt_evidence}
    if kind == "live" and isinstance(review, str):
        provenance["claimed_review_reference"] = review
        provenance["qualification"] = (
            "Local claims and receipt files require independent verification."
        )
emit("source-results.csv", counts)
emit("discovered-videos.csv", observations)
emit("downloads.csv", dl)
emit("publications.csv", pub)
emit("resource-usage.csv", snapshots)
emit("failures.json", fail)
emit(
    "execution-manifest.json",
    {
        "utc": tick,
        "window_start": utc(cfg["start"]),
        "utc_deadline": utc(cfg["deadline"]),
        "state": state,
        "unit": unit,
        "unit_state": health,
        "candidate_revision": head,
        "run_scripts_sha256": deployed,
        "plan_sha256": digest(w / "plan.json"),
        "cadence_sha256": digest(w / "cadence.json"),
        "clock": "VPS UTC",
        "receipts": confirmed_count,
        "pilot_only_database": True,
        "provenance": provenance,
        # A local declaration and receipt files cannot establish authenticity.
        "real_media": False if provenance["kind"] == "synthetic" else None,
        "queue_reconciliation": fence,
    },
)
cadence = read(w / "cadence.json")
emit(
    "schedule.csv",
    [
        {
            "slot": n + 1,
            "source": initial[j]["source"].lstrip("@"),
            "planned_utc": utc(t),
            "actual_receipt": (
                read(w / f"published-{n + 1:03}.json")["message"]
                if (w / f"published-{n + 1:03}.json").exists()
                else None
            ),
        }
        for n, (t, j) in enumerate(zip(cadence["due"], cadence["order"]))
    ],
)
emit(
    "EVIDENCE-REPORT.md",
    f"""# Roster evidence ({provenance["kind"]}) | {state}

Snapshot {tick}. UTC start {utc(cfg["start"])}. Exclusive deadline {utc(cfg["deadline"])}.
Confirmed {confirmed_count}/9 including the separate qualification.
Unit {unit} reported {health}. Host counters include other processes.
Reconcile every send reservation with its Telegram receipt and database projection.
""",
)
assert len(counts) == 9 and any(c["message_id"] for c in counts)
assert len({r["telegram_message_id"] for r in pub if r["confirmed"]}) == confirmed_count
assert sum(x["confirmed"] for x in counts) == confirmed_count - 1
assert len({d["sha256"] for d in dl if d["sha256"]}) == len([d for d in dl if d["sha256"]])
assert all(v["attempts"] <= 1 for v in pub)
assert counts[8]["confirmed"] == 1
tmp = p / "roster-evidence-24h.next"
if tmp.is_symlink():
    raise PermissionError("unsafe archive target")
with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
    for file in sorted(out.iterdir()):
        if (
            file.name
            in {
                "source-results.csv",
                "discovered-videos.csv",
                "downloads.csv",
                "publications.csv",
                "resource-usage.csv",
                "failures.json",
                "execution-manifest.json",
                "schedule.csv",
                "EVIDENCE-REPORT.md",
            }
            and not file.is_symlink()
        ):
            z.write(file, file.name)
with zipfile.ZipFile(tmp) as z:
    assert z.testzip() is None
tmp.replace(p / "roster-evidence-24h.zip")
