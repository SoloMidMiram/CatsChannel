"""Exercise the hosted-reference boundary on private SQLite fixtures."""

import socket
from collections import Counter

import pytest

pytest.importorskip("fcntl")
from cats_channel.pilot import cli, runner


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args):
        pytest.fail("unexpected network")

    monkeypatch.setattr(socket.socket, "connect", forbidden)


async def test_rotation_across_restart_and_creator_replies(tmp_path):
    state = tmp_path / "run"
    first = await runner.run(state, ticks=27)
    assert len(first["slots"]) == 27 and first["stop_reason"] is None
    with runner.ownership(state, True), pytest.raises(BlockingIOError):
        await runner.run(state, resume=True)
    full = await runner.run(state, resume=True)
    assert full["run_id"] == first["run_id"]
    assert full["slots"][:27] == first["slots"]
    assert full["stop_reason"] == "deadline"
    assert full["live_acquisitions"] == full["live_sends"] == full["external_bytes"] == 0
    assert len(full["latest_fixture_statistics"]) == 9
    assert len(full["cycles"]) == 6
    assert all(
        c["observed"] == c["checks"] == 9 and c["confirmed"] == c["reserved"] == 2
        for c in full["cycles"]
    )
    assert all(x["items"] == x["ranked"] == 20 for x in full["slots"])
    assert sum(x["duplicates"] for x in full["slots"]) == 3
    assert len({x["video_id"] for x in full["attempts"]}) == 12
    parents = {}
    for attempt in full["attempts"]:
        receipt = attempt["receipt"]
        assert receipt["parent"] == parents.get(attempt["creator"])
        assert receipt["caption"] == {"anchors": 2, "hashtags": 2}
        assert receipt["simulated_admin_decision"] == "approved"
        parents[attempt["creator"]] = receipt["message"]
    assert len(parents) == 9
    assert Counter(x["creator"] for x in full["slots"]) == dict.fromkeys(parents, 6)
    assert await runner.run(state, resume=True) == full
    assert runner.inspect(state)["attempts"] == full["attempts"]


async def test_unknown_is_terminal(tmp_path):
    folder = tmp_path / "lost"
    report = await runner.run(folder, simulate_loss=0)
    assert report["stop_reason"] == "reconciliation"
    assert report["review_required"] == [0]
    assert report["attempts"][0]["status"] == "unknown"
    assert await runner.run(folder, resume=True) == report


async def test_stop_deadline_and_failure(tmp_path, monkeypatch):
    state = tmp_path / "stop"
    await runner.run(state, ticks=1)
    assert runner.inspect(state, stop=True)["stop_requested"]
    stopped = await runner.run(state, resume=True)
    assert stopped["stop_reason"] == "stopped" and len(stopped["slots"]) == 1
    expired = await runner.run(tmp_path / "late", clock=lambda: runner.END)
    assert expired["stop_reason"] == "expired" and not expired["attempts"]

    async def blocked(*args, **kwargs):
        raise RuntimeError("sensitive text")

    monkeypatch.setattr(runner.FixtureSource, "page", blocked)
    failed = await runner.run(tmp_path / "blocked")
    assert failed["stop_reason"] == "failed"
    assert len(failed["slots"]) == 1 and not failed["attempts"]
    assert "sensitive text" not in str(failed)


async def test_budget_and_interrupted_reservation(tmp_path):
    folder = tmp_path / "state"
    await runner.run(folder, ticks=2)
    clip = next(runner.fixture_candidates(["x"], "handle", "creator", 2))
    with (
        pytest.raises(RuntimeError, match="quota_exhausted"),
        runner.ownership(folder, True) as conn,
    ):
        runner.reserve(conn, clip)
    with runner.ownership(folder, True) as conn:
        runner.reserve(conn, dict(clip, slot=9))
    report = await runner.run(folder, resume=True)
    assert report["review_required"] == [9]
    assert report["stop_reason"] == "reconciliation"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("rights", "false"),
        ("matched", False),
        ("short", None),
        ("media_key", " "),
        ("duration", 61),
        ("bytes", 20 * 1024**2 + 1),
        ("views", None),
        ("likes", True),
    ],
)
def test_fail_closed(key, value):
    row = next(runner.fixture_candidates(["id"], "handle", "channel", 0))
    assert runner.allowed(row) is None
    assert runner.allowed({**row, key: value})


def test_launch_unavailable(capsys):
    with pytest.raises(SystemExit):
        cli.main(["launch"])
    assert cli.main(["preflight"]) == 0
    assert '"live": "BLOCKED"' in capsys.readouterr().out


async def test_media_identity_collisions_and_rights_exclusions(tmp_path, monkeypatch):
    make = runner.fixture_candidates

    def reused(*args):
        for row in make(*args):
            yield dict(row, media_key="one-reference")

    monkeypatch.setattr(runner, "fixture_candidates", reused)
    observed = await runner.run(tmp_path / "reused", ticks=2)
    assert len(observed["attempts"]) == 1
    assert observed["slots"][1]["duplicates"] == 20
    assert observed["slots"][1]["selection"] is None

    def denied(*args):
        for row in make(*args):
            yield dict(row, rights=False)

    monkeypatch.setattr(runner, "fixture_candidates", denied)
    denied_run = await runner.run(tmp_path / "denied", ticks=1)
    assert denied_run["slots"][0]["excluded"] == 20
    assert not denied_run["attempts"]


async def test_changed_profile_prevents_resume(tmp_path, monkeypatch):
    state = tmp_path / "run"
    first = await runner.run(state, ticks=1)
    plan = tmp_path / "changed.json"
    plan.write_bytes(runner.PROFILE.read_bytes() + b"\n")
    monkeypatch.setattr(runner, "PROFILE", plan)
    with pytest.raises(ValueError, match="changed_manifest"):
        await runner.run(state, resume=True)
    assert runner.inspect(state)["attempts"] == first["attempts"]
