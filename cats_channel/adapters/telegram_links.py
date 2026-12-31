"""One private Telegram relay. Never download, upload bytes or open the input URL."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

from ..config import Settings
from ..errors import MediaError
from ..youtube_urls import youtube_url
from .telegram_downloader import _make_client, _session_lock
from .telegram_link_details import preview_fields, response_fields
from .telegram_preview import _inspect, inspect_document
from .telethon_connection import TelethonConnectionMiddleware


@dataclass(frozen=True)
class RelayVideo:
    size: int
    correlation: str
    title: str | None = None
    details: dict = field(default_factory=dict)


def preview_title(value: str | None) -> str | None:
    """Take only the matching Telegram preview title, never downloader text."""
    if not value:
        return None
    cleaned = "".join(c if unicodedata.category(c)[0] != "C" or c.isspace() else "" for c in value)
    title = " ".join(cleaned.split())
    if re.search(r"@|://|www\.|[a-z0-9]\.[a-z]{2,}\b", title, re.IGNORECASE):
        return None
    return title[:120] or None


def direct_link(text: str) -> str | None:
    """Only one literal video URL. Discard tracking and playlist parameters."""
    if (
        len(text) > 2048
        or not text.isascii()
        or any(c.isspace() or not c.isprintable() for c in text)
    ):
        return None
    try:
        parts = urlsplit(text)
        if parts.netloc.lower() not in {
            "youtu.be",
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com",
        }:
            return None
        if parts.netloc.lower() != "youtu.be" and not parts.path.startswith(
            ("/shorts/", "/live/", "/watch")
        ):
            return None
        if parts.path == "/watch":
            if len(parse_qs(parts.query, keep_blank_values=True).get("v", [])) != 1:
                return None
        elif not re.fullmatch(r"/(?:(?:shorts|live)/)?[A-Za-z0-9_-]{11}", parts.path):
            return None
        return youtube_url(text)
    except ValueError:
        return None


async def _request(client, settings: Settings, bot_id: int, canonical: str):
    from telethon.tl import types

    peer = await client.get_entity("@" + settings.telegram_downloader_bot)
    if (
        not peer.bot
        or peer.id == bot_id
        or (peer.username or "").lower() != settings.telegram_downloader_bot
    ):
        raise MediaError(code="telegram_bot_flow")
    async with client.conversation(
        peer,
        timeout=settings.telegram_response_timeout,
        total_timeout=settings.telegram_response_timeout,
        max_messages=30,
        exclusive=True,
    ) as conversation:
        sent = await conversation.send_message(canonical, link_preview=False)
        for _ in range(20):
            reply = await conversation.get_response()
            if (
                reply.out
                or reply.sender_id != peer.id
                or reply.peer_id != types.PeerUser(peer.id)
                or reply.id <= sent.id
                or reply.reply_to_msg_id not in (None, sent.id)
            ):
                continue
            media = reply.media
            if (
                reply.noforwards
                or reply.fwd_from
                or reply.via_bot_id
                or reply.grouped_id
                or reply.ttl_period
                or getattr(media, "ttl_seconds", None)
                or getattr(media, "spoiler", False)
            ):
                break
            if isinstance(media, types.MessageMediaDocument):
                result = inspect_document(media.document, settings)
                if isinstance(result, str):
                    break
                unthreaded = reply.reply_to_msg_id is None
                try:
                    fields = response_fields(
                        reply,
                        canonical,
                        require_match=unthreaded and settings.telegram_auto_approve,
                    )
                except ValueError:
                    break
                return result, unthreaded, fields
            if (
                reply.reply_markup
                or media
                or re.search(
                    r"payment|paywall|subscribe|credits?|stars|captcha|sign in|blocked|denied|error|failed|limit|/start",
                    reply.raw_text or "",
                    re.IGNORECASE,
                )
            ):
                break
    raise MediaError(code="telegram_bot_flow")


async def _relay(
    transport, settings, bot_id, username, text, date, marker, is_current, original_text=None
):
    from telethon import functions, types, utils

    if original_text is None:
        original_text = text
    original = await _inspect(
        transport,
        settings,
        bot_id,
        username,
        original_text,
        date,
        relay=True,
        preview_url=text,
    )
    if isinstance(original, str):
        raise MediaError(code="telegram_bot_flow")
    peer, original_id, document, title, author = original
    details = preview_fields(author)
    correlation = "preview"
    if not await is_current():
        raise MediaError(code="cancelled")
    if document is None:
        canonical = direct_link(text)
        if canonical is None:
            raise MediaError(code="invalid_url")
        document, unthreaded, fields = await _request(transport.client, settings, bot_id, canonical)
        if details.get("channel") and fields.get("channel") != details["channel"]:
            fields.pop("channel_name", None)
            fields.pop("channel", None)
        details = {**fields, **details}
        correlation = "unthreaded" if unthreaded else "reply"
        if not await is_current():
            raise MediaError(code="cancelled")
    # Explicit InputMediaDocument disallows an implicit file upload or URL fetch.
    await transport.client(
        functions.messages.SendMediaRequest(
            peer=utils.get_input_peer(peer),
            reply_to=types.InputReplyToMessage(reply_to_msg_id=original_id),
            media=types.InputMediaDocument(id=utils.get_input_document(document)),
            message=marker,
        )
    )
    return RelayVideo(document.size, correlation, preview_title(title), details)


async def relay_link(
    settings: Settings,
    bot_id: int,
    username: str,
    text: str,
    date: datetime,
    marker: str,
    is_current,
    original_text: str | None = None,
) -> RelayVideo:
    """Return expected bytes and whether the external result lacked a reply association."""
    if not direct_link(text):
        raise MediaError(code="invalid_url")
    if original_text is None:
        original_text = text
    settings.require_telegram_client()
    if not settings.telegram_session_file.is_file():
        raise MediaError(code="telegram_login")
    try:
        async with asyncio.timeout(min(180, settings.telegram_response_timeout)):
            with _session_lock(settings):
                async with TelethonConnectionMiddleware(_make_client(settings)) as transport:
                    return await transport.call(
                        "conversation",
                        _relay(
                            transport,
                            settings,
                            bot_id,
                            username,
                            text,
                            date,
                            marker,
                            is_current,
                            original_text,
                        ),
                        timeout=None,
                    )
    except TimeoutError:
        raise MediaError(code="timeout") from None
