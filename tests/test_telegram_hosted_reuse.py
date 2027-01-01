"""Hosted media uses Telegram references, never download or decoding."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram.types import Video
from test_reply_chains import chain_database as _chain_database

from cats_channel.adapters.aiogram_publisher import AiogramPublisher
from cats_channel.bot.telegram_media import TelegramHostedMediaAdapter
from cats_channel.config import Settings
from cats_channel.errors import MediaError
from cats_channel.persistence import TelegramMessageRef
from cats_channel.publication.errors import DeliveryRejected

chain_database = _chain_database


def incoming(**changes):
    return Video(
        **{
            "file_id": "received-by-bot",
            "file_unique_id": "stable",
            "width": 640,
            "height": 360,
            "duration": 30,
            "file_size": 30_000_000,
        }
        | changes
    )


def bot():
    return SimpleNamespace(
        id=123,
        get_file=AsyncMock(side_effect=AssertionError("getFile forbidden")),
        download=AsyncMock(side_effect=AssertionError("download forbidden")),
        send_video=AsyncMock(
            return_value=SimpleNamespace(chat=SimpleNamespace(id=-100123), message_id=10)
        ),
    )


async def test_above_download_limit_is_admitted_without_byte_inspection():
    client = bot()
    decoder = Mock(side_effect=AssertionError("decode forbidden"))
    media = await TelegramHostedMediaAdapter(Settings(_env_file=None), validator=decoder).acquire(
        client, incoming(), TelegramMessageRef(42, 1)
    )
    evidence = media.validation.to_record()
    assert evidence["validator"] == "telegram_metadata"
    assert evidence["full_decode"] is False and evidence["sha256"] is None
    assert evidence["bot_id"] == client.id and evidence["size_bytes"] == 30_000_000
    assert "video_stream_count" not in evidence
    client.get_file.assert_not_awaited()
    client.download.assert_not_awaited()
    decoder.assert_not_called()
    submission = SimpleNamespace(
        status="validated",
        validation_evidence=evidence,
        media_origin="telegram_native",
        source_provider="telegram",
        source_media_id="stable",
        provenance={
            "media": media.provenance,
            "telegram": {"file_id": media.file_id, "file_unique_id": media.file_unique_id},
        },
    )
    publisher = AiogramPublisher(client, Settings(_env_file=None), destination_chat_id=-100123)
    parent = TelegramMessageRef(-100123, 7)
    await publisher.send(submission, parent=parent)
    args = client.send_video.await_args
    assert args.args[1] == "received-by-bot"
    assert args.kwargs["reply_parameters"].message_id == 7
    assert args.kwargs["reply_parameters"].allow_sending_without_reply is False
    client.get_file.assert_not_awaited()
    submission.validation_evidence = {**evidence, "bot_id": 999}
    with pytest.raises(DeliveryRejected):
        await publisher.send(submission, parent=parent)
    client.send_video.assert_awaited_once()


@pytest.mark.parametrize(
    "changes",
    [
        {"file_size": None},
        {"file_size": 0},
        {"file_size": 50_000_000},
        {"duration": 0},
        {"duration": 301},
        {"width": 0},
        {"height": 0},
    ],
)
async def test_metadata_policy_rejects_without_network(changes):
    client = bot()
    with pytest.raises(MediaError):
        await TelegramHostedMediaAdapter(Settings(_env_file=None)).acquire(
            client, incoming(**changes), TelegramMessageRef(42, 1)
        )
    client.get_file.assert_not_awaited()
    client.download.assert_not_awaited()


def no_download_session():
    from aiogram.methods import GetFile, SendMessage, SendVideo
    from test_aiogram_publisher import PublishingSession

    class NoDownloadSession(PublishingSession):
        next_id = 0

        async def make_request(self, bot, method, timeout=None):
            assert not isinstance(method, GetFile)
            result = await super().make_request(bot, method, timeout)
            if isinstance(method, (SendVideo, SendMessage)):
                self.next_id += 1
                if isinstance(method, SendVideo):
                    self.last_video_id = self.next_id
                return result.model_copy(
                    update={
                        "message_id": self.next_id,
                        "chat": result.chat.model_copy(update={"id": int(method.chat_id)}),
                    }
                )
            return result

        async def stream_content(self, *args, **kwargs):
            raise AssertionError("Download forbidden")
            yield b""

    return NoDownloadSession()


async def test_dispatcher_persists_metadata_then_real_approval_publishes_once(chain_database):
    from aiogram import Bot
    from aiogram.methods import SendVideo
    from test_bot_submission_intake import message_update
    from test_publication import DESTINATION, pending, publisher

    from cats_channel.bot.application import create_bot_application

    db = chain_database
    root_service = publisher(db)
    submission, _intent = await pending(db, root_service)
    root = await root_service.approve_pilot(submission.id)
    session = no_download_session()
    client = Bot("123456:TEST_TOKEN", session=session)
    config = Settings(
        _env_file=None,
        bot_token="123456:TEST_TOKEN",
        admin_user_id=42,
        channel_id=str(DESTINATION),
        review_channel_id=-100456,
    )
    app = create_bot_application(config, bot=client, persistence_unit_of_work=db.unit_of_work)
    try:
        await app.dispatcher.feed_update(
            client, message_update(text=f"/start catreply_{root_service.transport.markup[0][1]}")
        )
        await app.dispatcher.feed_update(client, message_update(update_id=2, video=incoming()))
        async with db.unit_of_work() as uow:
            projection = await uow.projections.get_by_reference(TelegramMessageRef(42, 2))
            accepted = await uow.submissions.get(projection.submission_id)
            review = await uow.reviews.for_submission(accepted.id, -100456)
        assert accepted.validation_evidence["full_decode"] is False
        assert accepted.validation_evidence["sha256"] is None
        assert review.delivery_state == "confirmed" and review.decision_state == "pending"
        service = app.dispatcher.workflow_data["review_service"]
        result = await service.approve(
            review.id, review.version, actor_id=42, chat_id=-100456, message_id=review.message_id
        )
        assert result.decision_state == "approved"
        await service.approve(
            review.id, review.version, actor_id=42, chat_id=-100456, message_id=review.message_id
        )
        sends = [m for m in session.methods if isinstance(m, SendVideo)]
        assert len(sends) == 2
        assert "metadata only" in sends[0].caption
        assert "Admin" in sends[0].caption
        assert sends[1].caption == "🎥 Admin"
        assert "youtube.com" not in sends[1].caption
        assert sends[1].parse_mode == "HTML"
        async with db.unit_of_work() as uow:
            thread = await uow.threads.get(accepted.thread_id)
            assert thread.tail_post_id == root.post_id
        assert sends[-1].reply_parameters.message_id == 1
        assert all(m.video == "received-by-bot" for m in sends)
    finally:
        await client.session.close()


@pytest.mark.parametrize(
    "damage", ["local", "digest", "decode", "bot", "size", "duration", "missing_bot"]
)
async def test_metadata_evidence_cannot_bypass_publisher_policy(damage):
    client = bot()
    media = await TelegramHostedMediaAdapter(Settings(_env_file=None)).acquire(
        client, incoming(), TelegramMessageRef(42, 1)
    )
    evidence = media.validation.to_record()
    origin = "telegram_native"
    if damage == "local":
        origin = "local_library"
    if damage == "digest":
        evidence["sha256"] = "a" * 64
    if damage == "decode":
        evidence["full_decode"] = True
    if damage == "bot":
        evidence["bot_id"] = 999
    if damage == "size":
        evidence["size_bytes"] = 50_000_000
    if damage == "duration":
        evidence["duration_seconds"] = 301
    if damage == "missing_bot":
        del evidence["bot_id"]
    submission = SimpleNamespace(
        status="validated",
        validation_evidence=evidence,
        media_origin=origin,
        source_provider="telegram",
        source_media_id="stable",
        provenance={
            "media": {"adapter": "telegram_native"},
            "telegram": {"file_id": "received-by-bot", "file_unique_id": "stable"},
        },
    )
    with pytest.raises(DeliveryRejected):
        await AiogramPublisher(client, Settings(_env_file=None), destination_chat_id=-100123).send(
            submission, parent=None
        )
    client.send_video.assert_not_awaited()
    client.get_file.assert_not_awaited()


@pytest.mark.parametrize("configured", [True, False])
async def test_bare_link_pending_review_with_metadata(
    chain_database, monkeypatch, tmp_path, configured
):
    from aiogram import Bot
    from aiogram.methods import SendVideo
    from test_bot_submission_intake import message_update
    from test_publication import DESTINATION

    from cats_channel.adapters.telegram_links import RelayVideo
    from cats_channel.bot.application import create_bot_application
    from cats_channel.persistence import SourceIdentity

    db = chain_database
    async with db.unit_of_work() as uow:
        await uow.threads.get_or_create(SourceIdentity("telegram", "wrong-source", "Owner uploads"))
        if configured:
            owner = await uow.threads.get_or_create(
                SourceIdentity("telegram", "owner-uploads", "Owner uploads")
            )
    session = no_download_session()
    client = Bot("123456:TEST_TOKEN", session=session)
    cfg = Settings(
        _env_file=None,
        bot_token="123456:TEST_TOKEN",
        admin_user_id=42,
        channel_id=str(DESTINATION),
        review_channel_id=-100456 if configured else None,
        telegram_auto_links=True,
        telegram_auto_review=True,
        telethon_session=tmp_path / "session",
    )
    app = create_bot_application(cfg, bot=client, persistence_unit_of_work=db.unit_of_work)
    original = message_update(text="https://youtube.com/shorts/abcdefghijk?si=discard")

    async def relay(_cfg, _bot, _name, _text, _date, marker, current):
        assert await current()
        receipt = message_update(update_id=2, caption=marker, video=incoming())
        receipt = receipt.model_copy(
            update={
                "message": receipt.message.model_copy(update={"reply_to_message": original.message})
            }
        )
        await app.dispatcher.feed_update(client, receipt)
        await app.dispatcher.feed_update(client, receipt)
        return RelayVideo(
            30_000_000,
            "unthreaded",
            "Cat on a fence",
            {
                "channel": "@catsdemo",
                "channel_name": "Cats & friends",
                "likes": 1250,
                "views": 80200,
                "comments": 0,
            },
        )

    attempt = AsyncMock(side_effect=relay)
    monkeypatch.setattr("cats_channel.bot.auto_links.relay_link", attempt)
    try:
        await app.dispatcher.feed_update(client, original)
        await app.dispatcher.feed_update(client, original)
        sends = [m for m in session.methods if isinstance(m, SendVideo)]
        if not configured:
            attempt.assert_not_called()
            assert not sends
            return
        attempt.assert_awaited_once()
        assert len(sends) == 1 and sends[0].chat_id == -100456
        assert sends[0].video == "received-by-bot"
        caption = sends[0].caption
        assert "Cat on a fence" in caption and "640×360" in caption and "0:30" in caption
        assert "28.6 MiB" in caption and "https://www.youtube.com/watch?v=abcdefghijk" in caption
        assert "discard" not in caption and "Verify" in caption
        assert sends[0].reply_markup.inline_keyboard[0][0].text == "Approve"
        async with db.unit_of_work() as uow:
            projection = await uow.projections.get_by_reference(TelegramMessageRef(42, 2))
            submission = await uow.submissions.get(projection.submission_id)
            review = await uow.reviews.for_submission(submission.id, -100456)
            assert (
                submission.thread_id != owner.id
                and submission.media_metadata["title"] == "Cat on a fence"
            )
            thread = await uow.threads.get(submission.thread_id)
            assert (
                thread.source.provider == "telegram"
                and thread.source.channel_id == "auto:youtube:@catsdemo"
            )
            assert submission.provenance["media"]["requested_video"]["video_id"] == "abcdefghijk"
            assert review.decision_state == "pending" and review.delivery_state == "confirmed"
            assert await uow.threads.get_post_for_submission(submission.id) is None
        service = app.dispatcher.workflow_data["review_service"]
        await service.approve(
            review.id, review.version, actor_id=42, chat_id=-100456, message_id=review.message_id
        )
        sends = [m for m in session.methods if isinstance(m, SendVideo)]
        assert len(sends) == 2 and sends[1].chat_id == DESTINATION
        assert sends[1].video == sends[0].video
        assert (
            'href="https://www.youtube.com/watch?v=abcdefghijk">Cat on a fence</a>'
            in sends[1].caption
        )
        assert (
            'href="https://www.youtube.com/@catsdemo/shorts">Cats &amp; friends</a>'
            in sends[1].caption
        )
        assert "❤️ 1.2K  ·  👁 80.2K  ·  💬 0" in sends[1].caption
        assert "0:30" not in sends[1].caption
        assert sends[0].parse_mode == sends[1].parse_mode == "HTML"
        assert "Requested link" not in sends[1].caption and "Pending review" not in sends[1].caption
    finally:
        await client.session.close()


@pytest.mark.parametrize("decision", ["approve", "reject", "automatic", "excluded", "separate"])
async def test_shared_private_pilot_only_sends_video_after_approval(
    chain_database, tmp_path, decision
):
    from datetime import UTC, datetime

    from aiogram import Bot
    from aiogram.methods import EditMessageText, SendMessage, SendVideo
    from aiogram.types import CallbackQuery, Chat, Message, Update, User
    from test_bot_submission_intake import message_update
    from test_publication import DESTINATION

    from cats_channel.bot.application import create_bot_application

    session = no_download_session()
    client = Bot("123456:TEST_TOKEN", session=session)
    cfg = Settings(
        _env_file=None,
        bot_token="123456:TEST_TOKEN",
        admin_user_id=42,
        channel_id=str(DESTINATION),
        review_channel_id=-100456 if decision == "separate" else DESTINATION,
        review_isolation_mode="separate" if decision == "separate" else "private_pilot",
        pilot_publication_scope="pilot:hosted-tests",
        pilot_publication_capacity=20,
        telegram_auto_approve=decision in {"automatic", "excluded", "separate"},
        telegram_auto_approve_ids=[99] if decision == "excluded" else [],
        telegram_auto_links=True,
        telegram_auto_review=True,
        telethon_session=tmp_path / "session",
    )
    app = create_bot_application(
        cfg, bot=client, persistence_unit_of_work=chain_database.unit_of_work
    )
    try:
        await app.dispatcher.feed_update(client, message_update(update_id=1, video=incoming()))
        cards = [
            m for m in session.methods if isinstance(m, SendMessage) and m.chat_id == DESTINATION
        ]
        if decision == "separate":
            previews = [m for m in session.methods if isinstance(m, SendVideo)]
            assert len(previews) == 1 and previews[0].chat_id == cfg.review_channel_id
            assert previews[0].reply_markup and not cards
            return
        async with chain_database.unit_of_work() as uow:
            ref = await uow.projections.get_by_reference(TelegramMessageRef(42, 1))
            review = await uow.reviews.for_submission(ref.submission_id, DESTINATION)
        if decision == "automatic":
            assert not cards and review.message_id is None
            assert review.decision_state == "approved" and review.publication_id
            assert review.decision_action == "auto_approve" and review.reviewer_id == 42
            assert review.reviewed_at
            service = app.dispatcher.workflow_data["review_service"]
            await service.enqueue(ref.submission_id, automatic_actor_id=42)
            await service.enqueue(ref.submission_id)
            assert len([m for m in session.methods if isinstance(m, SendVideo)]) == 1
            assert not any(
                isinstance(m, SendMessage) and m.chat_id == DESTINATION for m in session.methods
            )
            return
        assert len(cards) == 1 and cards[0].link_preview_options.is_disabled
        assert not any(isinstance(m, SendVideo) for m in session.methods)
        if decision == "excluded":
            assert review.decision_state == "pending"
            # A change in the owner's eligibility must leave an existing card alone.
            service = app.dispatcher.workflow_data["review_service"]
            service.auto_approve_ids = frozenset({42})
            saved = await service.enqueue(ref.submission_id, automatic_actor_id=42)
            assert saved == review
            assert not any(isinstance(m, SendVideo) for m in session.methods)
            return
        buttons = cards[0].reply_markup.inline_keyboard[0]
        action = buttons[0 if decision == "approve" else 1]
        for number in (2, 3):
            update = Update(
                update_id=number,
                callback_query=CallbackQuery(
                    id=str(number),
                    from_user=User(id=42, is_bot=False, first_name="Owner"),
                    chat_instance="pilot",
                    data=action.callback_data,
                    message=Message(
                        message_id=review.message_id,
                        date=datetime.now(UTC),
                        chat=Chat(id=DESTINATION, type="channel"),
                        text=cards[0].text,
                    ),
                ),
            )
            await app.dispatcher.feed_update(client, update)
        videos = [m for m in session.methods if isinstance(m, SendVideo)]
        assert len(videos) == (1 if decision == "approve" else 0)
        edits = [m for m in session.methods if isinstance(m, EditMessageText)]
        assert edits and all(
            m.message_id == review.message_id and not m.reply_markup for m in edits
        )
        assert edits[0].text.startswith("Approved" if decision == "approve" else "Rejected")
    finally:
        await client.session.close()


@pytest.mark.parametrize("auto_approve", [False, True])
async def test_auto_chains_through_review_and_publication(
    chain_database, monkeypatch, tmp_path, auto_approve
):
    """Exercise real dispatcher, database, review, post graph and Telegram reply parameters."""
    from aiogram import Bot
    from aiogram.methods import SendVideo
    from test_bot_submission_intake import message_update
    from test_publication import DESTINATION

    from cats_channel.adapters.telegram_links import RelayVideo
    from cats_channel.bot.application import create_bot_application

    db = chain_database
    session = no_download_session()
    client = Bot("123456:TEST_TOKEN", session=session)
    cfg = Settings(
        _env_file=None,
        bot_token="123456:TEST_TOKEN",
        admin_user_id=42,
        channel_id=str(DESTINATION),
        review_channel_id=-100456,
        review_isolation_mode="private_pilot" if auto_approve else "separate",
        pilot_publication_scope="pilot:hosted-tests",
        pilot_publication_capacity=20,
        telegram_auto_approve=auto_approve,
        telegram_auto_approve_ids=[42],
        telegram_auto_links=True,
        telegram_auto_review=True,
        telethon_session=tmp_path / "session",
    )
    app = create_bot_application(cfg, bot=client, persistence_unit_of_work=db.unit_of_work)

    async def relay(_cfg, _bot, _name, _text, _date, marker, current):
        assert await current()
        assert _text == event.message.text
        assert _text.splitlines()[0] == f"https://youtube.com/shorts/{n:011d}"
        receipt = message_update(update_id=mid + 1, caption=marker, video=clip)
        receipt = receipt.model_copy(
            update={
                "message": receipt.message.model_copy(update={"reply_to_message": event.message})
            }
        )
        await app.dispatcher.feed_update(client, receipt)
        details = {"channel_name": "Same name"}
        if channel:
            details["channel"] = channel
        return RelayVideo(30_000_000, "reply", "A clip", details)

    import json

    catalog = tmp_path / "shorts.jsonl"
    catalog.write_text(
        "".join(
            json.dumps(
                {
                    "id": f"{number:011d}",
                    "playlist_channel_id": "UC" + creator * 22,
                    "playlist_channel": "Same name",
                    "title": f"Short {number}#cats",
                }
            )
            + "\n"
            for number, creator in [(14, "A"), (15, "B"), (16, "A"), (17, "B")]
        )
    )
    cfg.telegram_shorts_catalog = catalog
    monkeypatch.setattr("cats_channel.bot.auto_links.relay_link", relay)
    service = app.dispatcher.workflow_data["review_service"]
    private = {}
    sends = {}
    threads = {}
    try:
        # Exact branch under the first channel must not change its ordinary tail.
        for n, (channel, parent, reply) in enumerate(
            [
                ("@PawCats", None, None),
                ("@catvideos", None, None),
                ("@pawcats", 0, None),
                (None, None, None),
                (None, None, None),
                ("upload", None, None),
                ("upload", 5, None),
                ("@catvideos", 0, 0),
                ("@PawCats", 2, None),
                ("@catvideos", 1, None),
                ("upload", 1, 1),
                ("upload", 6, None),
                (None, 8, None),
                (None, 12, None),
                (None, None, None),
                (None, None, None),
                (None, 14, None),
                (None, 15, None),
            ]
        ):
            mid = 10 * n + 1
            clip = incoming(file_id=f"received-{n}", file_unique_id=f"unique-{n}")
            if channel == "upload":
                event = message_update(update_id=mid, video=clip)
            else:
                text = f"https://youtube.com/shorts/{n:011d}"
                if n == 12:
                    text += "\n@PawCats"
                if n == 13:
                    text += "\nhttps://www.youtube.com/@pawcats/shorts"
                event = message_update(update_id=mid, text=text)
            if reply is not None:
                event = event.model_copy(
                    update={
                        "message": event.message.model_copy(
                            update={"reply_to_message": private[reply]}
                        )
                    }
                )
            await app.dispatcher.feed_update(client, event)
            ref = TelegramMessageRef(42, mid if channel == "upload" else mid + 1)
            async with db.unit_of_work() as uow:
                projection = await uow.projections.get_by_reference(ref)
                assert projection
                submission = await uow.submissions.get(projection.submission_id)
                review = await uow.reviews.for_submission(submission.id, -100456)
                automatic = auto_approve and reply is None
                if automatic:
                    assert review.decision_state == "approved" and review.message_id is None
                    assert review.decision_action == "auto_approve"
                else:
                    assert (
                        review.decision_state == "pending" and review.delivery_state == "confirmed"
                    )
                    assert await uow.threads.get_post_for_submission(submission.id) is None
                assert submission.source_provider == "telegram"
                assert submission.source_identity_status != "verified"
                threads[n] = submission.thread_id
                if parent is None:
                    assert threads[n] not in list(threads.values())[:-1]
                else:
                    assert threads[n] == threads[parent]
            private[n] = message_update(update_id=ref.message_id, video=clip).message
            if not automatic:
                before = [m for m in session.methods if isinstance(m, SendVideo)]
                assert before[-1].chat_id == -100456 and before[-1].reply_parameters is None
                result = await service.approve(
                    review.id,
                    review.version,
                    actor_id=42,
                    chat_id=-100456,
                    message_id=review.message_id,
                )
                assert result.decision_state == "approved"
            assert (
                sum(isinstance(m, SendVideo) and m.chat_id == DESTINATION for m in session.methods)
                == n + 1
            )
            post = [m for m in session.methods if isinstance(m, SendVideo)][-1]
            assert post.chat_id == DESTINATION and post.video == clip.file_id
            if n >= 14:
                assert f">Short {n}</a> #cats" in post.caption
                assert "/channel/UC" in post.caption
            if parent is None:
                assert post.reply_parameters is None
            else:
                assert post.reply_parameters.message_id == sends[parent]
                assert post.reply_parameters.allow_sending_without_reply is False
            sends[n] = session.last_video_id
        async with db.unit_of_work() as uow:
            assert not await uow.threads.list_sources()
    finally:
        await client.session.close()


async def test_exact_private_reply_requires_published_projection_and_authorized_sender(
    chain_database,
):
    from aiogram import Bot
    from aiogram.methods import SendVideo
    from test_bot_submission_intake import message_update
    from test_publication import DESTINATION

    from cats_channel.bot.application import create_bot_application

    db = chain_database
    session = no_download_session()
    client = Bot("123456:TEST_TOKEN", session=session)
    cfg = Settings(
        _env_file=None,
        bot_token="123456:TEST_TOKEN",
        admin_user_id=42,
        channel_id=str(DESTINATION),
        review_channel_id=-100456,
        telegram_auto_links=True,
        telegram_auto_review=True,
    )
    app = create_bot_application(cfg, bot=client, persistence_unit_of_work=db.unit_of_work)
    try:
        original = message_update(update_id=1, video=incoming(file_unique_id="first"))
        await app.dispatcher.feed_update(client, original)
        reply = message_update(update_id=2, video=incoming(file_unique_id="second"))
        reply = reply.model_copy(
            update={
                "message": reply.message.model_copy(update={"reply_to_message": original.message})
            }
        )
        await app.dispatcher.feed_update(client, reply)
        assert len([m for m in session.methods if isinstance(m, SendVideo)]) == 1
        async with db.unit_of_work() as uow:
            assert await uow.projections.get_by_reference(TelegramMessageRef(42, 2)) is None
            first = await uow.projections.get_by_reference(TelegramMessageRef(42, 1))
            review = await uow.reviews.for_submission(first.submission_id, -100456)
        service = app.dispatcher.workflow_data["review_service"]
        await service.approve(
            review.id, review.version, actor_id=42, chat_id=-100456, message_id=review.message_id
        )
        resolver = app.dispatcher.workflow_data["reply_target_resolver"]
        assert await resolver.resolve_message(TelegramMessageRef(42, 1), actor_id=42)
        assert await resolver.resolve_message(TelegramMessageRef(42, 1), actor_id=43) is None
        assert await resolver.resolve_message(TelegramMessageRef(43, 1), actor_id=43) is None
        assert await resolver.resolve_message(TelegramMessageRef(42, 999), actor_id=42) is None
    finally:
        await client.session.close()
