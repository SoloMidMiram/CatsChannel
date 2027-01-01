"""One automatic link attempt in the owner's private bot conversation."""

from __future__ import annotations

import asyncio
import os
import secrets
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from aiogram import Bot, F, Router
from aiogram.types import Message

from ..adapters.shorts_metadata import (
    ListingBlocked,
    ListingUnavailable,
    lookup_configured_video,
    resolve_short,
)
from ..adapters.telegram_link_details import channel_path
from ..adapters.telegram_links import RelayVideo, direct_link, relay_link
from ..config import Settings
from ..errors import MediaError

MARKER = "CatsChannel private video #"


def parse_link_message(text: str) -> tuple[str, str | None] | None:
    """Keep the owner's optional creator hint local to the private bot."""
    video, separator, creator = text.partition("\n")
    if not direct_link(video):
        return None
    if not separator:
        return video, None
    if not creator.isascii() or not creator.isprintable() or len(creator) > 128:
        return None
    if creator.startswith("@"):
        creator = f"https://www.youtube.com/{creator}"
    channel = channel_path(creator)
    if not channel or "?" in creator or "#" in creator:
        return None
    return video, channel


def claim_message(settings: Settings, bot_id: int, message: Message) -> bool:
    """Persist only a high-water mark under the single poller's media gate."""
    stamp = int(message.date.timestamp())
    if not -5 <= datetime.now(UTC).timestamp() - stamp <= 90:
        return False
    path = settings.telegram_session_file.with_suffix(f".{bot_id}.links")
    key = stamp, message.message_id
    try:
        if path.exists():
            previous = tuple(map(int, path.read_text().split()))
            if len(previous) != 2 or key <= previous:
                return False
        with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(f"{stamp} {message.message_id}\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    except (ValueError, OSError):
        return False
    return True


@dataclass(frozen=True)
class LinkReceipt:
    message: Message
    video: RelayVideo
    video_id: str


class PrivateLinkRelay:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.pending: dict[str, asyncio.Future[Message]] = {}

    def install(self, router: Router):
        # Consume stale and duplicate receipts even after disabling the feature.
        @router.message(F.caption.startswith(MARKER))
        async def receive(message: Message):
            future = self.pending.get(message.caption)
            if future is not None and not future.done():
                future.set_result(message)

    async def attempt(
        self, message: Message, bot: Bot, gate: asyncio.Lock, lease
    ) -> LinkReceipt | None:
        parsed = parse_link_message(message.text or "")
        if not parsed:
            return None
        text, creator = parsed
        canonical = direct_link(text)
        if (
            not canonical
            or message.chat.id != self.settings.admin_user_id
            or message.is_automatic_forward
            or message.edit_date
            or message.forward_origin
            or message.via_bot
            or message.has_protected_content
            or message.sender_business_bot
            or message.business_connection_id
            or any(e.type in {"text_link", "text_mention"} for e in message.entities or [])
        ):
            await message.answer("Send one original YouTube video link on its own.")
            return None
        if gate.locked():
            await message.answer("Another media task is running. This link was skipped.")
            return None
        async with gate:
            if not claim_message(self.settings, bot.id, message):
                await message.answer("Skipped an old, repeated or unrecordable link message.")
                return None
            marker = MARKER + secrets.token_hex(12)
            future = self.pending[marker] = asyncio.get_running_loop().create_future()
            try:
                catalog = self.settings.telegram_shorts_catalog
                creators = self.settings.telegram_shorts_creators
                metadata = None
                if creators and not catalog:
                    raise ListingUnavailable
                if catalog:
                    metadata = await resolve_short(catalog, canonical[-11:], creators)
                api_key = self.settings.telegram_shorts_video_api_key.get_secret_value()
                if creators and not metadata and api_key:
                    metadata = await lookup_configured_video(canonical[-11:], creators, api_key)
                if creators and not metadata:
                    await message.answer(
                        "This video was absent from the configured creators’ recent Shorts. Stopped before relay."
                    )
                    return None
                me = await bot.me()
                if not me.username:
                    raise MediaError(code="telegram_bot_flow")
                if not await lease.is_current():
                    return None
                await message.answer(
                    "Checking Telegram. If there’s no video, your account will send the clean link "
                    f"once to @{self.settings.telegram_downloader_bot}."
                )
                result = await relay_link(
                    self.settings,
                    bot.id,
                    me.username,
                    message.text,
                    message.date,
                    marker,
                    lease.is_current,
                )
                received = await asyncio.wait_for(future, timeout=15)
                if (
                    not received.video
                    or received.video.file_size != result.size
                    or received.sender_business_bot
                    or received.business_connection_id
                    or received.has_protected_content
                    or received.forward_origin
                    or received.via_bot
                    or received.edit_date
                    or received.media_group_id
                    or received.chat.id != message.chat.id
                    or not received.reply_to_message
                    or received.reply_to_message.message_id != message.message_id
                ):
                    raise MediaError(code="telegram_bot_flow")
                if result.correlation == "unthreaded" and not self.settings.telegram_auto_approve:
                    await message.answer(
                        "The downloader sent a separate video. Check it against your link before approval."
                    )
                if metadata:
                    result = replace(
                        result,
                        title=metadata.title,
                        details={
                            **result.details,
                            **metadata.counts,
                            "channel": metadata.channel,
                            "channel_name": metadata.channel_name,
                        },
                    )
                elif creator and not result.details.get("channel"):
                    result = replace(result, details={**result.details, "channel": creator})
                return LinkReceipt(received, result, canonical[-11:])
            except ListingBlocked:
                await message.answer(
                    "YouTube blocked the metadata lookup. Refresh is paused. The link stayed private."
                )
            except ListingUnavailable:
                await message.answer(
                    "Could not verify the Shorts listing. Stopped before sending the link."
                )
            except TimeoutError:
                await message.answer(
                    "Telegram did not confirm the video in time. Check this chat before trying again."
                )
            except MediaError as error:
                if error.code == "cancelled":
                    return None
                if error.code == "telegram_bot_flow":
                    await message.answer(
                        "Could not confirm a reusable Telegram video. Stopped after one check."
                    )
                else:
                    raise
            finally:
                self.pending.pop(marker)
        return None
