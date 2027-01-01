"""Read-only Linux sampler for one existing polling process. Never opens message logs."""

import argparse
import fcntl
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

SECONDS = 86400
INTERVAL = 60


def sample(proc, expected_start):
    # /proc stat starts with a PID and a parenthesized comm, possibly with spaces.
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    if fields[19] != expected_start or fields[0] in ("X", "Z"):
        raise ProcessLookupError
    stats = (proc / "fd/1").stat()
    memory = {
        k: int(v.split()[0])
        for k, v in (l.split(":", 1) for l in Path("/proc/meminfo").read_text().splitlines())
        if k in {"MemAvailable", "SwapTotal", "SwapFree"}
    }
    return {
        "rss_kib": int(fields[21]) * os.sysconf("SC_PAGE_SIZE") // 1024,
        "process_cpu_s": (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"),
        "available_kib": memory["MemAvailable"],
        "swap_used_kib": memory["SwapTotal"] - memory["SwapFree"],
        "stdout_bytes": stats.st_size,
        "stdout_inode": stats.st_ino,
        "threads": int(fields[17]),
    }


def monitor(proc, identity, stream, clock=time.monotonic, pause=time.sleep):
    start = clock()
    previous = None
    index = 0
    while True:
        seconds = start + index * INTERVAL - clock()
        if seconds > 0:
            pause(seconds)
        elapsed = clock() - start
        row = {
            "utc": datetime.now(UTC).isoformat(),
            "elapsed_s": round(elapsed, 3),
            "mode": "telegram_process_only",
        }
        if elapsed >= SECONDS:
            row["status"] = "deadline"
        else:
            try:
                current = sample(proc, identity)
                row.update(current, status="running")
                if previous:
                    last, prev = previous
                    row["cpu_pct_one_core"] = round(
                        100 * (current["process_cpu_s"] - prev["process_cpu_s"]) / (elapsed - last),
                        3,
                    )
                    growth = current["stdout_bytes"] - prev["stdout_bytes"]
                    row["stdout_growth_bytes"] = (
                        growth
                        if growth >= 0 and prev["stdout_inode"] == current["stdout_inode"]
                        else None
                    )
                previous = (elapsed, current)
            except (OSError, ValueError, IndexError):
                row["status"] = "process_lost"
        print(json.dumps(row), file=stream, flush=True)
        if row["status"] != "running":
            return row["status"]
        index = int(elapsed // INTERVAL) + 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pid_file", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    pid = int(args.pid_file.read_text())
    if pid <= 1:
        raise ValueError("poller required")
    proc = Path("/proc") / str(pid)
    identity = (proc / "stat").read_text().rsplit(")", 1)[1].split()[19]
    if (
        b"--bot" not in (proc / "cmdline").read_bytes().split(b"\0")
        or proc.stat().st_uid != os.getuid()
    ):
        raise ValueError("unexpected poller")
    args.folder.mkdir(mode=0o700, exist_ok=True)
    if (
        args.folder.is_symlink()
        or args.folder.stat().st_uid != os.getuid()
        or args.folder.stat().st_mode & 0o077
    ):
        raise ValueError("private output required")
    with (args.folder / "sampler.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with (args.folder / "health.jsonl").open("x") as stream:
            return 0 if monitor(proc, identity, stream) == "deadline" else 2


if __name__ == "__main__":
    raise SystemExit(main())
