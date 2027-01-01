"""Private, Linux-only state shared by the scheduler and its one-shot children."""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from tools.roster.schedule import REPO, creators, schedule, validate

state: Path
production: Path
approval_digest: str


def bind(directory):
    global state
    state = Path(directory).resolve(strict=True)
    info = state.stat()
    if (
        not state.is_dir()
        or (state / "window").is_symlink()
        or any(char in str(state) for char in "?#")
    ):
        raise ValueError("invalid state path")
    if state.is_relative_to(REPO) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("use an owner-only state directory outside the checkout")


def authorize():
    window = state / "window"
    if any(os.path.lexists(p / "STOP") for p in (state, window)):
        raise InterruptedError
    data = (state / "authorization.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != approval_digest:
        raise PermissionError("owner scope changed")
    scope = json.loads(data)
    cfg = json.loads((window / "plan.json").read_bytes())
    plan = json.loads((window / "cadence.json").read_bytes())
    validate(cfg, plan)
    if not cfg["start"] <= time.time() < cfg["deadline"] - 10:
        raise InterruptedError
    if (
        scope["mode"] != "private_roster"
        or scope["start"] != cfg["start"]
        or scope["channels"] != cfg["channels"]
        or scope["deadline"] != cfg["deadline"]
        or scope["video_and_audio"] is not True
        or scope["private_delivery"] is not True
        or not isinstance(scope["destination"], int)
        or scope["destination"] >= 0
        or not isinstance(scope["bot_id"], int)
        or scope["bot_id"] <= 0
        or not isinstance(scope["downloader_id"], int)
        or scope["downloader_id"] <= 0
        or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", scope["downloader"])
    ):
        raise PermissionError("owner scope mismatch")
    return scope


def configure(digest):
    global approval_digest, production
    approval_digest = digest
    scope = authorize()
    if (
        scope.get("shared_authority_cutover") is not True
        or scope.get("history_reconciled") is not True
    ):
        raise PermissionError("shared authority cutover not approved")
    catalog = Path(scope["production_db"])
    if not catalog.is_absolute() or not (state / ".env").is_file():
        raise ValueError("missing private configuration")
    production = catalog.resolve(strict=True)
    ledger = state / "live-only.sqlite3"
    if (
        not production.is_file()
        or ledger.is_symlink()
        or not ledger.is_file()
        or ledger.samefile(production)
    ):
        raise ValueError("isolated ledger required")
    from tools.roster.reconciliation import verify_shared_history

    verify_shared_history(ledger, production, scope_id=publication_scope(), capacity=9)
    os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(production)


def configure_snapshot():
    """Resolve existing evidence paths without granting publication authority."""
    global approval_digest, production
    data = (state / "authorization.json").read_bytes()
    scope = json.loads(data)
    path = Path(scope["production_db"])
    if not path.is_absolute():
        raise ValueError("missing production database")
    production = path.resolve(strict=True)
    if not production.is_file():
        raise ValueError("missing production database")
    approval_digest = hashlib.sha256(data).hexdigest()


def publication_scope():
    """The signed owner window has one immutable capacity scope."""
    return "pilot:" + approval_digest[:40]


def item_dir():
    import fcntl

    # The parent passes its locked open file description, held through child exit.
    fd = int(sys.argv[5])
    if not os.path.samestat(os.fstat(fd), (state / "worker.lock").stat()):
        raise PermissionError("missing worker ownership")
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    authorize()
    vid = sys.argv[6]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        raise ValueError("invalid video")
    window = state / "window"
    folder = window / vid
    if folder.resolve() != folder or os.path.lexists(folder / "STOP"):
        raise PermissionError("item blocked")
    shot = json.loads((folder / "owner-item.json").read_bytes())
    idx = shot["slot"]
    if type(idx) is not int or not 1 <= idx <= 7:
        raise ValueError("slot")
    start = json.loads((window / "plan.json").read_bytes())["start"]
    plan = schedule(start)
    creator = creators[plan["order"][idx - 1]]
    listing = json.loads((window / f"list-{idx:03}.json").read_bytes())
    if (
        time.time() < plan["due"][idx - 1]
        or shot["video_id"] != vid
        or shot["channel_id"] != creator["channel_id"]
        or shot["handle"] != creator["handle"]
        or listing["source"] != creator["handle"]
        or shot["playlist"] != listing["videos"]
        or vid not in listing["videos"][:3]
        or not (window / f"settled-{idx:03}.json").is_file()
    ):
        raise PermissionError("item outside slot")
    return folder


def launch_child(script, vid, limit, owner):
    authorize()
    fd = owner.fileno()
    return subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(__file__).with_name("pilot.py")),
            script,
            str(state),
            approval_digest,
            "--worker-fd",
            str(fd),
            vid,
        ],
        check=False,
        timeout=limit,
        pass_fds=(fd,),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
