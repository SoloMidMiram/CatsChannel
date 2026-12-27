"""One automatic link attempt in the owner's private bot conversation."""

from __future__ import annotations

import asyncio
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from aiogram import Bot, F, Router
from aiogram.types import Message

from ..adapters.telegram_links import RelayVideo, direct_link, relay_link
from ..config import Settings
from ..errors import MediaError

MARKER = "CatsChannel private video #"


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
        text = message.text or ""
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
                    self.settings, bot.id, me.username, text, message.date, marker, lease.is_current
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
                if result.correlation == "unthreaded":
                    await message.answer(
                        "The downloader sent a separate video. Check it against your link before approval."
                    )
                return LinkReceipt(received, result, canonical[-11:])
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
