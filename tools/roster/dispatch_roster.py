"""Owner-scoped single video delivery with a durable send reservation."""

import asyncio
import datetime
import fcntl
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import sys
import time
import traceback
from pathlib import Path

from tools.roster.runtime import authorize, item_dir, production
from tools.roster.runtime import state as pilot

r = item_dir()


def utc():
    return datetime.datetime.now(datetime.UTC).isoformat()


def read(n):
    return json.loads((r / n).read_text())


def record(n, fields):
    with (r / n).open("x") as out:
        json.dump(dict(at=utc(), **fields), out)
        out.flush()
        os.fsync(out.fileno())
    fd = os.open(r, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


receipt = r / "telegram-receipt.json"
ledger = pilot / "live-only.sqlite3"
from aiogram.methods import SendVideo

from cats_channel.adapters.aiogram_publisher import AiogramPublisher
from cats_channel.bot.transport import create_configured_bot
from cats_channel.config import Settings
from cats_channel.library import verify_download
from cats_channel.persistence import Database
from cats_channel.publication.service import PublicationService
from cats_channel.reply_chains.service import ReplyChainService
from cats_channel.submissions import (
    LibraryManifestSourceResolver,
    SubmissionRequest,
    SubmissionService,
    local_media_from_library_item,
)


def verify_policy():
    scope = authorize()
    if scope["destination"] != destination:
        raise PermissionError("wrong destination")
    assert (
        not (pilot / "STOP").exists()
        and not (r.parent / "STOP").exists()
        and time.time() < expires
        and not (r / "STOP").exists()
        and shutil.disk_usage(r).free > 2 * 1024**3
    )
    assert str(destination) == settings.channel_id and destination == settings.review_channel_id
    assert (
        settings.review_isolation_mode == "private_pilot"
        and approval["rights"]
        and approval["limit"] == 1
        and approval["item"] == vid
    )
    assert approval["sha256"] == media["sha256"] and read("reply-check.json")["caption_matches"]
    assert (r / media["filename"]).resolve().is_relative_to((r / "private-media").resolve())
    assert hashlib.sha256((r / media["filename"]).read_bytes()).hexdigest() == approval["sha256"]
    with sqlite3.connect(production.as_uri() + "?mode=ro", uri=True) as db:
        assert (
            db.execute(
                "select count(*) from cat_video_submissions where source_media_id=? or cast(validation_evidence as text) like ?",
                (vid, "%" + media["sha256"] + "%"),
            ).fetchone()[0]
            == 0
        )
        assert (
            db.execute(
                "select count(*) from publications where state in ('sending','unknown')"
            ).fetchone()[0]
            == 0
        )


class TelegramReceipt:
    async def __call__(self, make_request, bot, method):
        if not isinstance(method, SendVideo):
            assert type(method).__name__ in (
                "GetMe",
                "GetChat",
                "GetChatMember",
                "EditMessageReplyMarkup",
            )
            return await make_request(bot, method)
        assert method.chat_id == destination and method.reply_parameters is None
        assert hashlib.sha256(method.video.data).hexdigest() == approval["sha256"]
        verify_policy()
        method.supports_streaming = True
        method.width = play["width"]
        method.height = play["height"]
        method.duration = round(play["duration_seconds"])
        method.parse_mode = None
        method.caption = (
            meta["title"][:140] + "\n" + shot["handle"] + " · https://www.youtube.com/shorts/" + vid
        )

        stamp = time.monotonic()
        record(
            "dispatch-reservation.json",
            {"source": vid, "sha256": media["sha256"], "method": "sendVideo", "limit": 1},
        )
        authorize()
        response = await make_request(bot, method)
        if response.video and response.video.file_size != media["bytes"]:
            raise RuntimeError("wrong receipt size")
        if (
            response.chat.id != destination
            or response.message_id <= 0
            or not response.video
            or response.document
            or response.video.mime_type != "video/mp4"
        ):
            raise RuntimeError("unverified receipt")
        record(
            "telegram-receipt.json",
            {
                "id": response.message_id,
                "chat_ok": True,
                "video": True,
                "mime": response.video.mime_type,
                "seconds": response.video.duration,
                "size": response.video.file_size,
                "width": response.video.width,
                "height": response.video.height,
                "latency": round(time.monotonic() - stamp, 3),
                "file_unique_digest": hashlib.sha256(
                    response.video.file_unique_id.encode()
                ).hexdigest(),
            },
        )
        return response


async def run():
    db = Database.from_settings(settings)
    bot = create_configured_bot(settings)
    bot.session.middleware(TelegramReceipt())
    try:
        me = await bot.get_me()
        chat = await bot.get_chat(destination)
        assert (
            me.id == authorize()["bot_id"]
            and me.id == bot.id
            and chat.id == destination
            and chat.type == "channel"
            and not chat.username
            and not chat.active_usernames
            and not chat.linked_chat_id
        )
        myself = await bot.get_chat_member(destination, me.id)
        assert myself.status == "administrator" and myself.can_post_messages
        submit = SubmissionService(db.unit_of_work, LibraryManifestSourceResolver())
        from cats_channel.persistence import SourceIdentity

        record(
            "submission-ready.json", {"verified": True, "source": vid, "sha256": media["sha256"]}
        )
        from dataclasses import replace

        annotated = replace(
            item,
            manifest={
                **item.manifest,
                "metadata": {**item.manifest["metadata"], "title": meta["title"][:140]},
            },
        )
        local = local_media_from_library_item(annotated)
        assert local.source_provider == "youtube" and local.source_media_id == vid
        async with db.unit_of_work() as unit:
            thread = await unit.threads.get_or_create(
                SourceIdentity("youtube", shot["channel_id"], shot["handle"])
            )
        res = await submit.submit(SubmissionRequest(local, selected_thread_id=thread.id))
        assert res.disposition == "created"
        sid = res.submission_id
        async with db.unit_of_work() as unit:
            sub = await unit.submissions.get(sid)
            assert (
                sub.source_media_id == vid
                and sub.validation_evidence["sha256"] == media["sha256"]
                and sub.validation_evidence["full_decode"]
            )
            assert sub.status == "validated" and sub.thread_id == thread.id
            assert await unit.threads.get_post_for_submission(sid) is None
            existing = await unit.intents.get_for_submission(sid)
        sender = AiogramPublisher(bot, settings, destination_chat_id=destination, video_only=True)
        chains = ReplyChainService(db.unit_of_work, destination_chat_id=destination)
        service = PublicationService(
            db.unit_of_work, reply_chains=chains, transport=sender, destination_chat_id=destination
        )
        if existing is None:
            await chains.create_normal_intent(sid, sub.thread_id)
        verify_policy()
        record(
            "intent-placed.json",
            {
                "item": vid,
                "sha256": media["sha256"],
                "purpose": "owner authorized private roster item",
                "deadline": expires,
            },
        )
        pub = await asyncio.wait_for(service.approve_pilot(sub.id), timeout=130)
        assert pub.state == "confirmed"
        async with db.unit_of_work() as unit:
            projection = await unit.projections.get_destination(
                post_id=pub.post_id, chat_id=destination
            )
            assert (
                projection.reference.message_id == read("telegram-receipt.json")["id"]
                and projection.reference.chat_id == destination
            )
            assert (
                await unit.publications.get_for_post(pub.post_id, destination)
            ).state == "confirmed"
        record(
            "confirmed.json",
            {
                "id": projection.reference.message_id,
                "status": pub.state,
                "publication": pub.id,
                "item": vid,
                "destination_verified": True,
                "streaming_requested": True,
                "verified_video": True,
            },
        )
        (r / "private-link").write_text(
            "https://t.me/c/" + str(destination)[4:] + "/" + str(projection.reference.message_id)
        )
    finally:
        await bot.session.close()
        await db.dispose()


def main():
    logging.disable(logging.CRITICAL)
    global media, vid, shot, cfg, play, expires, approval, settings, destination, item, meta
    try:
        with (pilot / "delivery.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert not any(
                (r / name).exists()
                for name in [
                    "confirmed.json",
                    "intent-placed.json",
                    "dispatch-reservation.json",
                    "telegram-receipt.json",
                ]
            )
            media = read("retrieved-media.json")
            vid = media["id"]
            shot = read("owner-item.json")
            cfg = json.loads((r.parent / "plan.json").read_text())
            assert (
                vid == shot["video_id"]
                and media["state"] == "verified"
                and media["backend"] == "telegram_bot"
            )
            assert (
                shot["channel_id"] in cfg["channels"]
                and vid in shot["playlist"]
                and shot["rights"] is True
            )
            assert read("reply-check.json")["caption_matches"]
            play = media["playback"]
            assert (
                0 < play["width"] <= 2160
                and 0 < play["height"] <= 3840
                and play["video_codec"] == "h264"
                and play["audio_codecs"] == ["aac"]
            )
            assert 0 < play["duration_seconds"] <= 60 and play["full_decode"] == "passed"
            expires = cfg["deadline"]
            approval = {"rights": True, "limit": 1, "item": vid, "sha256": media["sha256"]}
            settings = Settings(
                database_url="sqlite+aiosqlite:///" + str(ledger),
                _env_file=pilot / ".env",
                download_dir=r / "private-media",
                media_backend="telegram_bot",
                max_download_mb=20,
                max_duration_seconds=60,
            )
            assert settings.database_url.get_secret_value() == "sqlite+aiosqlite:///" + str(ledger)
            destination = int(settings.channel_id)
            assert (
                str(destination).startswith("-100")
                and json.loads((pilot / "bot.json").read_text())["matches"]
            )
            verify_policy()
            assert verify_download(settings, vid)["status"] == "ok"
            from cats_channel.library import _verified_existing
            from cats_channel.models import LibraryItem

            relative = Path("library") / "youtube" / vid
            folder = settings.download_dir / relative
            manifest = _verified_existing(folder, vid)
            item = LibraryItem(
                status="existing",
                item_path=relative.as_posix(),
                media_path=folder / manifest["file"]["name"],
                manifest=manifest,
            )
            assert item.status == "existing" and item.media_path == r / media["filename"]
            assert item.media_path.suffix == ".mp4"
            assert item.manifest["file"]["sha256"] == media["sha256"]
            meta = next(
                x
                for x in map(json.loads, (r / "info-only.jsonl").read_text().splitlines())
                if x["video"] == vid
            )
            assert (
                meta["channel_id"] == shot["channel_id"] and meta["title"] and meta["metadata_only"]
            )
            with sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True) as db:
                assert (
                    db.execute(
                        "select count(*) from publications where state!='confirmed'"
                    ).fetchone()[0]
                    == 0
                )
                assert db.execute("select count(*) from publications").fetchone()[0] < 9
                assert (
                    db.execute(
                        "select count(*) from cat_video_submissions where source_media_id=? or cast(validation_evidence as text) like ?",
                        (vid, "%" + media["sha256"] + "%"),
                    ).fetchone()[0]
                    == 0
                )
                assert (
                    db.execute(
                        "select count(*) from cat_threads where source_channel_id=?",
                        (shot["channel_id"],),
                    ).fetchone()[0]
                    == 0
                )
            assert ledger.is_file()
            asyncio.run(run())
    except Exception as x:  # noqa: BLE001 - record only sanitized failure fields
        with (r / "dispatch-preflight-errors.jsonl").open("a") as f:
            print(
                json.dumps(
                    {
                        "utc": utc(),
                        "error": type(x).__name__,
                        "code": getattr(x, "code", None),
                        "lines": [
                            (Path(t.filename).name, t.lineno)
                            for t in traceback.extract_tb(x.__traceback__)[-5:]
                        ],
                        "dispatched": (r / "dispatch-reservation.json").exists(),
                    }
                ),
                file=f,
            )
        sys.exit(2)
