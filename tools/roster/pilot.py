"""Linux operator entry point. Replay is offline. Live execution requires explicit scope."""

import argparse
import json
import os
import runpy
import sys
from pathlib import Path


def main():
    if not __debug__ or not sys.flags.isolated or sys.platform != "linux":
        raise SystemExit("use Linux python -I with assertions enabled")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    os.umask(0o077)
    from tools.roster import runtime

    if (
        len(sys.argv) == 7
        and sys.argv[1] in ("request_roster.py", "dispatch_roster.py")
        and sys.argv[4] == "--worker-fd"
    ):
        runtime.bind(sys.argv[2])
        runtime.configure(sys.argv[3])
        if sys.argv[1] == "request_roster.py":
            from tools.roster import request_roster as stage
        else:
            from tools.roster import dispatch_roster as stage
        stage.main()
        return
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("replay", help="simulate the complete roster cadence offline")
    commands.add_parser("template", help="print disabled checkpoint input examples")
    run = commands.add_parser("run", help="owner-authorized private window")
    run.add_argument("state", type=Path)
    run.add_argument("--approval-sha256", required=True)
    commands.add_parser("snapshot").add_argument("state", type=Path)
    args = parser.parse_args()
    if args.action == "template":
        from tools.roster.replay import offline_window

        with offline_window() as worker:
            plan = worker.read(worker.window / "plan.json")
            plan.update(start=0, deadline=86400, owner_approved=False)
            from tools.roster.schedule import schedule

            scope = worker.read(worker.root / "authorization.json")
            scope.update(
                start=0,
                deadline=86400,
                destination=None,
                bot_id=None,
                downloader_id=None,
                downloader=None,
                production_db=None,
                video_and_audio=False,
                private_delivery=False,
                shared_authority_cutover=False,
                history_reconciled=False,
            )
            print(
                json.dumps(
                    {
                        "window/plan.json": plan,
                        "window/cadence.json": dict(
                            **schedule(0), already_confirmed=2, max_total=9
                        ),
                        "authorization.json": scope,
                    },
                    indent=2,
                )
            )
        return
    if args.action == "replay":
        from tools.roster.replay import replay

        replay()
        return
    runtime.bind(args.state)
    if args.action == "snapshot":
        runtime.configure_snapshot()
        runpy.run_module("tools.roster.snapshot_live", run_name="__main__")
        return
    runtime.configure(args.approval_sha256)
    from tools.roster import cadence

    cadence.main()


if __name__ == "__main__":
    main()
