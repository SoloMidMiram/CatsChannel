"""Private deterministic rehearsal. All identities and observations are synthetic."""

import socket
from datetime import timedelta
from itertools import pairwise

import pytest

fcntl = pytest.importorskip("fcntl", reason="Linux single-host rehearsal")
from tools import cat_pilot_01 as pilot


def test_staggered_creators_keep_their_own_four_hour_clock():
    slots = pilot.staggered_preview()
    due = [row["offset_seconds"] for row in slots]
    assert due == list(range(0, 86400, 1600))
    assert 86400 - due[-1] == 1600
    for creator in {row["creator"] for row in slots}:
        times = [row["offset_seconds"] for row in slots if row["creator"] == creator]
        assert len(times) == 6
        assert all(b - a == 14400 for a, b in pairwise(times))


def test_window_restart_replay_and_isolation(tmp_path, monkeypatch):
    def offline(*args):
        pytest.fail("unexpected network")

    monkeypatch.setattr(socket.socket, "connect", offline)
    directory = tmp_path / "pilot"
    first = pilot.rehearse(directory, ticks=2)
    assert len(first["cycles"]) == 2 and not first["complete"]
    with pytest.raises(FileExistsError):
        pilot.rehearse(directory)
    with (directory / "worker.lock").open("a") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            pilot.rehearse(directory, resume=True)
    full = pilot.rehearse(directory, resume=True, ticks=100)
    assert full["complete"] and not full["failures"]
    assert full["cycles"][:2] == first["cycles"]
    assert [r["virtual_utc"] for r in full["cycles"]] == [
        (pilot.START + timedelta(hours=h)).isoformat() for h in range(0, 24, 4)
    ]
    assert {r["unique_total"] for r in full["cycles"]} == {40}
    assert all(
        r["published"] == r["acquired"] == r["network_requests"] == 0 for r in full["cycles"]
    )
    assert pilot.rehearse(directory, resume=True) == full


def test_terminal_stop_and_failure(tmp_path, monkeypatch):
    directory = tmp_path / "rehearsal"
    pilot.rehearse(directory, ticks=1)
    (directory / "STOP").touch()
    assert pilot.rehearse(directory, resume=True)["stopped"]
    (directory / "STOP").unlink()
    assert len(pilot.rehearse(directory, resume=True)["cycles"]) == 1

    async def fail(*args):
        raise TimeoutError

    monkeypatch.setattr(pilot, "fixture_tick", fail)
    broken = tmp_path / "failure"
    with pytest.raises(TimeoutError):
        pilot.rehearse(broken)
    report = pilot.rehearse(broken, resume=True)
    assert report["stopped"] and report["failures"] == [(0, "TimeoutError")]


def test_statistics_keep_nulls_separate():
    data = [
        {
            "channel_id": "one",
            "video_id": "a",
            "views": 100,
            "likes": 3,
            "comments": 1,
            "duration_seconds": 60,
            "published_at": (pilot.START - timedelta(hours=2)).isoformat(),
        },
        {"channel_id": "one", "video_id": "b", "views": 0, "likes": 2, "comments": 0},
        {"channel_id": "one", "video_id": "c", "views": None, "likes": None, "comments": None},
    ]
    stats = pilot.summarize(data, pilot.START)
    assert stats["views"]["median"] == 50 and stats["views"]["missing"] == 1
    assert stats["views_per_hour"]["mean"] == 50
    assert stats["engagement_percent"]["mean"] == 4 and stats["engagement_percent"]["n"] == 1
    with pytest.raises(ValueError):
        pilot.summarize(data + data, pilot.START)
    with pytest.raises(ValueError):
        pilot.summarize([*data, {"channel_id": "two", "video_id": "d"}], pilot.START)


async def test_nine_channel_single_dispatch_per_slot(monkeypatch):
    def offline(*args):
        pytest.fail("unexpected network")

    monkeypatch.setattr(socket.socket, "connect", offline)
    result = await pilot.dry_run_nine()
    assert result["scan_runs"] == len(result["slots"]) == 54
    assert result["unique_fixture_ids"] == 180
    assert result["publications"] == result["acquisitions"] == result["external_requests"] == 0
    assert len({row["channel_id"] for row in result["slots"]}) == 9
    assert all(row["state"] == "completed" and row["items"] == 20 for row in result["slots"])
    assert [
        {k: row[k] for k in ("creator", "channel_id", "cycle", "offset_seconds")}
        for row in result["slots"]
    ] == pilot.staggered_preview()
