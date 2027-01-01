"""Resolve a Short from an owner catalog and optional bounded flat creator listings."""

import asyncio
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..errors import MediaError
from ..link_caption import display_text
from .telegram_links import preview_title

MAX_BYTES = 2_000_000
CHANNEL_ID = re.compile(r"UC[0-9A-Za-z_-]{22}")
VIDEO_ID = re.compile(r"[0-9A-Za-z_-]{11}")
BLOCK = re.compile(
    rb"HTTP (?:Error )?(?:401|403|429)|captcha|sign[ -]?in|not a bot|too many requests|"
    rb"rate.limit|blocked|unusual traffic|access denied|challenge required|confirm your age|"
    rb"forbidden|automated queries|temporarily banned|consent required",
    re.IGNORECASE,
)
VIDEO_FIELDS = ("id", "title", "view_count", "like_count", "comment_count", "channel_id")


class ListingUnavailable(Exception):
    """Stop the current intake without forwarding the link."""


class ListingBlocked(ListingUnavailable):
    """A challenge or denial requires an operator reset."""


@dataclass(frozen=True)
class ShortMetadata:
    title: str
    channel: str
    channel_name: str
    counts: dict[str, int]


def _metadata(row: dict) -> ShortMetadata:
    creator = row["playlist_channel_id"]
    if (
        not CHANNEL_ID.fullmatch(creator)
        or row.get("channel_id") not in (None, creator)
        or row.get("playlist_id", creator) != creator
    ):
        raise ValueError
    title = preview_title(row["title"])
    name = display_text(row["playlist_channel"], limit=80)
    if not title or not name:
        raise ValueError
    counts = {}
    for column, field in (
        ("view_count", "views"),
        ("like_count", "likes"),
        ("comment_count", "comments"),
    ):
        value = row.get(column)
        if type(value) is int and 0 <= value <= 10**15:
            counts[field] = value
    return ShortMetadata(title, f"channel/{creator}", name, counts)


def _read_catalog(path: Path) -> dict[str, dict]:
    with path.open("rb") as stream:
        content = stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError
    rows = {}
    for line in content.splitlines():
        row = json.loads(line)
        if row["id"] in rows or not VIDEO_ID.fullmatch(row["id"]):
            raise ValueError
        rows[row["id"]] = row
    return rows


def lookup_short(path: Path, video_id: str) -> ShortMetadata | None:
    try:
        row = _read_catalog(path).get(video_id)
        return _metadata(row) if row else None
    except (OSError, KeyError, TypeError, ValueError, AttributeError) as error:
        raise MediaError(code="telegram_bot_flow") from error


def _merge(path: Path, rows: dict[str, dict]) -> None:
    """Replace the snapshot only after the complete lookup succeeds."""
    previous = _read_catalog(path)
    for video_id, row in rows.items():
        old = previous.get(video_id)
        if old and old["playlist_channel_id"] != row["playlist_channel_id"]:
            raise ValueError
        previous[video_id] = row
    content = b"".join(json.dumps(row).encode() + b"\n" for row in previous.values())
    if len(content) > MAX_BYTES:
        raise ValueError
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


async def _listing(creator: str) -> list[dict]:
    """The child sees a fixed creator URL, no user URLs, secrets, cookies or plugins."""
    if not CHANNEL_ID.fullmatch(creator):
        raise ListingUnavailable
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-B",
        "-m",
        "yt_dlp",
        "--ignore-config",
        "--no-plugin-dirs",
        "--no-cache-dir",
        "--no-cookies",
        "--no-cookies-from-browser",
        "--simulate",
        "--no-mark-watched",
        "--flat-playlist",
        "--abort-on-error",
        "--playlist-end",
        "50",
        "--retries",
        "0",
        "--extractor-retries",
        "0",
        "--socket-timeout",
        "9",
        "--dump-single-json",
        "--",
        f"https://www.youtube.com/channel/{creator}/shorts",
        env={"PATH": os.defpath, "LANG": "C.UTF-8"},
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    # Monitor warnings while the extractor is alive, including partial success.
    assert process.stdout and process.stderr

    async def read_stdout():
        chunks = []
        size = 0
        while chunk := await process.stdout.read(min(65536, MAX_BYTES + 1 - size)):
            size += len(chunk)
            if size > MAX_BYTES:
                raise ListingUnavailable
            chunks.append(chunk)
        return b"".join(chunks)

    reader = asyncio.create_task(read_stdout())
    try:
        async with asyncio.timeout(25):
            async for line in process.stderr:
                if BLOCK.search(line):
                    raise ListingBlocked
            output = await reader
            if not output or await process.wait():
                raise ListingUnavailable
    finally:
        if process.returncode is None:
            process.kill()
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)
        await process.wait()
    # Verify the enclosing tab even if individual flat entries omit creator fields.
    tab = json.loads(output)
    if tab["channel_id"] != creator or not isinstance(tab["entries"], list):
        raise ListingUnavailable
    if not 1 <= len(tab["entries"]) <= 50:
        raise ListingUnavailable
    entries = []
    for clip in tab["entries"]:
        if not isinstance(clip, dict) or clip.get("channel_id") not in (None, creator):
            raise ListingUnavailable
        entries.append(
            {
                **{name: clip[name] for name in VIDEO_FIELDS if name in clip},
                "playlist_channel_id": creator,
                "playlist_channel": tab["channel"],
            }
        )
    return entries


async def resolve_short(
    path: Path, video_id: str, creators: tuple[str, ...]
) -> ShortMetadata | None:
    """Called under the single poller's media gate. Never guess a creator on a miss."""
    latch = path.with_name(path.name + ".blocked")
    if latch.exists():
        raise ListingBlocked
    cached = await asyncio.to_thread(lookup_short, path, video_id)
    if not creators:
        return cached
    if cached:
        if cached.channel not in {f"channel/{creator}" for creator in creators}:
            raise ListingUnavailable
        return cached
    try:
        updates = {}
        for creator in creators:
            for row in await _listing(creator):
                key = row["id"]
                if not VIDEO_ID.fullmatch(key) or row["playlist_channel_id"] != creator:
                    raise ListingUnavailable
                if key in updates and updates[key] != row:
                    raise ListingUnavailable
                if row.get("channel_id") not in (None, creator):
                    raise ListingUnavailable
                if row.get("playlist_id", creator) != creator:
                    raise ListingUnavailable
                updates[key] = row
            if video_id in updates:
                result = _metadata(updates[video_id])
                await asyncio.to_thread(_merge, path, updates)
                return result
        await asyncio.to_thread(_merge, path, updates)
        return None
    except ListingBlocked:
        latch.touch(mode=0o600)
        raise
    except (OSError, TimeoutError, KeyError, TypeError, ValueError, AttributeError) as error:
        raise ListingUnavailable from error


async def lookup_configured_video(
    video_id: str, creators: tuple[str, ...], api_key: str
) -> ShortMetadata | None:
    """Resolve an older video's creator; does not establish Shorts-tab membership."""
    from aiohttp import ClientSession, DummyCookieJar

    from ..discovery.domain import Status
    from ..discovery.youtube_videos import YouTubeVideoLookup

    if not VIDEO_ID.fullmatch(video_id) or not creators or not api_key:
        raise ListingUnavailable
    async with ClientSession(cookie_jar=DummyCookieJar(), trust_env=False) as session:
        result = await YouTubeVideoLookup(session, api_key=api_key).lookup(video_id)
    if result.status == Status.UNAVAILABLE:
        return None
    if result.status != Status.RESOLVED or result.video_id != video_id or result.channel_id is None:
        raise ListingUnavailable
    if result.channel_id not in creators:
        return None
    title = preview_title(result.title) if result.title else video_id
    return ShortMetadata(title or video_id, f"channel/{result.channel_id}", "YouTube creator", {})
