"""Exercise the actual scheduler with a temporary ledger and synthetic I/O."""

import hashlib
import json
import sqlite3
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tools.roster import runtime
from tools.roster.schedule import ORDER, creators, schedule


class Clock:
    def __init__(self, start):
        self.now = start

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, delay):
        self.now += delay


class Queue:
    """Offline model of the loopback MeTube pending-list contract."""

    def __init__(self):
        self.pending = []
        self.index = 0

    def get(self, url, **kwargs):
        assert url.endswith("/history")
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"queue": [], "done": [], "pending": self.pending.copy()},
        )

    def post(self, url, json, **kwargs):
        if url.endswith("/add"):
            assert json["auto_start"] is False and json["playlist_item_limit"] == 3
            self.index += 1
            for vid in ["already0000", f"ineligible{self.index}", f"candidate0{self.index}"]:
                self.pending.append(
                    {
                        "id": vid,
                        "status": "pending",
                        "playlist_item_limit": 3,
                        "quality": "360",
                        "url": "https://www.youtube.com/watch?v=" + vid,
                    }
                )
        else:
            assert url.endswith("/delete") and json["ids"] == [x["url"] for x in self.pending]
            self.pending.clear()
        return SimpleNamespace(status_code=200, json=lambda: {"status": "ok"})


@contextmanager
def offline_window():
    with tempfile.TemporaryDirectory(prefix="offline-cadence-") as directory:
        root = Path(directory)
        (root / "evidence-provenance.json").write_text('{"kind": "synthetic"}\n')
        window = root / "window"
        window.mkdir()

        def write(path, value):
            path.write_text(json.dumps(value) + "\n")

        start = 1700000000
        plan = schedule(start)
        cfg = {
            "start": start,
            "deadline": plan["deadline"],
            "channels": [c["channel_id"] for c in creators],
            "owner_approved": True,
            "max_publications": 9,
            "already_qualified": 1,
            "per_channel": 1,
            "limit_per_page": 3,
        }
        write(window / "plan.json", cfg)
        write(window / "cadence.json", dict(**plan, already_confirmed=2, max_total=9))
        write(root / "confirmed.json", {"item": "already0000", "id": 1, "status": "confirmed"})
        write(root / "retrieved-media.json", {"sha256": "qualification"})
        (root / "metube-feeds.jsonl").write_text(
            "".join(
                json.dumps(
                    {
                        "id": c["channel_id"],
                        "source": c["handle"],
                        "time": "fixture",
                        "videos": [],
                        "result": True,
                    }
                )
                + "\n"
                for c in creators
            )
        )
        first = window / "prior000000"
        first.mkdir()
        write(
            first / "owner-item.json",
            {
                "channel_id": creators[8]["channel_id"],
                "handle": creators[8]["handle"],
                "video_id": first.name,
            },
        )
        write(first / "confirmed.json", {"id": 2, "item": first.name, "status": "confirmed"})
        for idx, folder in enumerate((root, first), 1):
            write(folder / "telegram-receipt.json", {"id": idx, "video": True})
        write(root / "unstage-proof.json", {"clean": True})
        (root / ".env").touch()
        ledger = root / "live-only.sqlite3"
        catalog = root / "catalog.sqlite3"
        submissions = (
            "create table cat_video_submissions(id text, source_media_id text, provenance text)"
        )
        scope_id = "pilot:" + "a" * 40
        with sqlite3.connect(ledger) as db:
            db.execute(submissions)
        with sqlite3.connect(catalog) as db:
            db.executescript(
                submissions
                + """;
            create table cat_posts(id text, submission_id text);
            create table publications(id text, post_id text, destination_chat_id integer, state text, current_attempt_id text);
            create table publication_attempts(id text, outcome text, recovery text);
            create table telegram_message_refs(post_id text, chat_id integer, purpose text,message_id integer);
            create table publication_capacity_scopes(id text, capacity integer, reserved integer);
            create table publication_capacity_reservations(submission_id text, destination_chat_id integer, scope_id text);
            """
            )
            db.execute("insert into publication_capacity_scopes values (?,9,0)", (scope_id,))

        def confirm(n):
            with sqlite3.connect(catalog) as db:
                key = str(n)
                vid = "already0000" if n == 1 else "prior000000" if n == 2 else f"candidate0{n - 2}"
                db.execute("insert into cat_video_submissions values (?,?,?)", (key, vid, "{}"))
                db.execute("insert into cat_posts values (?,?)", (key, key))
                db.execute(
                    "insert into publications values (?,?,?,'confirmed',?)",
                    (key, key, -100123, key),
                )
                db.execute("insert into publication_attempts values (?,'confirmed',NULL)", (key,))
                db.execute(
                    "insert into telegram_message_refs values (?,?,'destination',?)",
                    (key, -100123, n),
                )
                db.execute(
                    "insert into publication_capacity_reservations values (?,?,?)",
                    (key, -100123, scope_id),
                )
                db.execute(
                    "update publication_capacity_scopes set reserved=reserved+1 where id=?",
                    (scope_id,),
                )

        confirm(1)
        confirm(2)
        queue = Queue()

        def metadata(vid):
            creator = creators[ORDER[queue.index - 1]]
            return {
                "video": vid,
                "metadata_only": True,
                "channel_id": creator["channel_id"],
                "title": "Synthetic",
                "duration": 61 if vid.startswith("ineligible") else 30,
            }

        def boundary(script, vid, limit, owner):
            folder = window / vid
            assert vid == f"candidate0{queue.index}"
            if script == "request_roster.py":
                write(
                    folder / "retrieved-media.json",
                    {
                        "state": "verified",
                        "id": vid,
                        "bytes": 1,
                        "sha256": vid,
                        "playback": {"video_codec": "h264", "audio_codecs": ["aac"]},
                    },
                )
            else:
                assert script == "dispatch_roster.py"
                n = queue.index + 2
                write(folder / "dispatch-reservation.json", {"limit": 1})
                write(folder / "telegram-receipt.json", {"id": n, "video": True, "size": 1})
                confirm(n)
                write(folder / "confirmed.json", {"status": "confirmed", "item": vid, "id": n})
            return SimpleNamespace(returncode=0)

        scope = {
            "mode": "private_roster",
            "channels": cfg["channels"],
            "start": start,
            "deadline": plan["deadline"],
            "video_and_audio": True,
            "private_delivery": True,
            "bot_id": 42,
            "downloader_id": 43,
            "downloader": "fixture_bot",
            "destination": -100123,
            "production_db": str(catalog),
        }
        approval = root / "authorization.json"
        write(approval, scope)
        clock = Clock(start)
        digest = hashlib.sha256(approval.read_bytes()).hexdigest()

        # Always import against the synthetic root. Discard its bindings at exit.
        with (
            patch.object(runtime, "state", root, create=True),
            patch.object(runtime, "production", catalog, create=True),
            patch.object(runtime, "approval_digest", digest, create=True),
            patch.object(runtime, "publication_scope", lambda: scope_id),
            patch.object(runtime, "time", clock),
        ):
            from tools.roster import cadence as worker

            worker.real_fetch_metadata = worker.fetch_metadata
            worker.real_require_validators = worker.require_validators
            try:
                with patch.multiple(
                    worker,
                    time=clock,
                    session=queue,
                    sample=lambda: None,
                    require_validators=lambda: None,
                    fetch_metadata=metadata,
                    launch_child=boundary,
                ):
                    yield worker
            finally:
                sys.modules.pop(worker.__name__, None)
                del sys.modules["tools.roster"].cadence


def replay():
    with offline_window() as worker:
        window = worker.window
        queue = worker.session
        # Exercise the durable first-slot checkpoint before scheduler recovery.
        worker.baseline = worker.time.time() - worker.time.monotonic()
        worker.time.now = worker.read(window / "cadence.json")["due"][0]
        with (worker.root / "worker.lock").open("a") as owner:
            import fcntl

            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            worker.owner = owner
            assert worker.process(1, ORDER[0]) and worker.release() == 3
        worker.main()
        result = worker.rows(window / "operations.jsonl")[-1]
        assert result["event"] == "COMPLETED" and result["confirmed"] == 9 and queue.index == 7
        assert len(worker.used()) == 8 and not queue.pending
        print(
            "Offline replay passed. Two opening receipts, seven simulated deliveries, nine total."
        )
