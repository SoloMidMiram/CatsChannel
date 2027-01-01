"""Private roster contracts. Run under Linux without credentials or network."""

import csv
import json
import runpy
import subprocess
import sys
import zipfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

pytest.importorskip("fcntl")
import fcntl

from tools.roster import runtime
from tools.roster.replay import offline_window
from tools.roster.schedule import ORDER, REPO, creators


@pytest.fixture
def worker(monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("unexpected network request")

    monkeypatch.setattr("socket.socket.connect", offline)
    with offline_window() as worker:
        yield worker


def test_clean_checkout_and_optimized_guard():
    cmd = [sys.executable, "-I", str(REPO / "tools/roster/pilot.py"), "replay"]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert "nine" in result.stdout
    assert (
        subprocess.run([cmd[0], "-O", *cmd[1:]], capture_output=True, check=False).returncode != 0
    )


def test_full_cap_receipts_and_terminal_restart(worker, monkeypatch):
    worker.main()
    assert worker.release() == 9 and len(worker.used()) == 8 and worker.session.index == 7
    assert len(list(worker.window.glob("*/dispatch-reservation.json"))) == 7
    with pytest.raises(RuntimeError, match="terminal"):
        worker.main()
    monkeypatch.setattr("shutil.which", lambda _: None)
    runpy.run_module("tools.roster.snapshot_live")
    with zipfile.ZipFile(worker.root / "roster-evidence-24h.zip") as evidence:
        manifest = json.loads(evidence.read("execution-manifest.json"))
        assert manifest["receipts"] == 9
        assert manifest["real_media"] is False
        assert manifest["provenance"]["kind"] == "synthetic"
        assert b"Roster evidence (synthetic)" in evidence.read("EVIDENCE-REPORT.md")
        assert len(evidence.read("schedule.csv").splitlines()) == 8
        assert all(n.endswith((".md", ".csv", ".json")) for n in evidence.namelist())


def test_snapshot_provenance_is_fail_closed_and_preserves_receipt_references(worker, monkeypatch):
    import hashlib

    worker.main()
    monkeypatch.setattr("shutil.which", lambda _: None)
    provenance = worker.root / "evidence-provenance.json"
    folders = [worker.root, *worker.window.glob("*/confirmed.json")]
    folders = [p.parent if p.name == "confirmed.json" else p for p in folders]
    expected = {}
    for folder in folders:
        receipt_id = json.loads((folder / "confirmed.json").read_text())["id"]
        proof = folder / "independent-receipt.json"
        proof.write_text(
            json.dumps({"verified_id": receipt_id, "verified_channel": True, "mp4": True})
        )
        expected[receipt_id] = (
            proof.relative_to(worker.root).as_posix(),
            hashlib.sha256(proof.read_bytes()).hexdigest(),
        )

    def snapshot():
        runpy.run_module("tools.roster.snapshot_live")
        with zipfile.ZipFile(worker.root / "roster-evidence-24h.zip") as archive:
            manifest = json.loads(archive.read("execution-manifest.json"))
            title = archive.read("EVIDENCE-REPORT.md").decode()
        assert f"Roster evidence ({manifest['provenance']['kind']})" in title
        return manifest

    # Even matching synthetic receipts never override the synthetic marker.
    assert snapshot()["provenance"]["kind"] == "synthetic"
    provenance.unlink()
    assert snapshot()["provenance"]["kind"] == "unverified"
    provenance.write_text(
        json.dumps({"kind": "live", "independent_review_reference": "https://example.test/review"})
    )
    before = {
        p.relative_to(worker.root): p.read_bytes()
        for p in [
            worker.root / "live-only.sqlite3",
            *worker.window.rglob("*.json"),
            worker.window / "operations.jsonl",
        ]
    }
    manifest = snapshot()
    assert manifest["real_media"] is None
    assert manifest["provenance"]["kind"] == "unverified"
    assert manifest["provenance"]["claimed_review_reference"] == "https://example.test/review"
    assert {
        x["message_id"]: (x["reference"], x["sha256"])
        for x in manifest["provenance"]["receipt_evidence"]
    } == expected
    assert all((worker.root / p).read_bytes() == data for p, data in before.items())
    first = folders[0] / "independent-receipt.json"
    first.write_text("{}")
    assert snapshot()["provenance"]["kind"] == "unverified"


def test_stop_and_deadline(worker):
    stop = worker.window / "STOP"
    stop.touch()
    with pytest.raises(InterruptedError):
        runtime.authorize()
    stop.unlink()
    worker.time.now = worker.deadline
    with pytest.raises(InterruptedError):
        runtime.authorize()
    assert worker.session.index == 0


def test_revoke_scope(worker):
    worker.authorize()
    (worker.root / "authorization.json").write_text("{}")
    with pytest.raises(PermissionError):
        worker.authorize()


@pytest.mark.parametrize("missing", ["ffmpeg", "ffprobe"])
def test_missing_validator_stops_before_slot_and_allows_resume(worker, monkeypatch, missing):
    monkeypatch.setattr(worker, "require_validators", worker.real_require_validators)
    monkeypatch.setattr(worker.shutil, "which", lambda name: None if name == missing else "/ok")
    monkeypatch.setattr(worker.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    worker.baseline = worker.time.time() - worker.time.monotonic()
    worker.time.now = worker.read(worker.window / "cadence.json")["due"][0]
    with pytest.raises(RuntimeError, match="validator_unavailable:" + missing):
        worker.process(1, ORDER[0])
    assert worker.session.index == 0
    assert not (worker.window / "slot-001.json").exists()
    assert worker.rows(worker.window / "operations.jsonl")[-1]["tool"] == missing
    monkeypatch.setattr(worker.shutil, "which", lambda name: "/ok")
    with (worker.root / "worker.lock").open("a") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        worker.owner = owner
        assert worker.process(1, ORDER[0])
    assert worker.release() == 3


def test_validator_that_cannot_start_fails_preflight(worker, monkeypatch):
    monkeypatch.setattr(worker.shutil, "which", lambda name: "/broken")
    monkeypatch.setattr(worker.subprocess, "run", Mock(side_effect=OSError("missing library")))
    with pytest.raises(RuntimeError, match="validator_unavailable:ffmpeg"):
        worker.real_require_validators()


def test_validator_failure_can_resume_through_main_before_slot_claim(worker, monkeypatch):
    monkeypatch.setattr(worker, "require_validators", worker.real_require_validators)
    monkeypatch.setattr(worker.shutil, "which", lambda _: None)
    with pytest.raises(SystemExit) as failure:
        worker.main()
    assert failure.value.code == 2
    assert not list(worker.window.glob("slot-*.json"))
    assert worker.session.index == 0
    assert worker.rows(worker.window / "operations.jsonl")[-1]["event"] == "validator_unavailable"

    monkeypatch.setattr(worker.shutil, "which", lambda _: "/ok")
    monkeypatch.setattr(worker.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    worker.main()
    assert worker.release() == 9 and worker.session.index == 7


def test_validator_failure_after_slot_claim_cannot_resume_blindly(worker, monkeypatch):
    checks = Mock(side_effect=[None, worker.ValidatorUnavailable("validator_unavailable:ffmpeg")])
    monkeypatch.setattr(worker, "require_validators", checks)
    with pytest.raises(SystemExit):
        worker.main()
    assert (worker.window / "slot-001.json").exists()
    assert worker.release() == 2
    monkeypatch.setattr(worker, "require_validators", lambda: None)
    with pytest.raises(SystemExit):
        worker.main()
    assert worker.release() == 2


def test_exclusive_and_uncertain_restart(worker):
    with (worker.root / "worker.lock").open("a") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            worker.main()
    orphan = worker.window / "unresolved"
    orphan.mkdir()
    (orphan / "dispatch-reservation.json").touch()
    with pytest.raises(SystemExit):
        worker.main()
    assert worker.session.index == 0


def test_failed_send_cannot_retry(worker, monkeypatch):
    original = worker.launch_child

    def uncertain(script, vid, limit, owner):
        if script == "dispatch_roster.py":
            (worker.window / vid / "dispatch-reservation.json").touch()
            return SimpleNamespace(returncode=2)
        return original(script, vid, limit, owner)

    monkeypatch.setattr(worker, "launch_child", uncertain)
    with pytest.raises(SystemExit):
        worker.main()
    assert worker.release() == 2 and worker.session.index == 1
    with pytest.raises(RuntimeError):
        worker.main()


def test_incomplete_slot_and_queue_contention(worker, monkeypatch):
    worker.baseline = worker.time.time() - worker.time.monotonic()
    (worker.window / "slot-001.json").touch()
    with pytest.raises(AssertionError):
        worker.audit()
    monkeypatch.setattr(
        worker, "history", lambda: {"queue": [{"id": "other"}], "done": [], "pending": []}
    )
    with pytest.raises(RuntimeError):
        worker.discover(creators[0], 1)
    assert worker.session.index == 0


def test_metadata_command_and_identity(worker, monkeypatch):
    worker.baseline = worker.time.time() - worker.time.monotonic()
    source = creators[ORDER[0]]
    vid = "example0000"
    command = Mock(
        return_value=SimpleNamespace(
            returncode=0,
            stderr=b"",
            stdout=json.dumps(
                {"id": vid, "title": "Title", "channel_id": source["channel_id"], "duration": 24}
            ),
        )
    )
    monkeypatch.setattr(subprocess, "run", command)
    info = worker.real_fetch_metadata(vid)
    args = command.call_args.args[0]
    assert {"--skip-download", "--simulate", "--ignore-config", "--no-playlist"} <= set(args)
    assert worker.eligible(source, vid, info)
    for change in (
        {"channel_id": None},
        {"duration": 61},
        {"live_status": "is_live"},
        {"metadata_only": False},
    ):
        assert not worker.eligible(source, vid, {**info, **change})


def test_stage_import_and_double_send_fence(worker, monkeypatch):
    import hashlib

    from aiogram.methods import SendVideo
    from aiogram.types import BufferedInputFile, ReplyParameters

    folder = worker.window / "example0000"
    folder.mkdir()
    source = creators[ORDER[0]]
    worker.write(
        folder / "owner-item.json",
        {
            "channel_id": source["channel_id"],
            "video_id": folder.name,
            "playlist": [folder.name],
            "rights": True,
        },
    )
    monkeypatch.setattr(runtime, "item_dir", lambda: folder)
    monkeypatch.setattr("time.time", worker.time.time)
    for name in ("request_roster", "dispatch_roster"):
        module = runpy.run_module("tools.roster." + name)
        assert callable(module["main"])
    receipt = module["TelegramReceipt"]()
    context = receipt.__call__.__globals__
    body = b"simulated"
    digest = hashlib.sha256(body).hexdigest()
    context.update(
        destination=-100123,
        approval={"sha256": digest},
        media={"sha256": digest, "bytes": len(body)},
        verify_policy=lambda: None,
        play={"width": 10, "height": 10, "duration_seconds": 3},
        meta={"title": "fixture"},
        expected_parent=1262,
        shot=source,
        vid=folder.name,
    )
    send = AsyncMock(side_effect=TimeoutError)
    method = SendVideo(
        chat_id=-100123,
        video=BufferedInputFile(body, filename="fixture.mp4"),
        reply_parameters=ReplyParameters(message_id=1262),
    )
    import asyncio

    with pytest.raises(TimeoutError):
        asyncio.run(receipt(send, None, method))
    assert method.reply_parameters.message_id == 1262
    assert method.parse_mode == "HTML" and "<a href=" in method.caption
    with pytest.raises(FileExistsError):
        asyncio.run(receipt(send, None, method))
    assert send.await_count == 1


def test_failed_download_falls_back_and_remaining_slots_continue(worker, monkeypatch):
    original_post = worker.session.post
    original_child = worker.launch_child

    def post(url, **kwargs):
        response = original_post(url, **kwargs)
        if url.endswith("/add") and worker.session.index == 1:
            item = worker.session.pending[1]
            item.update(id="failed00000", url="https://www.youtube.com/watch?v=failed00000")
        return response

    def child(script, vid, limit, owner):
        if vid == "failed00000":
            worker.write(
                worker.window / vid / "retrieved-media.json",
                {"state": "rejected", "category": "media_validation"},
            )
            return SimpleNamespace(returncode=1)
        return original_child(script, vid, limit, owner)

    monkeypatch.setattr(worker.session, "post", post)
    monkeypatch.setattr(worker, "launch_child", child)
    worker.main()
    assert worker.release() == 9 and worker.session.index == 7
    assert worker.rejected_download(worker.window / "failed00000")
    assert not (worker.window / "failed00000" / "dispatch-reservation.json").exists()


@pytest.mark.parametrize("exhausted", [False, True])
def test_snapshot_preserves_every_fallback_attempt(worker, monkeypatch, exhausted):
    original_post = worker.session.post
    original_child = worker.launch_child

    def post(url, **kwargs):
        response = original_post(url, **kwargs)
        if url.endswith("/add") and worker.session.index == 1:
            for index in (1, 2) if exhausted else (1,):
                vid = f"failed{index:05}"
                worker.session.pending[index].update(
                    id=vid, url="https://www.youtube.com/watch?v=" + vid
                )
        return response

    def child(script, vid, limit, owner):
        if vid.startswith("failed"):
            folder = worker.window / vid
            worker.write(folder / "bot-requested.json", {"requested": True})
            worker.write(
                folder / "retrieved-media.json",
                {"id": vid, "state": "rejected", "category": "media_validation"},
            )
            return SimpleNamespace(returncode=1)
        return original_child(script, vid, limit, owner)

    monkeypatch.setattr(worker.session, "post", post)
    monkeypatch.setattr(worker, "launch_child", child)
    worker.main()
    assert worker.release() == (8 if exhausted else 9)
    runpy.run_module("tools.roster.snapshot_live")
    with zipfile.ZipFile(worker.root / "roster-evidence-24h.zip") as evidence:
        downloads = list(csv.DictReader(evidence.read("downloads.csv").decode().splitlines()))
        sources = list(csv.DictReader(evidence.read("source-results.csv").decode().splitlines()))
        assert {x["id"] for x in downloads if x["status"] == "rejected"} == (
            {"failed00001", "failed00002"} if exhausted else {"failed00001"}
        )
        assert all(
            x["failure_category"] == "media_validation"
            for x in downloads
            if x["status"] == "rejected"
        )
        row = next(x for x in sources if x["handle"] == creators[ORDER[0]]["handle"].lstrip("@"))
        assert int(row["download_errors"]) == (2 if exhausted else 1)
        assert int(row["confirmed"]) == (0 if exhausted else 1)
        assert int(row["downloader_requests"]) == (2 if exhausted else 1)
        assert json.loads(evidence.read("execution-manifest.json"))["receipts"] == worker.release()


def test_roster_caption_uses_video_link_entity_without_visible_url():
    from html.parser import HTMLParser

    from tools.roster.captions import roster_caption

    class Capture(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = []
            self.visible = ""

        def handle_starttag(self, tag, attrs):
            if tag == "a":
                self.links.append(dict(attrs)["href"])

        def handle_data(self, data):
            self.visible += data

    parser = Capture()
    parser.feed(roster_caption("Cake & <cat> 😻 #ChefCat", "@ChefCatChangAn666", "PK3pEI4vaNw"))
    assert parser.visible == "Cake & <cat> 😻 #ChefCat\n@ChefCatChangAn666"
    assert parser.links == ["https://www.youtube.com/shorts/PK3pEI4vaNw"]
    with pytest.raises(ValueError):
        roster_caption("title", '@cats" onclick=', "PK3pEI4vaNw")


def test_confirmed_parent_requires_same_creator_confirmed_destination():
    import sqlite3

    from tools.roster.captions import confirmed_parent

    with sqlite3.connect(":memory:") as db:
        db.executescript("""
            create table cat_threads(source_provider text, source_channel_id text, tail_post_id text);
            create table publications(post_id text, destination_chat_id int, state text);
            create table telegram_message_refs(post_id text, chat_id int, purpose text, message_id int);
        """)
        assert confirmed_parent(db, "creator", -100123) is None
        db.execute("insert into cat_threads values ('youtube','creator','post')")
        with pytest.raises(ValueError, match="not confirmed"):
            confirmed_parent(db, "creator", -100123)
        db.execute("insert into publications values ('post',-100123,'confirmed')")
        db.execute("insert into telegram_message_refs values ('post',-100123,'destination',1262)")
        assert confirmed_parent(db, "creator", -100123) == 1262
        assert confirmed_parent(db, "another", -100123) is None
        with pytest.raises(ValueError, match="not confirmed"):
            confirmed_parent(db, "creator", -100456)


@pytest.mark.parametrize(
    ("status", "stderr", "stdout"),
    [
        (1, b"HTTP Error 429", b""),
        (1, b"HTTP Error 403", b""),
        (1, b"captcha", b""),
        (0, b"WARNING: access blocked", b"{}"),
        (0, b"", b"not json"),
    ],
)
def test_metadata_failure_stops_before_another_candidate(
    worker, monkeypatch, status, stderr, stdout
):
    worker.baseline = worker.time.time() - worker.time.monotonic()
    monkeypatch.setattr(worker, "fetch_metadata", worker.real_fetch_metadata)
    monkeypatch.setattr(
        worker.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=status, stderr=stderr, stdout=stdout),
    )
    worker.time.now = worker.read(worker.window / "cadence.json")["due"][0]
    with pytest.raises(RuntimeError, match="metadata lookup failed"):
        worker.process(1, ORDER[0])
    assert worker.session.index == 1
    assert worker.release() == 2
    assert len(list(worker.window.glob("*/owner-item.json"))) == 1
    failures = [
        x
        for x in worker.rows(worker.window / "operations.jsonl")
        if x["event"] == "metadata_lookup_failed"
    ]
    assert len(failures) == 1 and "stderr" not in failures[0]


def test_downloader_response_categories_and_fail_closed():
    from tools.roster.downloader_outcomes import classify

    canonical = "https://www.youtube.com/watch?v=abcdefghijk"

    def message(**changes):
        data = {
            "sender_id": 7,
            "id": 12,
            "raw_text": "",
            "buttons": [],
            "video": None,
            "entities": [],
            "document": None,
            "file": None,
        }
        data.update(changes)
        return SimpleNamespace(**data)

    def category(*messages):
        return classify(messages, sender_id=7, request_id=11, canonical=canonical)[0]

    assert category() == "no_response"
    assert category(message(raw_text="Subscribe to continue")) == "subscription"
    assert category(message(raw_text="Your account is restricted")) == "account_restriction"
    assert category(message(raw_text="processing")) == "unattributed_response"
    assert (
        category(message(document=SimpleNamespace(mime_type="audio/mpeg"))) == "unsupported_media"
    )
    assert (
        category(message(video=True, raw_text="https://youtu.be/other123456"))
        == "ambiguous_response"
    )
    kwargs = {
        "video": True,
        "raw_text": "https://youtu.be/abcdefghijk",
        "document": SimpleNamespace(mime_type="video/mp4"),
        "file": SimpleNamespace(duration=20, size=100),
    }
    assert category(message(**kwargs)) == "matched"
    assert (
        classify(
            [message(**kwargs)],
            sender_id=7,
            request_id=11,
            canonical=canonical,
            previously_unattributed=True,
        )[0]
        == "ambiguous_response"
    )
    assert category(message(**kwargs), message(id=13, raw_text="unknown")) == "ambiguous_response"
    assert category(message(**kwargs), message(**{**kwargs, "id": 13})) == "ambiguous_response"
    assert (
        category(message(**{**kwargs, "file": SimpleNamespace(duration=0, size=100)}))
        == "invalid_duration"
    )
    assert (
        category(message(**{**kwargs, "document": SimpleNamespace(mime_type="video/webm")}))
        == "unsupported_media"
    )
    assert category(message(**{**kwargs, "sender_id": 9})) == "no_response"


@pytest.mark.parametrize(
    "category",
    [
        "subscription",
        "account_restriction",
        "ambiguous_response",
        "timeout",
        "unsupported_media",
        "invalid_duration",
        "telegram_download",
        "telegram_bot_flow",
    ],
)
def test_ambiguous_downloader_outcomes_never_advance(worker, category):
    folder = worker.window / "unposted001"
    folder.mkdir()
    worker.write(folder / "retrieved-media.json", {"state": "rejected", "category": category})
    assert worker.rejected_download(folder) is False
