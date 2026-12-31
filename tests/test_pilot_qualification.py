"""One-item authorization and delivery boundaries, using only fake adapters."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

pytest.importorskip("fcntl")
from cats_channel import pilot_qualification as pilot


@pytest.fixture
def ticket(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "CONTROL", tmp_path)
    monkeypatch.setattr(pilot, "STATE", tmp_path)
    monkeypatch.setattr(pilot.time, "time", lambda: 10)
    monkeypatch.setattr(pilot.os, "getuid", lambda: 1001)
    original = pilot.Path.lstat

    def trusted(path):
        st = original(path)
        return SimpleNamespace(st_mode=st.st_mode, st_uid=0)

    monkeypatch.setattr(pilot.Path, "lstat", trusted)

    def install(mode, **overrides):
        data = {
            "mode": mode,
            "decision": f"AUTHORIZE {mode.upper()} ONLY",
            "uid": 1001,
            "start": 10,
            "deadline": 20,
            "rights_verified": True,
            "rights_basis": "fixture rights",
            "acquisition_basis": "fixture method",
            "backend": "yt_dlp",
            "video_id": "abcdefghijk",
            "submission_id": "item",
            "sha256": "a" * 64,
            "destination": 123,
            "bot_id": 456,
            **overrides,
        }
        (tmp_path / f"{mode}.json").write_text(json.dumps(data))

    return install


def test_single_acquisition(ticket, monkeypatch):
    service = Mock()
    service.settings.media_backend = "yt_dlp"
    service.acquire.return_value = SimpleNamespace(
        status="stored", manifest={"acquisition": {"backend": "yt_dlp"}}
    )
    monkeypatch.setattr(pilot, "verify_download", lambda settings, video: {"status": "ok"})
    for override in (
        {"rights_verified": False},
        {"deadline": 10},
        {"backend": "telegram_bot"},
        {"acquisition_basis": " "},
        {"decision": "AUTHORIZE METADATA ONLY"},
    ):
        ticket("acquisition", **override)
        with pytest.raises(PermissionError):
            pilot.qualify_acquisition(service)
    service.acquire.assert_not_called()
    ticket("acquisition")
    assert pilot.qualify_acquisition(service)["download"] == "stored"
    with pytest.raises(FileExistsError):
        pilot.qualify_acquisition(service)
    service.acquire.assert_called_once_with("https://www.youtube.com/watch?v=abcdefghijk")


async def test_publication_requires_separate_rights_and_private_chat(ticket):
    service = Mock(destination=123)
    service.transport.destination = 123
    service.transport.bot.id = 456
    service.transport.bot.get_chat = AsyncMock(return_value=SimpleNamespace(id=123, type="private"))
    service.approve_pilot = AsyncMock(return_value=SimpleNamespace(state="confirmed"))
    uow = AsyncMock()
    service.unit_of_work.return_value = uow
    uow.__aenter__.return_value.submissions.get.return_value = SimpleNamespace(
        id="item",
        status="validated",
        source_media_id="abcdefghijk",
        validation_evidence={"full_decode": True, "sha256": "a" * 64},
    )
    ticket("acquisition")
    with pytest.raises(FileNotFoundError):
        await pilot.qualify_publication(service)
    for override in (
        {"rights_verified": False},
        {"destination": -123},
        {"sha256": "b" * 64},
        {"bot_id": 999},
    ):
        ticket("publication", **override)
        with pytest.raises(PermissionError):
            await pilot.qualify_publication(service)
    service.transport.bot.get_chat.assert_not_called()
    ticket("publication")
    assert (await pilot.qualify_publication(service)).state == "confirmed"
    with pytest.raises(FileExistsError):
        await pilot.qualify_publication(service)
    service.approve_pilot.assert_awaited_once_with("item")
