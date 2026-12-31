"""Inspect a private command's existing Telegram preview. No URL fetch or library writes."""

from __future__ import annotations

import asyncio
import math
import re
from datetime import datetime

from ..config import Settings
from ..errors import MediaError
from ..youtube_urls import youtube_url
from .telegram_downloader import _make_client, _session_lock
from .telethon_connection import TelethonConnectionMiddleware

_SHORT = re.compile(
    r"https://(?:(?:www|m)\.)?youtube\.com/shorts/([\w-]{11})(?:\?[a-zA-Z0-9_=&%-]+)?", re.ASCII
)
_PREVIEW_ONLY = "preview_only: Telegram supplied no eligible video document. Stopped here."


def short_id(url: str) -> str | None:
    match = _SHORT.fullmatch(url)
    return match[1] if match else None


async def _inspect(
    transport,
    settings: Settings,
    bot_id: int,
    username: str,
    text: str,
    date: datetime,
    *,
    relay=False,
    preview_url: str | None = None,
):
    from telethon.tl import types

    client = transport.client
    me = await transport.call("account", client.get_me(), timeout=12)
    if not me or me.bot or me.id != settings.admin_user_id:
        return "Session mismatch: sign in with the private admin account."
    peer = await transport.call("bot_resolution", client.get_entity("@" + username), timeout=12)
    if not peer.bot or peer.id != bot_id:
        return "Bot identity mismatch. Stopped."

    # Private message IDs differ across accounts. Bind once using the outgoing
    # copy's peer, sender, exact text and Telegram server timestamp.
    def matches(m):
        # Telegram may omit from_id on the user's own outgoing private messages.
        return (
            m is not None
            and m.out
            and m.sender_id in (None, me.id)
            and m.peer_id == types.PeerUser(bot_id)
            and m.date == date
            and m.raw_text == text
            and not (m.edit_date or m.fwd_from or m.via_bot_id or m.noforwards)
        )

    recent = await client.get_messages(peer, limit=5)
    candidates = [m for m in recent if matches(m)]
    if len(candidates) != 1:
        return "Could not uniquely match an original, unprotected command in this chat."
    message = candidates[0]
    message_id = message.id
    for attempt in range(5):
        if not matches(message) or message.id != message_id:
            return "The message changed or is protected. Stopped."
        if message.media is not None and not isinstance(message.media, types.MessageMediaWebPage):
            return "Unexpected attachment. Stopped."
        page = message.media.webpage if message.media else None
        if page is not None and not isinstance(page, types.WebPagePending):
            break
        if attempt == 4:
            if relay:
                return peer, message_id, None, None, None
            return "Preview missing or still pending after 8 seconds. Stopped."
        await asyncio.sleep(2)
        message = await client.get_messages(peer, ids=message_id)

    if relay:
        result = inspect_page(page, preview_url or text, settings)
        if isinstance(result, str):
            if not result.startswith("preview_only:"):
                return result
            result = None
        title = page.title if isinstance(page, types.WebPage) else None
        return (
            peer,
            message_id,
            result,
            title,
            page.author if isinstance(page, types.WebPage) else None,
        )
    return inspect_page(page, text.split()[1], settings)


def inspect_page(page, url: str, settings: Settings):
    """Return a status or a video Document. Embedded players may coexist with a file."""
    from telethon.tl import types

    if not isinstance(page, types.WebPage):
        return _PREVIEW_ONLY
    try:
        if youtube_url(page.url) != youtube_url(url):
            return "Preview URL mismatch. Stopped."
    except ValueError:
        return "Unrecognized preview URL. Stopped."

    document = page.document
    if not isinstance(document, types.Document):
        if page.embed_url or page.embed_type:
            return "preview_only: Embedded player without a Telegram video document. Stopped."
        if page.photo:
            return "preview_only: Thumbnail without a Telegram video document. Stopped."
        return _PREVIEW_ONLY
    return inspect_document(document, settings)


def inspect_document(document, settings: Settings):
    from telethon.tl import types

    if not isinstance(document, types.Document) or document.mime_type not in {
        "video/mp4",
        "video/webm",
    }:
        return _PREVIEW_ONLY
    attributes = [a for a in document.attributes if isinstance(a, types.DocumentAttributeVideo)]
    if len(attributes) != 1 or any(
        isinstance(a, types.DocumentAttributeAnimated) for a in document.attributes
    ):
        return _PREVIEW_ONLY
    if not (document.id and document.access_hash and document.file_reference):
        return "reference_missing: Video metadata without a usable Telegram reference. Stopped."
    if attributes[0].round_message or attributes[0].w <= 0 or attributes[0].h <= 0:
        return _PREVIEW_ONLY
    duration = attributes[0].duration
    if not math.isfinite(duration) or not 0 < duration <= min(180, settings.max_duration_seconds):
        raise MediaError(code="policy_limit")
    if not 0 < document.size <= min(45, settings.max_download_mb) * 1024 * 1024:
        raise MediaError(code="upload_limit")
    return document


async def check_preview(
    settings: Settings, bot_id: int, username: str, text: str, date: datetime
) -> str:
    """Check one admin message through the user's MTProto view of this bot only."""
    parts = text.split()
    if len(parts) != 2 or not short_id(parts[1]):
        return "Expected one direct Short link. Stopped."
    settings.require_telegram_client()
    if not settings.telegram_session_file.is_file():
        raise MediaError(code="telegram_login")
    try:
        async with asyncio.timeout(60):
            with _session_lock(settings):
                async with TelethonConnectionMiddleware(_make_client(settings)) as transport:
                    result = await transport.call(
                        "preview",
                        _inspect(transport, settings, bot_id, username, text, date),
                        timeout=30,
                    )
                    if isinstance(result, str):
                        return result
                    return describe_video(result)
    except TimeoutError:
        raise MediaError(code="timeout") from None


def describe_video(document) -> str:
    from telethon.tl import types

    video = next(a for a in document.attributes if isinstance(a, types.DocumentAttributeVideo))
    return (
        f"video_reference: Telegram attached a {document.mime_type} video, "
        f"{video.duration:g} s, {video.w}×{video.h}, {document.size} bytes. "
        "Metadata only. Nothing downloaded or sent."
    )
