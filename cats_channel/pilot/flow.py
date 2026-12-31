"""Offline adapters exercising the existing authenticated review and publication boundaries."""

import re
import time
from dataclasses import replace
from html import unescape
from types import SimpleNamespace

from aiogram.enums import ParseMode
from aiogram.types import Video

from ..adapters.aiogram_publisher import AiogramPublisher
from ..bot.telegram_media import TelegramHostedMediaAdapter
from ..intake import IntakePlacement, SubmissionIntakeService
from ..link_caption import display_text
from ..persistence import TelegramMessageRef
from ..publication.service import PublicationService
from ..reply_chains.service import ReplyChainService
from ..review.service import ReviewService
from ..submissions import LibraryManifestSourceResolver

# Synthetic coordinates only. Nothing here accepts a token, session or target from settings.
REVIEW = -1000000000001
TARGET = -1000000000002
OWNER = 42
LIMITS = SimpleNamespace(
    max_download_mb=20, max_duration_seconds=60, review_isolation_mode="separate"
)


def caption_check(caption, video_id, creator, title):
    """Match only the two expected anchors; no hashtags inside either label."""
    if not caption:
        raise ValueError("empty_caption")
    anchors = re.findall(r'<a href="([^"]+)">([^<>]*)</a>', caption)
    if [url for url, _ in anchors] != [
        "https://www.youtube.com/watch?v=" + video_id,
        "https://www.youtube.com/channel/" + creator + "/shorts",
    ] or any("#" in unescape(label) for _, label in anchors):
        raise ValueError("invalid_caption_links")
    tags = re.findall(r"(?<!\S)#\w+", caption)
    expected = re.findall(r"#\w+", display_text(title))
    if tags != expected:
        raise ValueError("fixture_hashtags_missing")
    return {"anchors": 2, "hashtags": len(tags)}


class FixtureTelegram:
    """Only records simulated Telegram calls. No network-capable client or file access."""

    id = 123456

    def __init__(self, guard, parent, candidate):
        self.guard = guard
        self.parent = parent
        self.candidate = candidate
        self.receipt = None
        self.card = None

    async def get_me(self):
        return SimpleNamespace(username="fixture_bot")

    async def edit_message_reply_markup(self, **kwargs):
        self.guard()

    async def send_video(
        self, destination, payload, *, caption, reply_parameters, parse_mode, **kwargs
    ):
        self.guard()
        clip = self.candidate
        if payload != "reference-" + clip["video_id"] or parse_mode != ParseMode.HTML:
            raise ValueError("invalid_reference")
        check = caption_check(caption, clip["video_id"], clip["channel_id"], clip["title"])
        parent = reply_parameters.message_id if reply_parameters else None
        if destination == REVIEW:
            if self.card or parent or not kwargs.get("reply_markup"):
                raise ValueError("invalid_review")
            self.card = clip["slot"] + 1
            mid = self.card
        elif destination == TARGET:
            if (
                self.receipt
                or not self.card
                or parent != self.parent
                or (reply_parameters and reply_parameters.allow_sending_without_reply is not False)
            ):
                raise ValueError("invalid_parent_or_duplicate")
            mid = 1000 + clip["slot"]
            self.receipt = {"message": mid, "parent": parent, "caption": check}
        else:
            raise ValueError("invalid_destination")
        return SimpleNamespace(message_id=mid, chat=SimpleNamespace(id=destination))


async def exercise(db, clip, guard, parent, reserve, *, lost_ack=False):
    """The synthetic reviewer must approve the exact card before a simulated dispatch."""
    bot = FixtureTelegram(guard, parent, clip)
    unit = db.unit_of_work
    chains = ReplyChainService(unit, destination_chat_id=TARGET)
    intake = SubmissionIntakeService(unit, LibraryManifestSourceResolver(), reply_chains=chains)
    publisher = PublicationService(
        unit,
        reply_chains=chains,
        transport=AiogramPublisher(bot, LIMITS, destination_chat_id=TARGET),
        destination_chat_id=TARGET,
    )
    reviews = ReviewService(
        unit,
        transport=AiogramPublisher(bot, LIMITS, destination_chat_id=REVIEW),
        publication_service=publisher,
        review_chat_id=REVIEW,
        destination_chat_id=TARGET,
        admin_user_id=OWNER,
    )
    ref = TelegramMessageRef(OWNER, clip["slot"] + 1)

    async def acquire():
        guard()
        video = Video(
            file_id="reference-" + clip["video_id"],
            file_unique_id=clip["media_key"],
            width=360,
            height=640,
            duration=clip["duration"],
            file_size=clip["bytes"],
        )
        hosted = await TelegramHostedMediaAdapter(LIMITS).acquire(bot, video, ref)
        return replace(
            hosted,
            metadata=replace(hosted.metadata, title=clip["title"]),
            provenance={
                **hosted.provenance,
                "requested_video": {
                    "video_id": clip["video_id"],
                    "correlation": "reply",
                    "channel": "channel/" + clip["channel_id"],
                    "channel_name": clip["creator"],
                    "views": clip["views"],
                    "likes": clip["likes"],
                    "comments": clip["comments"],
                },
            },
        )

    start = time.monotonic()
    result = await intake.process(
        actor_id=OWNER, inbound_reference=ref, placement=IntakePlacement.telegram(), acquire=acquire
    )
    guard()
    intake_end = time.monotonic()
    item = await reviews.enqueue(result.submission_id)
    if not bot.card or item.message_id != bot.card or item.decision_state != "pending":
        raise RuntimeError("review_unconfirmed")
    review_end = time.monotonic()
    reserve()
    if lost_ack:
        original = bot.send_video

        async def ambiguous(*args, **kwargs):
            await original(*args, **kwargs)
            raise TimeoutError

        bot.send_video = ambiguous
    decision = await reviews.approve(
        item.id, item.version, actor_id=OWNER, chat_id=REVIEW, message_id=bot.card
    )
    if decision.decision_state != "approved" or not bot.receipt:
        raise RuntimeError("unknown_delivery")
    return {
        "stage_ms": {
            "reference_intake": (intake_end - start) * 1000,
            "review": (review_end - intake_end) * 1000,
            "approval_and_send": (time.monotonic() - review_end) * 1000,
        },
        "review_card": bot.card,
        "simulated_admin_decision": "approved",
        **bot.receipt,
    }
