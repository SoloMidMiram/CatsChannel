"""Private on-demand catalog checks, without external traffic."""

import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

from cats_channel.adapters import shorts_metadata as catalog
from cats_channel.config import Settings

FIRST = "UC" + "a" * 22
SECOND = FIRST.upper()
VIDEO = "AbCdE123456"


def entry(key, creator):
    return {
        "id": key,
        "playlist_channel_id": creator,
        "playlist_channel": "One Name",
        "title": "Clip#pets",
    }


async def test_exact_lookup_caches_both_creators_without_repeat(tmp_path, monkeypatch):
    path = tmp_path / "pilot"
    path.write_text(json.dumps(entry("abcdefghijk", FIRST)))
    fetch = AsyncMock(side_effect=[[entry("abcdefghijl", FIRST)], [entry(VIDEO, SECOND)]])
    monkeypatch.setattr(catalog, "_listing", fetch)
    ids = FIRST, SECOND
    assert (await catalog.resolve_short(path, "abcdefghijk", ids)).channel == "channel/" + FIRST
    fetch.assert_not_called()
    hit = await catalog.resolve_short(path, VIDEO, ids)
    assert hit.channel == "channel/" + SECOND and hit.title == "Clip#pets"
    assert (await catalog.resolve_short(path, "abcdefghijl", ids)).channel == "channel/" + FIRST
    assert await catalog.resolve_short(path, VIDEO, ids) == hit
    assert catalog.lookup_short(path, "abcdefghijk")
    assert fetch.await_count == 2


async def test_first_match_stops_and_cache_only_is_offline(tmp_path, monkeypatch):
    path = tmp_path / "pilot"
    path.write_bytes(b"")
    fetch = AsyncMock(return_value=[entry(VIDEO, FIRST)])
    monkeypatch.setattr(catalog, "_listing", fetch)
    assert await catalog.resolve_short(path, VIDEO, ()) is None
    assert (await catalog.resolve_short(path, VIDEO, (FIRST, SECOND))).channel == "channel/" + FIRST
    fetch.assert_awaited_once_with(FIRST)


@pytest.mark.parametrize(
    "bad", [TimeoutError(), [entry(VIDEO, SECOND)], [dict(entry(VIDEO, FIRST), channel_id=SECOND)]]
)
async def test_no_partial_updates_or_second_query_on_error(tmp_path, monkeypatch, bad):
    path = tmp_path / "pilot"
    path.write_bytes(b"")
    fetch = AsyncMock(side_effect=[bad])
    monkeypatch.setattr(catalog, "_listing", fetch)
    with pytest.raises(catalog.ListingUnavailable):
        await catalog.resolve_short(path, VIDEO, (FIRST, SECOND))
    fetch.assert_awaited_once_with(FIRST)
    assert path.read_bytes() == b""


@pytest.mark.parametrize(
    "line",
    [
        b"HTTP Error 429",
        b"Sign in to confirm you're not a bot",
        b"HTTP Error 403: Forbidden",
        b"CAPTCHA",
    ],
)
async def test_block_stops_even_success_and_persists(tmp_path, monkeypatch, line):
    path = tmp_path / "pilot"
    path.write_bytes(b"")
    child = AsyncMock()
    child.stdout = asyncio.StreamReader()
    child.stdout.feed_data(json.dumps(entry(VIDEO, FIRST)).encode())
    child.stdout.feed_eof()
    child.stderr = asyncio.StreamReader()
    child.stderr.feed_data(line + b"\n")
    child.returncode = None
    child.kill = Mock()
    start = AsyncMock(return_value=child)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    for _ in range(2):
        with pytest.raises(catalog.ListingBlocked):
            await catalog.resolve_short(path, VIDEO, (FIRST, SECOND))
    start.assert_awaited_once()
    child.kill.assert_called_once()
    assert not path.read_bytes()
    args = start.call_args.args
    assert "--simulate" in args and "--flat-playlist" in args
    assert args[-1] == f"https://www.youtube.com/channel/{FIRST}/shorts"
    assert "--no-cookies" in args and "--no-cookies-from-browser" in args
    assert args[args.index("--retries") + 1] == args[args.index("--extractor-retries") + 1] == "0"


@pytest.mark.parametrize(
    "ids", [[FIRST, FIRST], ["@cats"], [FIRST, SECOND, "UC" + "B" * 22], ["../bad"]]
)
def test_refresh_scope_only_uses_two_distinct_canonical_ids(ids):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, telegram_shorts_creators=ids)


def flat_process(payload):
    proc = AsyncMock()
    proc.stdout = asyncio.StreamReader()
    proc.stdout.feed_data(json.dumps(payload).encode())
    proc.stdout.feed_eof()
    proc.stderr = asyncio.StreamReader()
    proc.stderr.feed_eof()
    proc.returncode = 0
    proc.wait.return_value = 0
    return proc


async def test_listing_reads_multiple_stdout_chunks_to_eof(monkeypatch):
    payload = {"channel_id": FIRST, "channel": "Cats", "entries": [{"id": VIDEO}]}
    data = json.dumps(payload).encode()
    proc = flat_process(payload)
    proc.stdout = asyncio.StreamReader()
    proc.stdout.feed_data(data[:12])

    async def finish():
        await asyncio.sleep(0)
        proc.stdout.feed_data(data[12:])
        proc.stdout.feed_eof()

    task = asyncio.create_task(finish())
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=proc))
    assert (await catalog._listing(FIRST))[0]["id"] == VIDEO
    await task


async def test_real_child_contract_uses_flat_playlist_and_persists_only_metadata(
    tmp_path, monkeypatch
):
    path = tmp_path / "pilot"
    path.write_bytes(b"")
    payload = {
        "channel_id": FIRST,
        "channel": "Animal Club",
        "entries": [
            {"id": "11111111111", "title": "Other"},
            {"id": VIDEO, "title": "Test#pets", "view_count": 0, "url": "sensitive", "formats": []},
        ],
    }
    start = AsyncMock(return_value=flat_process(payload))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    result = await catalog.resolve_short(path, VIDEO, (FIRST, SECOND))
    assert result.channel == "channel/" + FIRST and result.counts == {"views": 0}
    assert "--dump-single-json" in start.await_args.args
    assert "--ignore-config" in start.await_args.args
    assert "sensitive" not in path.read_text() and "formats" not in path.read_text()
    assert catalog.lookup_short(path, "11111111111").title == "Other"


async def test_wrong_creator_tab_does_not_update_or_continue(tmp_path, monkeypatch):
    path = tmp_path / "pilot"
    path.write_bytes(b"")
    proc = flat_process(
        {"channel_id": SECOND, "channel": "Different", "entries": [{"id": VIDEO, "title": "Short"}]}
    )
    start = AsyncMock(return_value=proc)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    with pytest.raises(catalog.ListingUnavailable):
        await catalog.resolve_short(path, VIDEO, (FIRST, SECOND))
    start.assert_awaited_once()
    assert not path.read_bytes()


async def test_missing_short_updates_catalog_but_cannot_select_an_inferred_creator(
    tmp_path, monkeypatch
):
    path = tmp_path / "pilot"
    path.write_bytes(b"")
    fetch = AsyncMock(side_effect=[[entry("abcdefghijk", FIRST)], [entry("abcdefghijl", SECOND)]])
    monkeypatch.setattr(catalog, "_listing", fetch)
    assert await catalog.resolve_short(path, VIDEO, (FIRST, SECOND)) is None
    assert catalog.lookup_short(path, "abcdefghijl").channel == "channel/" + SECOND
    assert fetch.await_count == 2


async def test_block_latch_prevents_cached_relay_until_operator_reset(tmp_path, monkeypatch):
    path = tmp_path / "catalog"
    path.write_text(json.dumps(entry(VIDEO, FIRST)))
    path.with_name(path.name + ".blocked").touch()
    fetch = AsyncMock()
    monkeypatch.setattr(catalog, "_listing", fetch)
    for creators in [(FIRST,), ()]:
        with pytest.raises(catalog.ListingBlocked):
            await catalog.resolve_short(path, VIDEO, creators)
    fetch.assert_not_called()
    path.with_name(path.name + ".blocked").unlink()
    assert (await catalog.resolve_short(path, VIDEO, (FIRST,))).channel == "channel/" + FIRST


@pytest.mark.parametrize(
    "status, creator, expected",
    [
        ("resolved", FIRST, True),
        ("resolved", SECOND, False),
        ("unavailable", None, False),
    ],
)
async def test_known_video_fallback_verifies_configured_creator(
    monkeypatch, status, creator, expected
):
    from cats_channel.discovery.domain import Status
    from cats_channel.discovery.youtube_videos import VideoLookup, YouTubeVideoLookup

    lookup = AsyncMock(return_value=VideoLookup(Status(status), VIDEO, creator, "Older cat"))
    monkeypatch.setattr(YouTubeVideoLookup, "lookup", lookup)
    result = await catalog.lookup_configured_video(VIDEO, (FIRST,), "test-key")
    assert bool(result) is expected
    if result:
        assert result.channel == f"channel/{FIRST}"
    lookup.assert_awaited_once_with(VIDEO)


async def test_known_video_fallback_fails_closed_on_provider_error(monkeypatch):
    from cats_channel.discovery.domain import Status
    from cats_channel.discovery.youtube_videos import VideoLookup, YouTubeVideoLookup

    monkeypatch.setattr(
        YouTubeVideoLookup,
        "lookup",
        AsyncMock(return_value=VideoLookup(Status.RATE_LIMITED, VIDEO)),
    )
    with pytest.raises(catalog.ListingUnavailable):
        await catalog.lookup_configured_video(VIDEO, (FIRST,), "test-key")
