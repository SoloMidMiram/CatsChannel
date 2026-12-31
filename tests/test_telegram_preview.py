"""Offline Telegram preview pilot: no live user session, origin or downloader."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from cats_channel.adapters import telegram_preview as preview
from cats_channel.config import Settings
from cats_channel.errors import MediaError

types = pytest.importorskip("telethon.tl.types")
URL = "https://www.youtube.com/shorts/abcdefghijk"
TEXT = "/preview " + URL
DATE = datetime(2026, 12, 1, tzinfo=UTC)
SIZE = 23_000_000


def document():
    return types.Document(
        id=1,
        access_hash=7,
        file_reference=b"synthetic-ref",
        date=DATE,
        mime_type="video/mp4",
        size=SIZE,
        dc_id=1,
        attributes=[types.DocumentAttributeVideo(15, 360, 640)],
    )


def outgoing(**changes):
    values = {
        "id": 19,
        "raw_text": TEXT,
        "date": DATE,
        "sender_id": 42,
        "peer_id": types.PeerUser(10),
        "out": True,
        "fwd_from": None,
        "edit_date": None,
        "via_bot_id": None,
        "noforwards": False,
        "media": types.MessageMediaWebPage(types.WebPage(1, URL, URL, 1)),
    }
    values.update(changes)
    return SimpleNamespace(**values)


@pytest.fixture
def pilot(monkeypatch, tmp_path):
    settings = Settings(
        _env_file=None,
        admin_user_id=42,
        telegram_api_id=1,
        telegram_api_hash="synthetic",
        telethon_session=tmp_path / "session",
    )
    settings.telegram_session_file.touch()
    message = outgoing()
    client = SimpleNamespace(
        connect=AsyncMock(),
        disconnect=AsyncMock(),
        get_me=AsyncMock(return_value=SimpleNamespace(id=42, bot=False)),
        get_entity=AsyncMock(return_value=SimpleNamespace(id=10, bot=True)),
        get_messages=AsyncMock(return_value=[message]),
        iter_download=Mock(),
    )
    monkeypatch.setattr(preview, "_make_client", lambda _: client)
    monkeypatch.setattr(preview.asyncio, "sleep", AsyncMock())
    client.download_media = AsyncMock()
    client.send_file = AsyncMock()

    async def run():
        try:
            return await preview.check_preview(settings, 10, "example_bot", TEXT, DATE)
        finally:
            client.disconnect.assert_awaited_once()
            client.iter_download.assert_not_called()
            client.download_media.assert_not_awaited()
            client.send_file.assert_not_awaited()
            assert not list(tmp_path.glob("*.lock"))

    return message, client, run


@pytest.mark.parametrize("kind", ["photo", "embed", "missing", "pending", "animated", "nonvideo"])
async def test_no_video_never_transfers(pilot, kind):
    message, client, run = pilot
    page = message.media.webpage
    if kind == "embed":
        page.embed_url = "https://example.invalid/player"
    elif kind == "photo":
        page.photo = types.PhotoEmpty(id=1)
    elif kind == "missing":
        message.media = None
    elif kind == "pending":
        message.media.webpage = types.WebPagePending(1, DATE)
    elif kind == "animated":
        page.document = document()
        page.document.attributes.append(types.DocumentAttributeAnimated())
    else:
        page.document = document()
        page.document.mime_type = "image/jpeg"
    client.get_messages.side_effect = [[message]] + [message] * 4
    result = await run()
    if kind in {"missing", "pending"}:
        assert "pending" in result
        assert client.get_messages.await_count == 5
    else:
        assert result.startswith("preview_only")
        client.get_messages.assert_awaited_once()
    client.iter_download.assert_not_called()


@pytest.mark.parametrize("bad", ["account", "peer", "changed", "duplicate", "mismatch", "forward"])
async def test_wrong_identity_or_wrong_message_stops(pilot, bad):
    message, client, run = pilot
    page = message.media.webpage
    page.document = document()
    if bad == "account":
        client.get_me.return_value.id = 456
    elif bad == "peer":
        client.get_entity.return_value.id = 99
    elif bad == "changed":
        message.media = None
        client.get_messages.side_effect = [[message], outgoing(id=20)]
    elif bad == "duplicate":
        client.get_messages.return_value.append(outgoing(id=21))
    elif bad == "mismatch":
        page.url = "https://www.youtube.com/shorts/01234567890"
    else:
        message.fwd_from = object()
    await run()
    client.iter_download.assert_not_called()


@pytest.mark.parametrize("embedded", [True, False])
async def test_video_document_wins_over_player_without_transfer(pilot, embedded):
    message, client, run = pilot
    doc = document()
    message.sender_id = None
    page = message.media.webpage
    page.document = doc
    if embedded:
        page.embed_url = "https://example.invalid/player"
        page.embed_type = "text/html"
        page.photo = types.PhotoEmpty(id=1)
    pending = outgoing(media=types.MessageMediaWebPage(types.WebPagePending(1, DATE)))
    client.get_messages.side_effect = [[pending], message]
    result = await run()
    assert result.startswith("video_reference:")
    assert "video/mp4" in result and str(SIZE) in result
    assert "synthetic-ref" not in result and URL not in result
    assert client.get_messages.await_args.kwargs == {"ids": message.id}


@pytest.mark.parametrize("invalid", ["file_reference", "access_hash", "id", "round", "dimensions"])
async def test_unusable_document_never_claims_reference(pilot, invalid):
    message, _, run = pilot
    page = message.media.webpage
    page.embed_url = "https://example.invalid/player"
    doc = page.document = document()
    if invalid == "round":
        doc.attributes[0].round_message = True
    elif invalid == "dimensions":
        doc.attributes[0].w = 0
    else:
        setattr(doc, invalid, b"" if invalid == "file_reference" else 0)
    assert not (await run()).startswith("video_reference:")


@pytest.mark.parametrize("size,duration", [(0, 5), (45 * 1024**2 + 1, 5), (15, 181), (15, 0)])
async def test_over_budget_rejected_before_io(pilot, size, duration):
    message, client, run = pilot
    doc = document()
    doc.size = size
    doc.attributes[0].duration = duration
    message.media.webpage.document = doc
    with pytest.raises(MediaError):
        await run()
    client.iter_download.assert_not_called()


@pytest.mark.parametrize(
    "kind",
    [
        "native",
        "native_hint",
        "embed",
        "unthreaded",
        "restricted",
        "menu",
        "stale",
        "wrong_peer",
        "expired",
        "mismatch",
        "oversize",
        "pending",
    ],
)
async def test_auto_reference_only_relay(pilot, monkeypatch, kind):
    from telethon.tl import functions

    from cats_channel.adapters import telegram_links as links

    message, raw_client, _ = pilot

    class FakeClient:
        pass

    client = FakeClient()
    vars(client).update(vars(raw_client))
    config = Settings(
        _env_file=None,
        admin_user_id=42,
        telegram_api_id=1,
        telegram_api_hash="synthetic",
        telethon_session="unused",
    )
    message.raw_text = URL + "\n@Cats" if kind == "native_hint" else URL
    page = message.media.webpage
    page.embed_url = "https://example.invalid"
    page.title = "Soft paws"
    page.author = "Kitten friends"
    doc = document()
    if kind in {"native", "native_hint"}:
        page.document = doc
    if kind == "mismatch":
        page.url = "https://youtu.be/01234567890"
    if kind == "pending":
        message.media = None
        client.get_messages.side_effect = [[message]] + [message] * 4
    if kind == "oversize":
        doc.size = 46 * 1024**2
    cats = types.User(id=10, bot=True, access_hash=3, username="cats_bot")
    peer = types.User(id=11, bot=True, access_hash=4, username=config.telegram_downloader_bot)
    client.get_entity.side_effect = [cats, peer]
    conversation = AsyncMock()
    conversation.__aenter__.return_value = conversation
    conversation.send_message.return_value = SimpleNamespace(id=20)
    reply = SimpleNamespace(
        out=False,
        sender_id=11,
        peer_id=types.PeerUser(11),
        id=21,
        reply_to_msg_id=20,
        media=types.MessageMediaDocument(document=doc),
        noforwards=False,
        fwd_from=None,
        via_bot_id=None,
        grouped_id=None,
        ttl_period=None,
        reply_markup=None,
        raw_text="https://youtube.com/@KittenFriends/shorts\n❤️ 121 · 👁 3K · 💬 5",
    )
    if kind == "unthreaded":
        reply.reply_to_msg_id = None
    if kind == "restricted":
        reply.noforwards = True
    if kind == "menu":
        reply.reply_markup = object()
        reply.media = None
    if kind == "expired":
        reply.media.ttl_seconds = 15
    if kind == "wrong_peer":
        reply.sender_id = 25
    if kind == "stale":
        reply.reply_to_msg_id = 18
    conversation.get_response.side_effect = [reply, TimeoutError()]
    client.conversation = Mock(return_value=conversation)
    rpc = AsyncMock()
    transport = preview.TelethonConnectionMiddleware(client)
    is_current = AsyncMock(return_value=True)

    async def perform():
        with monkeypatch.context() as patch:
            patch.setattr(type(client), "__call__", rpc, raising=False)
            return await links._relay(
                transport,
                config,
                10,
                "cats_bot",
                URL,
                DATE,
                "marker",
                is_current,
                message.raw_text,
            )

    if kind in {"native", "native_hint", "embed", "unthreaded", "pending"}:
        expected = {"native": "preview", "native_hint": "preview", "unthreaded": "unthreaded"}.get(
            kind, "reply"
        )
        result = await perform()
        assert result.size == SIZE and result.correlation == expected
        assert result.title == (None if kind == "pending" else "Soft paws")
        if kind == "embed":
            assert result.details == {
                "channel_name": "Kitten friends",
                "channel": "@KittenFriends",
                "likes": 121,
                "views": 3000,
                "comments": 5,
            }
        if kind in {"native", "native_hint", "unthreaded"}:
            assert result.details == {"channel_name": "Kitten friends"}
        rpc.assert_awaited_once()
        request = rpc.await_args.args[0]
        assert isinstance(request, functions.messages.SendMediaRequest)
        assert request.peer.user_id == 10 and request.reply_to.reply_to_msg_id == message.id
        assert request.media.id.id == doc.id and isinstance(request.media, types.InputMediaDocument)
    else:
        with pytest.raises((MediaError, TimeoutError)):
            await perform()
        rpc.assert_not_called()
    if kind in {"native", "native_hint", "mismatch"}:
        conversation.send_message.assert_not_called()
    else:
        conversation.send_message.assert_awaited_once_with(
            "https://www.youtube.com/watch?v=abcdefghijk", link_preview=False
        )
    client.download_media.assert_not_called()
    client.send_file.assert_not_called()


async def test_automatic_link_session_closed_on_failure(pilot, monkeypatch, tmp_path):
    from telethon.tl import types as tl

    from cats_channel.adapters import telegram_links as links

    message, client, _ = pilot
    config = preview.Settings(
        _env_file=None,
        telegram_api_id=1,
        telegram_api_hash="synthetic",
        admin_user_id=42,
        telethon_session=tmp_path / "session",
    )
    message.raw_text = URL
    message.media.webpage.document = document()
    client.get_entity.return_value = tl.User(id=10, bot=True, access_hash=3, username="cats_bot")

    class Denied:
        async def __call__(self, request):
            raise RuntimeError("synthetic transport error")

    fake = Denied()
    vars(fake).update(vars(client))
    monkeypatch.setattr(links, "_make_client", lambda _: fake)
    with pytest.raises(MediaError) as exc:
        await links.relay_link(
            config, 10, "cats_bot", URL, DATE, "marker", AsyncMock(return_value=True)
        )
    assert "synthetic transport error" not in str(exc.value)
    client.disconnect.assert_awaited_once()
