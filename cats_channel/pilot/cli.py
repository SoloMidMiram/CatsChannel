"""Private, explicitly offline commands for CAT-PILOT-01."""

import argparse
import asyncio
import json
from pathlib import Path


def main(args):
    p = argparse.ArgumentParser(prog="cats-channel pilot", description=__doc__, allow_abbrev=False)
    options = p.add_subparsers(dest="operation", required=True)
    options.add_parser("preflight")
    for mode in ("rehearse", "status", "report", "stop"):
        action = options.add_parser(mode, allow_abbrev=False)
        action.add_argument("--state-dir", type=Path, required=True)
        if mode == "rehearse":
            action.add_argument("--resume", action="store_true")
            action.add_argument("--ticks", type=int, default=54)
    a = p.parse_args(args)
    from .runner import inspect, manifest, run

    if a.operation == "preflight":
        print(
            json.dumps(
                {
                    "live": "BLOCKED",
                    "fixture": manifest(),
                    "missing": [
                        "provider_clearance",
                        "media_rights",
                        "host_qualification",
                        "private_pilot_destination",
                        "signed_launch",
                    ],
                },
                indent=2,
            )
        )
        return 0
    if a.operation == "rehearse":
        report = asyncio.run(run(a.state_dir, resume=a.resume, ticks=a.ticks))
    else:
        report = inspect(a.state_dir, stop=a.operation == "stop")
    if a.operation != "report":
        report = {
            "mode": "offline_only",
            "run_id": report["run_id"],
            "slots": len(report["slots"]),
            "confirmed": sum(x["status"] == "confirmed" for x in report["attempts"]),
            "stop": report["stop_reason"],
            "stop_requested": report.get("stop_requested", False),
            "review_required": report["review_required"],
            "live_sends": 0,
        }
    print(json.dumps(report, indent=2))
    if a.operation == "rehearse" and report["stop"] not in (None, "deadline"):
        return 2
    return 0
