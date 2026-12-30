"""Deterministic worker exercises using virtual UTC with no allowed socket."""

import json
import socket
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest

pytest.importorskip("fcntl")
from tools import cat_pilot_02 as pilot


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def fail(*args):
        pytest.fail("network use")

    monkeypatch.setattr(socket.socket, "connect", fail)


class Clock:
    def __init__(self, delta=0):
        self.t = pilot.START_FIXTURE + delta

    def now(self):
        return self.t

    def sleep(self, delay):
        self.t += delay


@pytest.fixture
def state(tmp_path):
    folder = tmp_path / "case"
    folder.mkdir(mode=0o700)
    cfg = pilot.plan(pilot.START_FIXTURE)
    with closing(pilot.open_run(folder, cfg, "synthetic", False)) as db:
        db.execute("pragma synchronous=OFF")  # disposable tests only
        yield db, folder


def execute(state, provider=pilot.synthetic, delta=0, gate=lambda: None):
    db, folder = state
    clock = Clock(delta)
    return pilot.run(db, folder, provider, clock.now, clock.sleep, gate, virtual=True)


def test_virtual_day_and_exports(state):
    db, folder = state
    assert execute(state) == "deadline"
    report = pilot.report(db, folder)
    plan = pilot.plan(pilot.START_FIXTURE)
    assert plan["deadline"] == pilot.START_FIXTURE + 86400
    assert plan["attempt_cap"] == 216
    assert plan["retries_total"] == plan["retries_per_slot"] == 0
    assert plan["due_utc"][-1] == pilot.utc(pilot.START_FIXTURE + 86000)
    assert report["observed"] == report["attempts"] == 216
    ticks = db.execute("select * from checks order by slot").fetchall()
    assert [row["started"] - pilot.START_FIXTURE for row in ticks] == list(range(0, 86400, 400))
    assert [row["creator"] for row in ticks] == list(range(9)) * 24
    data = json.loads((folder / "reports/results.json").read_text())
    assert data["mode"] == "synthetic"
    assert data["identities"] == {
        "observations": 2892,
        "unique": 224,
        "historical": 9,
        "new_publications": 215,
        "unknown_time": 0,
        "repeats": 2668,
        "within_page_duplicates": 0,
    }
    assert len(data["creators"]) == 9
    assert all(
        c["scheduled"] == c["ok"] == 24 and c["coverage"] == 1 and c["attempts"] == 24
        for c in data["creators"]
    )
    assert len(data["hours"]) == 24 and all(h["ok"] == h["attempts"] == 9 for h in data["hours"])
    assert data["hours"][0]["new_publications"] == 8 and data["hours"][-1]["new_publications"] == 9
    assert (folder / "reports/hours.csv").exists()
    assert data["resources"]["sample_count"] == 216
    assert all(p.stat().st_size > 0 for p in (folder / "reports").glob("*.csv"))
    assert execute(state) == "deadline"
    assert db.execute("select count(*) from calls").fetchone()[0] == 216


def test_reopen_after_downtime_and_lock(state):
    db, folder = state
    cfg = pilot.plan(pilot.START_FIXTURE)
    with pilot.owner(folder), pytest.raises(BlockingIOError), pilot.owner(folder):
        pass
    with pytest.raises(FileExistsError):
        pilot.open_run(folder, cfg, "synthetic", False)
    with pytest.raises(ValueError):
        pilot.open_run(folder, pilot.plan(pilot.START_FIXTURE + 1), "synthetic", True)
    with closing(pilot.open_run(folder, cfg, "synthetic", True)) as another:
        assert execute((another, folder), delta=400 * 214 + 300) == "deadline"
    assert db.execute("select count(*) from calls").fetchone()[0] == 1
    assert db.execute("select count(*) from checks where state='missed'").fetchone()[0] == 215


def test_process_death_fences_pending_call(state):
    db, folder = state

    def crash(*args):
        raise SystemExit(75)

    with pytest.raises(SystemExit):
        execute(state, crash)
    with closing(
        pilot.open_run(folder, pilot.plan(pilot.START_FIXTURE), "synthetic", True)
    ) as fresh:
        assert execute((fresh, folder), delta=400) == "unresolved_call"
    assert db.execute("select category from calls").fetchall()[0][0] == "unknown"
    assert db.execute("select count(*) from calls").fetchone()[0] == 1


def test_provider_wait_persists_across_restart(state):
    db, folder = state

    def limited(*args):
        return ("throttled", [], False, 1100), 429, 8, 2

    def kill(seconds):
        raise SystemExit

    clock = Clock()
    with pytest.raises(SystemExit):
        pilot.run(db, folder, limited, clock.now, kill, virtual=True)
    assert execute(state, delta=400) == "deadline"
    assert [r[0] for r in db.execute("select state from checks order by slot limit 4")] == [
        "throttled",
        "backoff",
        "backoff",
        "ok",
    ]


def test_one_attempt_per_creator_even_on_transient_failure(state):
    calls = []

    def transient(*args):
        calls.append(args[2]())
        if len(calls) % 2:
            return ("upstream", [], False, 32), 503, 80, 40
        return pilot.synthetic(*args)

    assert execute(state, transient) == "deadline"
    assert calls[1] - calls[0] == 400
    assert len(calls) == 216
    assert state[0].execute("select sum(attempt) from calls").fetchone()[0] == 0


def test_outage_and_stop(state):
    def slow(*args):
        raise TimeoutError("secret")

    assert execute(state, slow) == "provider_outage"
    assert state[0].execute("select count(*) from calls").fetchone()[0] == 3
    assert b"secret" not in (state[1] / "checks.sqlite").read_bytes()


@pytest.mark.parametrize(
    ("code", "label"),
    [
        (403, "access"),
        (429, "throttled"),
        (404, "unavailable"),
        (302, "rejected"),
        (500, "upstream"),
        (200, "schema"),
    ],
)
def test_response_classes(code, label):
    assert pilot.decode(code, b"{}", pilot.roster()[0], 0, 0)[0] == label


def test_retry_dates_and_bad_identity():
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    date = format_datetime(stamp + timedelta(seconds=80), usegmt=True)
    assert pilot.retry_after(date, stamp.timestamp()) == 80
    assert pilot.retry_after("garbage", 0) == 86400
    assert pilot.retry_after("120", 0) == 120
    result = pilot.decode(403, b'{"error":{"errors":[{"reason":"quotaExceeded"}]}}', "", 0, 0)
    assert result[0] == "quota"
    assert (
        pilot.decode(200, b'{"items":[{"snippet":{"videoOwnerChannelId":"other"}}]}', "a", 0, 0)[0]
        == "owner_mismatch"
    )


def test_duplicate_observation_and_unknown_time(state):
    db, _ = state

    def listing(*args):
        return ("ok", [("a", None), ("a", None)], True, 0), 200, 0, 10

    assert execute(state, listing) == "identity_conflict"
    assert db.execute("select count(*) from observations").fetchone()[0] == 1
    assert db.execute("select kind from observations").fetchone()[0] == "unknown_time"


def test_stop_and_clearance_loss(state):
    db, folder = state
    (folder / "STOP").touch()
    assert execute(state) == "operator"
    assert db.execute("select count(*) from calls").fetchone()[0] == 0


def test_revocation_prevents_request(state):
    def revoked():
        raise pilot.Refused

    assert execute(state, gate=revoked) == "authorization"
    assert not state[0].execute("select 1 from calls").fetchone()


def test_expiry_and_no_clock_reset(state):
    assert execute(state, delta=86400) == "deadline"
    assert execute(state, delta=0) == "deadline"
    assert not state[0].execute("select 1 from calls").fetchone()


def test_no_live_activation(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "APPROVAL", tmp_path / "absent")
    for mode in ("live", "resume", "results", "status", "check-approval"):
        monkeypatch.setattr(sys, "argv", ["pilot", mode])
        with pytest.raises((OSError, ValueError)):
            pilot.main()


def test_key_stays_out_of_url_and_no_redirects(tmp_path, monkeypatch):
    cfg = pilot.plan(pilot.START_FIXTURE)
    monkeypatch.setattr(pilot, "APPROVAL", tmp_path)
    monkeypatch.setattr(pilot, "clearance", lambda now: {"plan": cfg})
    key_path = tmp_path / "api-key"
    secret = "X" * 30
    key_path.write_text(secret)
    key_path.chmod(0o600)
    recorded = []

    class Transport:
        status = 302

        def __init__(self, host, **kwargs):
            assert host == pilot.HOST

        def request(self, method, path, headers):
            assert method == "GET" and secret not in path
            assert secret in headers.values()
            assert path.startswith("/youtube/v3/playlistItems?")
            assert "maxResults=30" in path and "pageToken=" not in path
            recorded.append(method)

        def getresponse(self):
            return self

        def getheader(self, key):
            return None

        def read(self, limit):
            return b"{}"

        def close(self):
            pass

    monkeypatch.setattr(pilot.http.client, "HTTPSConnection", Transport)
    response = pilot.request(pilot.roster()[0], tmp_path, lambda: pilot.START_FIXTURE)
    assert recorded == ["GET"] and response[0][0] == "rejected"
    assert secret not in str(response)
    with pytest.raises(pilot.Refused):
        pilot.request(pilot.roster()[0], tmp_path, lambda: pilot.START_FIXTURE + 125)
    assert recorded == ["GET"]


def test_time_regression(state):
    db, _folder = state
    with db:
        db.execute("update config set watermark=?", (pilot.START_FIXTURE + 60,))
    assert execute(state) == "clock_regression"
    assert not db.execute("select 1 from calls").fetchone()


def test_content_constraint_and_empty_page():
    assert pilot.decode(200, b'{"items":[]}', "", 0, 0)[0] == "ok"
    assert pilot.decode(200, b'{"items":[],"nextPageToken":"redacted"}', "", 0, 0)[2]
    items = [{}] * 31
    assert pilot.decode(200, json.dumps({"items": items}), "", 0, 0)[0] == "schema"


def test_recovery_skips_expired_checks(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir(mode=0o700)
    cfg = pilot.plan(pilot.START_FIXTURE)
    clock = Clock()

    def kill(seconds):
        raise SystemExit(75)

    with closing(pilot.open_run(folder, cfg, "synthetic", False)) as db, pytest.raises(SystemExit):
        pilot.run(db, folder, pilot.synthetic, clock.now, kill, virtual=True)
    with closing(pilot.open_run(folder, cfg, "synthetic", True)) as db:
        db.execute("pragma synchronous=OFF")
        assert execute((db, folder), delta=pilot.STEP * 3) == "deadline"
        positions = [x[0] for x in db.execute("select slot from calls order by slot")]
        assert positions == [0, *range(3, 216)]
        assert (
            db.execute("select count(*) from observations where kind='historical'").fetchone()[0]
            == 9
        )


def test_gate_receipts_and_expiry(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(pilot, "APPROVAL", tmp_path)
    fake = {
        "plan": pilot.plan(pilot.START_FIXTURE),
        "uid": 1001,
        "issue": 51,
        "decision": "AUTHORIZED CAT-PILOT-02 ONLY",
    }
    key = "owner_launch"
    for label in ("provider_determination", key, "retention_review", "terms_review"):
        receipt = tmp_path / label
        receipt.write_bytes(b"fixture only")
        fake[label] = pilot.hashlib.sha256(receipt.read_bytes()).hexdigest()
    (tmp_path / "authorization.json").write_text(json.dumps(fake))
    original = pilot.Path.stat

    def trusted(path, *args, **kwargs):
        st = original(path, *args, **kwargs)
        return SimpleNamespace(st_uid=0, st_mode=st.st_mode & ~0o022, st_size=st.st_size)

    # Only mock the root trust boundary. No keys, URLs or calls in this test.
    monkeypatch.setattr(pilot.os, "getuid", lambda: 1001)
    monkeypatch.setattr(pilot.Path, "stat", trusted)
    monkeypatch.setattr(pilot, "INSTALL", pilot.Path(pilot.__file__).resolve())
    monkeypatch.setattr(pilot, "synced", lambda: False)
    with pytest.raises(ValueError, match="unsynchronized_clock"):
        pilot.clearance(pilot.START_FIXTURE)
    monkeypatch.setattr(pilot, "synced", lambda: True)
    assert pilot.clearance(pilot.START_FIXTURE) == fake
    with pytest.raises(ValueError):
        pilot.clearance(pilot.START_FIXTURE + 86400)
    with pytest.raises(ValueError):
        pilot.clearance(pilot.START_FIXTURE + 2 * pilot.DAY, reading=True)
    (tmp_path / key).write_bytes(b"withdrawn")
    with pytest.raises(ValueError):
        pilot.clearance(pilot.START_FIXTURE)


def test_status_is_read_only_and_purge_latches(state, monkeypatch, capsys):
    db, folder = state
    cfg = pilot.plan(pilot.START_FIXTURE)
    monkeypatch.setattr(pilot, "LIVE", folder)
    monkeypatch.setattr(pilot, "clearance", lambda now, reading: {"plan": cfg})
    with db:
        db.execute("update config set mode='live'")
    monkeypatch.setattr(sys, "argv", ["pilot", "status"])
    assert pilot.main() == 0
    assert json.loads(capsys.readouterr().out)["states"] == {"scheduled": 216}
    assert db.execute("select count(*) from calls").fetchone()[0] == 0
    db.close()
    monkeypatch.setattr(sys, "argv", ["pilot", "purge"])
    assert pilot.main() == 0
    assert not (folder / "checks.sqlite").exists() and (folder / "STOP").exists()


def test_single_page_duplicate_accounting(state):
    db, folder = state

    def duplicate(channel, folder, now):
        parsed, _, _, _ = pilot.synthetic(channel, folder, now)
        return ("ok", [parsed[1][0], parsed[1][0]], True, 0), 200, 0, 0

    execute(state, duplicate)
    summary = pilot.report(db, folder)
    assert summary["identities"]["within_page_duplicates"] == 216
    assert summary["identities"]["unique"] == 9


def test_seven_second_late_start_with_virtual_clock(state):
    db, folder = state
    clock = Clock(7)
    assert (
        pilot.run(db, folder, pilot.synthetic, clock.now, clock.sleep, virtual=True) == "deadline"
    )
    assert db.execute("select started-due from checks where slot=0").fetchone()[0] == 7
    assert db.execute("select started-due from checks where slot=1").fetchone()[0] == 0


def test_one_hour_ticket_cannot_authorize_day(state):
    db, _ = state
    original = pilot.plan(pilot.START_FIXTURE)
    original.update(slots=9, spacing=400, deadline=pilot.START_FIXTURE + 3600)
    with db:
        db.execute("update config set plan=?", (json.dumps(original),))
    with pytest.raises(ValueError, match="invalid_schedule"):
        execute(state)
    assert db.execute("select count(*) from calls").fetchone()[0] == 0


def test_last_slot_honors_exclusive_limit(state):
    db, _ = state
    assert execute(state, delta=86000) == "deadline"
    assert [r[0] for r in db.execute("select slot from calls")] == [215]
    assert execute(state, delta=86400) == "deadline"
    assert db.execute("select count(*) from calls").fetchone()[0] == 1


def test_local_approval_check_never_dispatches(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pilot, "LIVE", tmp_path)
    monkeypatch.setattr(pilot, "clearance", lambda now: {"plan": pilot.plan(pilot.START_FIXTURE)})
    monkeypatch.setattr(pilot.time, "time", lambda: pilot.START_FIXTURE - 60)
    monkeypatch.setattr(pilot, "read_key", lambda: None)
    monkeypatch.setattr(sys, "argv", ["pilot", "check-approval"])
    assert pilot.main() == 0
    data = json.loads(capsys.readouterr().out)
    assert data["checks"] == data["attempt_cap"] == 216 and data["provider_requests"] == 0
    assert not list(tmp_path.iterdir())
    (tmp_path / "STOP").touch()
    with pytest.raises(pilot.Refused):
        pilot.main()


def test_live_process_observer_stops_at_24h_and_never_opens_log(tmp_path, monkeypatch):
    from io import StringIO

    from tools import cat_pilot_02_health as health

    clock = [0]

    def advance(t):
        clock[0] += t

    def metrics(proc, identity):
        return {"stdout_inode": 42, "stdout_bytes": clock[0], "process_cpu_s": clock[0] / 100}

    monkeypatch.setattr(health, "sample", metrics)
    stream = StringIO()
    assert health.monitor(tmp_path, "birth", stream, lambda: clock[0], advance) == "deadline"
    records = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert len(records) == 1441 and records[-1]["elapsed_s"] == 86400
    assert records[1]["stdout_growth_bytes"] == 60 and records[1]["cpu_pct_one_core"] == 1
    assert records[0]["mode"] == "telegram_process_only"


def test_recycled_pid_ends_process_observer(monkeypatch, tmp_path):
    from io import StringIO

    from tools import cat_pilot_02_health as health

    def gone(*args):
        raise ProcessLookupError

    monkeypatch.setattr(health, "sample", gone)
    target = StringIO()
    assert health.monitor(tmp_path, "original", target) == "process_lost"
    assert len(target.getvalue().splitlines()) == 1
