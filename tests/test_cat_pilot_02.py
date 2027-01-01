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

    # Hosted Linux supplies Python through the runner tool cache.
    monkeypatch.setattr(pilot, "RUNTIME", pilot.Path(sys.executable))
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
    assert report["observed"] == 207 and report["attempts"] == 216
    ticks = db.execute("select * from checks order by slot").fetchall()
    assert [row["started"] - pilot.START_FIXTURE for row in ticks] == list(range(0, 86400, 400))
    assert [row["creator"] for row in ticks] == list(range(9)) * 24
    data = json.loads((folder / "reports/results.json").read_text())
    assert data["mode"] == "synthetic"
    assert data["state"] == "COMPLETED"
    assert "identities" not in data
    assert [c["channel_id"] for c in data["creators"]] == pilot.roster()
    assert all(
        c["scheduled"] == c["attempts"] == 24 and c["ok"] == 23 and "rank" not in c
        for c in data["creators"]
    )
    assert len(data["hours"]) == 24 and all(
        h["attempts"] == 9 and "new_publications" not in h for h in data["hours"]
    )
    assert data["hours"][0]["resolved"] == 9
    assert db.execute("select count(*) from uploads").fetchone()[0] == 9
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
        "resolved",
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


def test_channel_isolation_and_unknown_time(state):
    db, _ = state

    def listing(*args):
        return ("ok", [("a", None), ("a", None)], True, 0), 200, 0, 10

    assert execute(state, listing) == "deadline"
    assert db.execute("select count(*) from observations").fetchone()[0] == 216
    assert db.execute("select kind from observations").fetchone()[0] == "unknown_time"


def test_stop_and_authorization_loss(state):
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
        monkeypatch.setattr(
            sys,
            "argv",
            ["pilot", mode, "--mode", "metadata"]
            if mode in ("live", "resume")
            else ["pilot", mode],
        )
        with pytest.raises((OSError, ValueError)):
            pilot.main()


def test_key_stays_out_of_url_and_no_redirects(tmp_path, monkeypatch):
    cfg = pilot.plan(pilot.START_FIXTURE)
    monkeypatch.setattr(pilot, "APPROVAL", tmp_path)
    monkeypatch.setattr(pilot, "authorization", lambda now: {"plan": cfg})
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
            assert (
                path.startswith("/youtube/v3/playlistItems?") and "playlistId=returned-id" in path
            )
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
    response = pilot.request(
        pilot.roster()[0],
        tmp_path,
        lambda: pilot.START_FIXTURE,
        "returned-id",
        lambda: None,
        pilot.START_FIXTURE,
    )
    assert recorded == ["GET"] and response[0][0] == "rejected"
    assert secret not in str(response)
    with pytest.raises(pilot.Refused):
        pilot.request(
            pilot.roster()[0],
            tmp_path,
            lambda: pilot.START_FIXTURE + 125,
            "returned-id",
            lambda: None,
            pilot.START_FIXTURE,
        )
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


def test_owner_only_authorization_and_expiry(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(pilot, "APPROVAL", tmp_path)
    fake = {
        "plan": pilot.plan(pilot.START_FIXTURE),
        "uid": 1001,
        "decision": "AUTHORIZE METADATA ONLY",
    }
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
        pilot.authorization(pilot.START_FIXTURE)
    monkeypatch.setattr(pilot, "synced", lambda: True)
    assert pilot.authorization(pilot.START_FIXTURE) == fake
    with pytest.raises(ValueError):
        pilot.authorization(pilot.START_FIXTURE + 86400)
    with pytest.raises(ValueError):
        pilot.authorization(pilot.START_FIXTURE + 2 * pilot.DAY, reading=True)
    for field, value in (("decision", "AUTHORIZE PUBLICATION ONLY"), ("uid", 1002)):
        (tmp_path / "authorization.json").write_text(json.dumps({**fake, field: value}))
        with pytest.raises(ValueError):
            pilot.authorization(pilot.START_FIXTURE)
    (tmp_path / "authorization.json").unlink()
    with pytest.raises(OSError):
        pilot.authorization(pilot.START_FIXTURE)


def test_status_is_read_only_and_purge_latches(state, monkeypatch, capsys):
    db, folder = state
    cfg = pilot.plan(pilot.START_FIXTURE)
    monkeypatch.setattr(pilot, "LIVE", folder)
    monkeypatch.setattr(pilot, "authorization", lambda now, reading: {"plan": cfg})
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

    def duplicate(*args):
        parsed, _, _, _ = pilot.synthetic(*args)
        if parsed[0] == "resolved":
            return parsed, 200, 0, 0
        return ("ok", [parsed[1][0], parsed[1][0]], True, 0), 200, 0, 0

    execute(state, duplicate)
    pilot.report(db, folder)
    creators = json.loads((folder / "reports/results.json").read_text())["creators"]
    assert all(c["within_page_duplicates"] == 23 and c["unique"] == 1 for c in creators)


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
    monkeypatch.setattr(
        pilot, "authorization", lambda now: {"plan": pilot.plan(pilot.START_FIXTURE)}
    )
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


def test_channel_contract_and_opaque_playlist(tmp_path, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    channel = pilot.roster()[0]
    items = [{"id": channel, "contentDetails": {"relatedPlaylists": {"uploads": "opaque-ID"}}}]
    raw = json.dumps({"items": items})
    assert pilot.decode(200, raw, channel, 0, 0, resolving=True)[:2] == ("resolved", "opaque-ID")
    assert pilot.decode(200, raw, pilot.roster()[1], 0, 0, resolving=True)[0] == "owner_mismatch"
    assert pilot.decode(200, b'{"items":[]}', channel, 0, 0, resolving=True)[0] == "owner_mismatch"
    items[0]["contentDetails"]["relatedPlaylists"]["uploads"] = "bad/url"
    assert (
        pilot.decode(200, json.dumps({"items": items}), channel, 0, 0, resolving=True)[0]
        == "schema"
    )
    calls = []

    class Transport:
        status = 200

        def __init__(self, host, **kwargs):
            assert host == "www.googleapis.com"

        def request(self, method, path, headers):
            url = urlsplit(path)
            calls.append(url.path)
            params = parse_qs(url.query)
            if len(calls) == 1:
                assert params["id"] == [channel] and params["part"] == ["contentDetails"]
            else:
                assert params["playlistId"] == ["opaque-ID"] and params["maxResults"] == ["30"]

        def getresponse(self):
            return self

        def getheader(self, name):
            return None

        def read(self, limit):
            assert limit == pilot.MAX_BODY + 1
            return raw.encode() if len(calls) == 1 else b'{"items":[]}'

        def close(self):
            pass

    monkeypatch.setattr(pilot.http.client, "HTTPSConnection", Transport)
    monkeypatch.setattr(pilot, "read_key", lambda: "x" * 25)
    clock = Clock()
    parsed, *_ = pilot.request(channel, tmp_path, clock.now, None, lambda: None, clock.now())
    assert (
        pilot.request(channel, tmp_path, clock.now, parsed[1], lambda: None, clock.now())[0][0]
        == "ok"
    )
    assert calls == ["/youtube/v3/channels", "/youtube/v3/playlistItems"]


def test_resource_fence_and_failure_state(state, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        pilot.shutil, "disk_usage", lambda folder: SimpleNamespace(free=256 * 1024**2 - 1)
    )
    assert execute(state) == "disk_pressure"
    assert not state[0].execute("select 1 from calls").fetchone()
    assert pilot.lifecycle("disk_pressure", False) == "FAILED"


def test_revoke_key_before_dispatch(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "APPROVAL", tmp_path)
    clock = Clock()
    with pytest.raises(pilot.Refused):
        pilot.request(pilot.roster()[0], tmp_path, clock.now, None, lambda: None, clock.now())


def test_stop_states():
    assert pilot.lifecycle(None, False) == "RUNNING"
    assert pilot.lifecycle("operator", False) == "STOPPED"
    assert pilot.lifecycle("deadline", False) == "STOPPED"
    assert pilot.lifecycle("deadline", True) == "COMPLETED"


def test_resolution_checkpoint_prevents_repeated_lookup(state):
    db, folder = state
    clock = Clock()

    def crash(seconds):
        raise SystemExit

    with pytest.raises(SystemExit):
        pilot.run(db, folder, pilot.synthetic, clock.now, crash, virtual=True)

    def inspect(*args):
        assert args[3] == "fixture-0"
        return ("quota", [], False, 0), 403, 0, 0

    with closing(
        pilot.open_run(folder, pilot.plan(pilot.START_FIXTURE), "synthetic", True)
    ) as resumed:
        assert execute((resumed, folder), inspect, delta=3600) == "quota"
        assert resumed.execute("select count(*) from calls").fetchone()[0] == 2


def test_preflight_reports_actual_readiness(monkeypatch, capsys):
    monkeypatch.setattr(pilot, "synced", lambda: True)
    monkeypatch.setattr(sys, "argv", ["pilot", "preflight"])
    monkeypatch.setattr(pilot, "ready", lambda: None)
    assert pilot.main() == 0
    assert json.loads(capsys.readouterr().out)["state"] == "READY"

    def missing():
        raise FileNotFoundError

    monkeypatch.setattr(pilot, "ready", missing)
    assert pilot.main() == 2
    assert json.loads(capsys.readouterr().out)["state"] == "TECHNICAL_BLOCKED"


def test_response_budget(monkeypatch, tmp_path):
    class Response:
        status = 200

        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return self

        def getheader(self, name):
            return None

        def read(self, limit):
            return b"x" * limit

        def close(self):
            pass

    monkeypatch.setattr(pilot.http.client, "HTTPSConnection", Response)
    monkeypatch.setattr(pilot, "read_key", lambda: "x" * 24)
    clock = Clock()
    result = pilot.request(pilot.roster()[0], tmp_path, clock.now, None, lambda: None, clock.now())
    assert result[0][0] == "oversize" and result[-1] == pilot.MAX_BODY + 1


def test_private_live_report_excludes_fixture_analytics(state):
    db, folder = state
    execute(state)
    with db:
        db.execute("update config set mode='live'")
    pilot.report(db, folder)
    data = json.loads((folder / "reports/results.json").read_text())
    for creator in data["creators"]:
        assert {
            "unique",
            "rank",
            "repeats",
            "new_publications",
            "median_age_at_first_detection_s",
        }.isdisjoint(creator)
    assert "identities" not in data and "machine" not in data["plan"]


def test_resource_limits_do_not_extend_window(state):
    db, _folder = state
    assert execute(state, delta=pilot.DAY - 15) == "deadline"
    assert not db.execute("select 1 from calls").fetchone()
    assert pilot.lifecycle("deadline", False) == "STOPPED"
