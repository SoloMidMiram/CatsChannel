"""Authenticated `/post` entry, selection, and pending-intake handlers."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from ...diagnostics import log_failure
from ...errors import MediaError
from ...intake import IntakeError, IntakePlacement, SubmissionIntakeService
from ...link_caption import display_text
from ...media import youtube_url
from ...persistence import TelegramMessageRef
from ...services.media_service import MediaService
from ...submissions import ValidatedTelegramMedia, local_media_from_library_item
from ..auto_links import LinkReceipt, PrivateLinkRelay, parse_link_message
from ..context import BotOperation
from ..entry import EntryContractError, ReplyTarget, ReplyTargetResolver, parse_reply_payload
from ..errors import answer_error_safely, diagnostic_error
from ..flow import (
    FlowLease,
    PrivateEntryContext,
    PrivateEntryStates,
    PrivateFlowCoordinator,
    read_private_entry,
)
from ..telegram_media import TelegramHostedMediaAdapter, TelegramMediaAdapter

POST_PROMPT = "Send one Telegram video or YouTube URL. Use /cancel to clear this entry."
ENTRY_RESOLUTION_SECONDS = 30


async def pending_acknowledgement(
    message,
    submission_id,
    review_service,
    *,
    routing_note: str | None = None,
    automatic_actor_id=None,
):
    text = f"Accepted as pending submission {submission_id}."
    if review_service is not None:
        try:
            review = await review_service.enqueue(
                submission_id, automatic_actor_id=automatic_actor_id
            )
            if review.decision_action == "auto_approve":
                text = (
                    "Automatically approved and published."
                    if review.decision_state == "approved"
                    else "Automatic publication needs attention. Check delivery before resending."
                )
            elif review.delivery_state == "confirmed":
                text += " Sent for review."
            else:
                text += " Review delivery needs attention; your submission is saved."
        except Exception as error:  # noqa: BLE001 - committed intake survives review failure
            log_failure(
                logging.getLogger("cats_channel"),
                "review_queue_failure",
                diagnostic_error(error, code="review_unavailable", phase="review_enqueue"),
                operation="review_enqueue",
            )
            text += " Review delivery needs attention; your submission is saved."
    if routing_note:
        text += "\n" + routing_note
    await message.answer(text)


def _source_keyboard(options) -> InlineKeyboardMarkup | None:
    if not options:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{option.display_name[:40]} ({option.provider})",
                    callback_data=f"postsrc:{option.thread_id}",
                )
            ]
            for option in options
        ]
    )


def _placement(context: PrivateEntryContext) -> IntakePlacement:
    if context.parent_post_id is not None and context.thread_id is not None:
        return IntakePlacement("interactive_reply", context.thread_id, context.parent_post_id)
    return IntakePlacement.normal(context.thread_id)


async def _telegram_placement(
    message: Message,
    context: PrivateEntryContext,
    resolver: ReplyTargetResolver,
    *,
    automatic: bool,
) -> IntakePlacement:
    if context.parent_post_id is not None:
        return _placement(context)
    parent = message.reply_to_message
    if parent and parent.video:
        if parent.chat.id != message.chat.id:
            raise EntryContractError()
        target = await resolver.resolve_message(
            TelegramMessageRef(message.chat.id, parent.message_id), actor_id=message.from_user.id
        )
        if not isinstance(target, ReplyTarget):
            raise EntryContractError()
        return IntakePlacement.interactive(target)
    if automatic and context.thread_id is None:
        return IntakePlacement.telegram()
    return _placement(context)


def create_post_router(
    *, auto_links: PrivateLinkRelay | None = None, public: bool = False
) -> Router:
    router = Router(name="post_intake")

    @router.message(CommandStart(deep_link=True))
    async def exact_reply_entry(
        message: Message,
        command: CommandObject,
        flow_lease: FlowLease,
        reply_target_resolver: ReplyTargetResolver,
        logger: logging.Logger,
        bot_operation: BotOperation,
    ) -> None:
        try:
            token = parse_reply_payload(command.args or "")
            await flow_lease.begin_entry()
            async with asyncio.timeout(ENTRY_RESOLUTION_SECONDS):
                target = await reply_target_resolver.resolve(token, actor_id=message.from_user.id)
            if target is None:
                raise EntryContractError()
            if not isinstance(target, ReplyTarget):
                raise TypeError("Reply resolver returned an invalid target contract")
            selected = await flow_lease.select(
                PrivateEntryContext(thread_id=target.thread_id, parent_post_id=target.post_id),
                lambda: message.answer(
                    "Send one Telegram video for review. Use /cancel to clear this entry."
                    if public
                    else POST_PROMPT
                ),
            )
            if not selected:
                bot_operation.outcome = "superseded"
        except (EntryContractError, TimeoutError):
            bot_operation.fail("reply_entry_invalid")
            await answer_error_safely(
                message,
                code="reply_entry_invalid",
                logger=logger,
                operation=bot_operation,
                event="bot_error_notification_failure",
            )
        finally:
            await flow_lease.finish_entry()

    if public:

        @router.message(CommandStart(deep_link=False))
        @router.message(Command("help"))
        async def public_help(message: Message) -> None:
            await message.answer(
                "Open a post's Reply with a cat button to send a video for review."
            )

        @router.message(Command("cancel"))
        async def public_cancel(message: Message) -> None:
            await message.answer("Cancelled.")

    @router.message(Command("post", "submit"))
    async def post_message(
        message: Message,
        flow_lease: FlowLease,
        intake_service: SubmissionIntakeService | None,
    ) -> None:
        if intake_service is None:
            raise IntakeError("intake_unavailable")
        options = await intake_service.list_source_options()
        await flow_lease.select(
            PrivateEntryContext(),
            lambda: message.answer(POST_PROMPT, reply_markup=_source_keyboard(options)),
        )

    @router.callback_query(F.data.startswith("postsrc:"))
    async def select_post_source(
        query: CallbackQuery,
        state: FSMContext,
        flow_coordinator: PrivateFlowCoordinator,
        intake_service: SubmissionIntakeService | None,
        bot_operation: BotOperation,
    ) -> None:
        bot_operation.operation = "post_source_select"
        if intake_service is None or query.message is None:
            raise IntakeError("intake_unavailable")
        thread_id = (query.data or "").removeprefix("postsrc:")
        async with flow_coordinator.continue_current(state) as lease:
            current = await read_private_entry(state)
            if current is None or current.parent_post_id is not None:
                raise IntakeError("intake_superseded")
            options = await intake_service.list_source_options()
            if thread_id not in {option.thread_id for option in options}:
                raise IntakeError("intake_conflict")
            selected = await lease.select(
                PrivateEntryContext(thread_id=thread_id),
                lambda: query.answer("Source selected."),
                invalidate_previous=True,
            )
            if not selected:
                raise IntakeError("intake_superseded")

    @router.message(F.video)
    async def intake_telegram_video(
        message: Message,
        bot: Bot,
        state: FSMContext,
        flow_coordinator: PrivateFlowCoordinator,
        intake_service: SubmissionIntakeService | None,
        telegram_media_adapter: TelegramMediaAdapter,
        reply_target_resolver: ReplyTargetResolver,
        bot_operation: BotOperation,
        review_service=None,
        video_lease: FlowLease | None = None,
    ) -> None:
        bot_operation.operation = "post_intake"
        if intake_service is None or message.video is None or message.from_user is None:
            raise IntakeError("intake_unavailable")
        async with flow_coordinator.continue_current(state, captured=video_lease) as lease:
            bot_operation.outcome = "deferred"
            automatic = auto_links is not None and auto_links.settings.telegram_auto_review
            context = await lease.admit_video(allow_automatic=automatic)
            if context is None:
                bot_operation.outcome = "rejected"
                await message.answer(
                    "Video not accepted: reply entry is unavailable, expired or replaced. Use the reply link again."
                )
                return
            try:
                placement = await _telegram_placement(
                    message, context, reply_target_resolver, automatic=automatic
                )
            except EntryContractError:
                bot_operation.outcome = "rejected"
                await message.answer(
                    "Reply target unavailable. Reply to an approved video or send the video separately."
                )
                return
            await intake_service.require_compatible_provider(placement, "telegram")
            if automatic and review_service is None:
                raise IntakeError("intake_unavailable")
            await submit_video(
                message,
                bot,
                lease,
                placement,
                intake_service,
                telegram_media_adapter,
                bot_operation,
                review_service,
            )

    async def submit_video(
        message: Message,
        bot: Bot,
        lease: FlowLease,
        placement: IntakePlacement,
        intake_service: SubmissionIntakeService,
        telegram_media_adapter: TelegramMediaAdapter,
        bot_operation: BotOperation,
        review_service,
        receipt: LinkReceipt | None = None,
    ):
        if not message.video or not message.from_user:
            raise IntakeError("intake_unavailable")

        async def acquire():
            media = await telegram_media_adapter.acquire(bot, message.video, reference)
            if receipt is None:
                sender = display_text(message.from_user.full_name, limit=80)
                if sender and isinstance(media, ValidatedTelegramMedia):
                    return replace(
                        media, provenance={**media.provenance, "sender_display_name": sender}
                    )
                return media
            return replace(
                media,
                metadata=replace(media.metadata, title=receipt.video.title),
                provenance={
                    **media.provenance,
                    "requested_video": {
                        "video_id": receipt.video_id,
                        "correlation": receipt.video.correlation,
                        **receipt.video.details,
                    },
                },
            )

        if not await lease.is_current():
            raise IntakeError("intake_superseded")
        reference = TelegramMessageRef(message.chat.id, message.message_id)
        result = await intake_service.process(
            actor_id=message.from_user.id,
            inbound_reference=reference,
            placement=placement,
            acquire=acquire,
            continue_if=lease.is_current,
            commit_guard=lease.commit_guard,
        )
        await lease.clear()
        bot_operation.outcome = f"pending_{result.disposition}"
        bot_operation.disposition = result.disposition
        bot_operation.placement_mode = result.mode
        note = None
        if placement.automatic_telegram:
            if receipt is None:
                note = "Grouped with your Telegram uploads."
            elif receipt.video.details.get("channel"):
                note = "Grouped by YouTube channel."
            else:
                note = "No channel ID or handle was available. This clip starts a new thread."
        await pending_acknowledgement(
            message,
            result.submission_id,
            review_service,
            routing_note=note,
            automatic_actor_id=(
                message.from_user.id
                if placement.automatic_telegram and result.disposition == "created"
                else None
            ),
        )

    if auto_links is not None:

        @router.message(
            F.text, ~F.text.startswith("/"), lambda m: bool(parse_link_message(m.text or ""))
        )
        async def automatic_link(
            message: Message,
            bot: Bot,
            state: FSMContext,
            flow_coordinator: PrivateFlowCoordinator,
            intake_service: SubmissionIntakeService | None,
            media_gate: asyncio.Lock,
            reply_target_resolver: ReplyTargetResolver,
            bot_operation: BotOperation,
            review_service=None,
            video_lease: FlowLease | None = None,
        ) -> None:
            bot_operation.operation = "telegram_link"
            async with flow_coordinator.continue_current(state, captured=video_lease) as lease:
                context = await lease.admit_video(allow_automatic=True)
                if context is None:
                    bot_operation.outcome = "superseded"
                    await message.answer("This entry was replaced or is already handling a video.")
                    return
                automatic = auto_links.settings.telegram_auto_review
                if automatic and (review_service is None or intake_service is None):
                    await message.answer("Private review is unavailable. Link processing stopped.")
                    return
                try:
                    placement = await _telegram_placement(
                        message, context, reply_target_resolver, automatic=automatic
                    )
                except EntryContractError:
                    bot_operation.outcome = "rejected"
                    await message.answer(
                        "Reply target unavailable. Reply to an approved video or send the link separately."
                    )
                    return
                if placement.thread_id is None and not automatic:
                    placement = None
                if placement is not None:
                    if intake_service is None:
                        raise IntakeError("intake_unavailable")
                    await intake_service.require_compatible_provider(placement, "telegram")
                receipt = await auto_links.attempt(message, bot, media_gate, lease)
                if receipt is None or not await lease.is_current():
                    bot_operation.outcome = "no_receipt"
                    return
                if placement is None:
                    bot_operation.outcome = "private_receipt"
                    await message.answer(
                        "Video received privately. To submit it, use /post, select a Telegram source and resend the video."
                    )
                    return
                await submit_video(
                    receipt.message,
                    bot,
                    lease,
                    placement,
                    intake_service,
                    TelegramHostedMediaAdapter(auto_links.settings),
                    bot_operation,
                    review_service,
                    receipt,
                )

        @router.message(PrivateEntryStates.reply_entry, F.text, ~F.text.startswith("/"))
        async def invalid_link(message: Message):
            await message.answer("Send a single direct YouTube video link or Telegram video.")

        # Invalid or forwarded input must never fall through to direct acquisition.
        return router

    @router.message(PrivateEntryStates.reply_entry, F.text, ~F.text.startswith("/"))
    async def intake_youtube_url(
        message: Message,
        state: FSMContext,
        flow_coordinator: PrivateFlowCoordinator,
        intake_service: SubmissionIntakeService | None,
        media_service: MediaService,
        bot_operation: BotOperation,
        review_service=None,
    ) -> None:
        bot_operation.operation = "post_intake"
        if intake_service is None or message.from_user is None:
            raise IntakeError("intake_unavailable")
        async with flow_coordinator.continue_current(state) as lease:
            context = await read_private_entry(state)
            if context is None:
                raise IntakeError("intake_superseded")
            try:
                url = youtube_url((message.text or "").strip())
            except ValueError as error:
                raise MediaError(code="invalid_url") from error
            placement = _placement(context)
            reference = TelegramMessageRef(message.chat.id, message.message_id)

            async def acquire():
                media = local_media_from_library_item(await media_service.acquire_async(url))
                await intake_service.require_compatible_provider(placement, media.source_provider)
                return media

            result = await intake_service.process(
                actor_id=message.from_user.id,
                inbound_reference=reference,
                placement=placement,
                acquire=acquire,
                continue_if=lease.is_current,
                commit_guard=lease.commit_guard,
            )
            await lease.clear()
        bot_operation.outcome = f"pending_{result.disposition}"
        bot_operation.disposition = result.disposition
        bot_operation.placement_mode = result.mode
        await pending_acknowledgement(message, result.submission_id, review_service)

    return router
