"""Single authorized item, private validation, zero automatic retries."""

import datetime
import fcntl
import hashlib
import json
import os
import shutil
import sys
import time

from tools.roster.runtime import authorize, item_dir
from tools.roster.runtime import state as pilot

root = item_dir()
shot = json.loads((root / "owner-item.json").read_text())
cfg = json.loads((pilot / "window/plan.json").read_text())


def guard():
    authorize()
    assert (
        cfg["start"] <= time.time() < cfg["deadline"] - 10
        and not (pilot / "STOP").exists()
        and not (pilot / "window/STOP").exists()
    )
    assert (
        shot["channel_id"] in cfg["channels"]
        and shot["video_id"] in shot["playlist"]
        and shot["rights"] is True
    )


guard()
from cats_channel.config import Settings
from cats_channel.library import verify_download
from cats_channel.media import youtube_url
from cats_channel.services.media_service import MediaService


def save(name, value):
    with (root / name).open("x") as out:
        json.dump(value, out)
        out.flush()
        os.fsync(out.fileno())


def now():
    return datetime.datetime.now(datetime.UTC).isoformat()


def go():
    downloader = authorize()["downloader"]
    vid = shot["video_id"]
    assert not (root / "retrieve-existing.json").exists()
    settings = Settings(
        _env_file=pilot / ".env",
        media_backend="telegram_bot",
        telegram_response_timeout=128,
        download_dir=root / "private-media",
        max_duration_seconds=60,
        max_download_mb=20,
        youtube_cookie_file=None,
        youtube_proxy=None,
    )
    assert (
        settings.media_backend == "telegram_bot"
        and not settings.youtube_cookie_file
        and settings.youtube_profile == "baseline"
    )
    if not settings.telethon_session.is_absolute():
        raise ValueError("absolute session path required")
    assert (
        settings.telegram_downloader_bot == downloader and settings.telegram_session_file.is_file()
    )
    import asyncio
    import re
    from contextlib import asynccontextmanager

    from cats_channel.adapters import telegram_downloader as dl

    receive = dl._receive_video

    async def qualify(transport, settings, canonical, directory, token):
        client = transport.client
        original = client.conversation

        @asynccontextmanager
        async def scoped(peer, **kwargs):
            if peer.id != authorize()["downloader_id"]:
                raise PermissionError("unexpected downloader")
            async with original(peer, **kwargs) as conv:

                class ShortRequest:
                    async def send_message(self, link):
                        assert link == canonical and vid in link
                        guard()
                        assert not (root / "bot-requested.json").exists()
                        self.sent = await conv.send_message("https://www.youtube.com/shorts/" + vid)
                        save(
                            "bot-requested.json",
                            {"video": vid, "utc": now(), "request": self.sent.id},
                        )
                        return self.sent

                    async def get_response(self):

                        until = time.monotonic() + 120
                        while time.monotonic() < until:
                            guard()
                            msgs = await client.get_messages(peer, limit=15, min_id=self.sent.id)
                            assert not any(m.out for m in msgs)
                            matches = []
                            for m in msgs:
                                if m.sender_id != peer.id or m.id <= self.sent.id:
                                    continue
                                if (
                                    not m.video
                                    and m.buttons
                                    and any(
                                        "subscribe" in b.text.lower()
                                        for row in m.buttons
                                        for b in row
                                    )
                                ):
                                    save("downloader-paused.json", {"reason": "subscription"})
                                    raise PermissionError
                                if not m.video:
                                    continue
                                links = [
                                    getattr(x, "url", "") or "" for x in m.entities or []
                                ] + re.findall("https://[^ ]+", m.raw_text or "")
                                for link in links:
                                    try:
                                        matches_for_link = youtube_url(link.strip()) == canonical
                                    except ValueError:
                                        matches_for_link = False
                                    if matches_for_link:
                                        matches.append(m)
                                        break
                            if matches:
                                assert len(matches) == 1
                                msg = matches[0]
                                assert (
                                    msg.document.mime_type == "video/mp4"
                                    and 0 < msg.file.duration <= 60
                                    and 0 < msg.file.size <= 20 * 1024**2
                                )
                                save(
                                    "reply-check.json",
                                    {
                                        "caption_matches": True,
                                        "explicit_reply": msg.reply_to_msg_id == self.sent.id,
                                        "seconds": (msg.date - self.sent.date).total_seconds(),
                                        "video_flag": True,
                                        "streaming": any(
                                            getattr(a, "supports_streaming", False)
                                            for a in msg.document.attributes
                                        ),
                                    },
                                )
                                return msg
                            await asyncio.sleep(4)
                        raise TimeoutError

                yield ShortRequest()

        client.conversation = scoped
        try:
            return await receive(transport, settings, canonical, directory, token)
        finally:
            client.conversation = original

    assert shutil.disk_usage(root).free > 2 * 1024**3 and not (root / "STOP").exists()
    start = time.time()
    save(
        "retrieve-existing.json",
        {
            "video": vid,
            "at": now(),
            "deadline": min(start + 255, cfg["deadline"]),
            "owner_scope": "one per original roster channel, explicit owner permission for audio and video",
            "backend": settings.media_backend,
        },
    )
    t = time.monotonic()
    rec = {"id": vid, "start": now(), "attempt": 1}
    try:
        # Only the one-shot process changes the adapter's conversation scope.
        dl._receive_video = qualify
        try:
            item = MediaService(settings).acquire(youtube_url("https://youtu.be/" + vid))
        finally:
            dl._receive_video = receive
        rec["elapsed"] = round(time.monotonic() - t, 3)
        m = item.manifest
        rec.update(
            bytes=item.media_path.stat().st_size,
            suffix=item.media_path.suffix,
            sha256=m["file"]["sha256"],
            playback=m["playback_validation"],
            backend=m["acquisition"]["backend"],
        )
        assert item.status == "stored" and m["source"]["video_id"] == vid
        receipt = m["acquisition"]["receipt"]
        rec["association"] = receipt["correlation"]
        assert receipt["response_message_id"] > receipt["request_message_id"]
        if shot.get("duration"):
            assert abs(float(rec["playback"]["duration_seconds"]) - float(shot["duration"])) <= 1.5
        assert item.media_path.suffix == ".mp4" and 0 < rec["bytes"] <= 20 * 1024**2
        assert m["playback_validation"]["full_decode"] == "passed"
        assert verify_download(settings, vid)["status"] == "ok"
        assert rec["sha256"] == hashlib.sha256(item.media_path.read_bytes()).hexdigest()
        rec.update(state="verified", filename=str(item.media_path.relative_to(root)))
    except Exception as x:  # noqa: BLE001 - record only sanitized failure fields
        rec.update(
            state="rejected",
            reason=type(x).__name__,
            category=getattr(x, "code", "unexpected"),
            line=__import__("traceback").extract_tb(x.__traceback__)[-1].lineno,
        )
    finally:
        rec.update(end=now(), total=round(time.monotonic() - t, 3))
        save("retrieved-media.json", rec)
    return int(rec["state"] != "verified")


def main():
    try:
        with (root / "worker.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            sys.exit(go())
    except Exception as x:  # noqa: BLE001 - record only sanitized failure fields
        import traceback

        save(
            "retrieve-error.json",
            {"type": type(x).__name__, "line": traceback.extract_tb(x.__traceback__)[-1].lineno},
        )
        raise SystemExit(2)
