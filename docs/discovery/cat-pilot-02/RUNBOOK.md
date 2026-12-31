# CAT-PILOT-02 owner runbook

Use the [launch checklist](DAY.md) and [operating risks](CLEARANCE.md).
The metadata process uses only the Linux Python 3.11 standard library and the fixed roster.

## Offline rehearsal

From the reviewed checkout run without credentials. A fresh directory is required.
The clock advances virtually. Expect 216 reservations, nine resolutions and 207 pages.

```bash
private=$(mktemp -d)
/usr/bin/python3.11 -I -S -B tools/cat_pilot_02.py fixture "$private/offline"
uv run --frozen pytest -q tests/test_cat_pilot_02.py tests/test_pilot_qualification.py
```

## Proposed approved installation

A dedicated, root-controlled source tree must contain just the following files.
On the destination host, the administrator can install them **after** source
acceptance. Use a reviewed bundle transferred to a private, untracked location.
Do not install under the running bot or copy the bot environment.

```bash
set -eu
umask 077
pin=${PIN:?set PIN to the reviewed full Git commit}
test ! -e /opt/cats-pilot-02
test ! -e /var/lib/cats-pilot-02
test ! -e /etc/cats-pilot-02
test "$(/usr/bin/timedatectl show --property=NTPSynchronized --value)" = yes
if ! getent passwd catsmeta02 >/dev/null; then
  useradd --system --user-group --no-create-home --shell /usr/sbin/nologin catsmeta02
fi
test "$(id -gn catsmeta02)" = catsmeta02
test "$(id -u catsmeta02)" -ne 0
install -d -o root -g root -m 755 /opt/cats-pilot-02
install -d -o root -g root -m 755 /opt/cats-pilot-02/tools /opt/cats-pilot-02/docs /opt/cats-pilot-02/docs/discovery /opt/cats-pilot-02/docs/discovery/cat-pilot-01
git show "$pin:tools/cat_pilot_02.py" > /opt/cats-pilot-02/tools/cat_pilot_02.py
git show "$pin:docs/discovery/cat-pilot-01/plan.json" > /opt/cats-pilot-02/docs/discovery/cat-pilot-01/plan.json
chmod 0444 /opt/cats-pilot-02/tools/cat_pilot_02.py /opt/cats-pilot-02/docs/discovery/cat-pilot-01/plan.json
install -d -m 0750 -o root -g catsmeta02 /etc/cats-pilot-02
install -d -m 0700 -o catsmeta02 -g catsmeta02 /var/lib/cats-pilot-02
cd /opt/cats-pilot-02
sha256sum --check <<'PIN'
c378f855dc32a0f35e7b299e00ef7a6d0c599979cfea9a4fce995e930468f1f1  tools/cat_pilot_02.py
66d4ad60c2d97f29a71cd6964985589e787e3d2742fced25a1ae2db769ea148d  docs/discovery/cat-pilot-01/plan.json
ca969be9adfbddc0a593745da84da0348a4c2baf849daae18806a344708934c4  /usr/bin/python3.11
PIN
```

Require a new unshared unprivileged user/group, local encrypted state with working
flock and SQLite sync semantics, no state-volume backups or snapshots, working Linux
procfs, systemd and timedatectl. The worker must be able to read the host clock.
Enforce the authorized external route and restrict the provider project and key to
the approved endpoint, egress and budget. A single actor owns this state directory.
Use a dedicated root-managed credential delivery procedure. Keep the restricted key
at `/etc/cats-pilot-02/api-key`, service-user owned and mode 0400. Use a dedicated short-lived
credential. No token in a command, log, environment variable or ticket. Check
MemAvailable, swap-in/out, CPU, filesystem and DB health before start. Defer on
pressure. The worker fences new checks below 256 MiB filesystem free.

### Owner authorization

Set START to the owner's exact UTC Unix second. Confirm the calculated UTC deadline,
UID, host, code, Python, roster, operation, network routes and budget. Run as root
on the target Linux host after installation. Review the printed proposal before
creating the activation record. Only the owner performs the second block.

```bash
: "${START:?choose the UTC start in Unix seconds}"
cd /etc/cats-pilot-02
umask 077
/usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py proposal "$START" > proposal.json
cat proposal.json
```

```bash
/usr/bin/python3.11 -I -S -B - <<'PY'
import json, os, pwd
from pathlib import Path
worker = pwd.getpwnam("catsmeta02")
plan = json.loads(Path("/etc/cats-pilot-02/proposal.json").read_bytes())
ticket = {"plan": plan, "uid": worker.pw_uid, "decision": "AUTHORIZE METADATA ONLY"}
with Path("/etc/cats-pilot-02/authorization.json").open("x") as stream:
    os.fchown(stream.fileno(), 0, worker.pw_gid)
    os.fchmod(stream.fileno(), 0o440)
    json.dump(ticket, stream)
PY
```

The root-controlled file binds one mode and one immutable plan. Any change
invalidates resume. Keep it until reporting ends unless revoking the run.
Preflight and check-approval are local only. Expect READY during T−300 to
T+103 on a prepared host. Resolve TECHNICAL_BLOCKED before attempting launch.

```bash
runuser -u catsmeta02 -- /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py preflight
runuser -u catsmeta02 -- /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py check-approval
```

### Lifecycle and exact launch pin

Before running the worker, test supervision and install independent persistent
expiry enforcement. Mandatory purge target is T+48 h or earlier. Require a tested
external revocation procedure for clock outages and encrypted key destruction on
offline hosts. No persistent poller, autostart, production restart or cron entry.
The pilot application deadline is exclusive at T+24 h. The unit lifetime is a
secondary fuse. A resume reuses the originally stored UTC deadline.

Only after the above conditions pass, the privileged operator runs the following once
from five minutes before T through T + 103 seconds. The command accepts no target,
media option or arbitrary URL.

```bash
/usr/bin/systemd-run --unit=cats-pilot-02 --uid=catsmeta02 --gid=catsmeta02 --property=Type=exec --property=Restart=no --property=RuntimeMaxSec=86800 --property=TimeoutStopSec=20 --property=UMask=0077 --property=MemoryMax=128M --property=TasksMax=8 --property=CPUQuota=20% --property=IPAccounting=yes --property=CPUAccounting=yes --property=IOAccounting=yes --property=MemoryAccounting=yes --property=NoNewPrivileges=yes --property=ProtectSystem=strict --property=ProtectHome=yes --property=PrivateTmp=yes --property=LimitCORE=0 --property=ReadWritePaths=/var/lib/cats-pilot-02 --property=RestrictAddressFamilies="AF_UNIX AF_INET AF_INET6" --working-directory=/var/lib/cats-pilot-02 /usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py live --mode metadata
```

No command was authorized or executed against a live provider during preparation.
The root trust boundary blocks a live start from a checkout. Qualification has no
automatic retry of a rejected credential and no fallback provider.

### Supervise and recover

```bash
systemctl show cats-pilot-02.service -p ActiveState -p Result -p CPUUsageNSec -p MemoryPeak -p IPIngressBytes -p IPEgressBytes -p IOReadBytes -p IOWriteBytes
runuser -u catsmeta02 -- /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py status
```

Check after the first slot and at each hourly boundary. Capture systemd counters before the
transient unit disappears, summing separate service lifetimes on resume. Mark
unsupported counters unknown. Inspect late, limited, failed, pending and unknown
checks privately. After normal exit read `/var/lib/cats-pilot-02/reports/results.json`
and its five adjacent CSV files. Exit 2 includes partial evidence, gated preflight
failures and safe aborts. Do not pipe raw service environments, request headers
or secrets into incident logs.

A process crash releases the file lock. Check the original UTC plan, marker,
clock, authority and SQLite integrity before recovery. Never reset the activation
file. Only to recover a crashed worker under an unexpired unchanged approval, run
this same pinned invocation with resume. The missed-slot policy consumes missed
checks. An unresolved network call requires investigation and stops dispatch.

```bash
/usr/bin/systemd-run --unit=cats-pilot-02 --uid=catsmeta02 --gid=catsmeta02 --property=Type=exec --property=Restart=no --property=RuntimeMaxSec=86800 --property=TimeoutStopSec=20 --property=UMask=0077 --property=MemoryMax=128M --property=TasksMax=8 --property=CPUQuota=20% --property=IPAccounting=yes --property=CPUAccounting=yes --property=IOAccounting=yes --property=MemoryAccounting=yes --property=NoNewPrivileges=yes --property=ProtectSystem=strict --property=ProtectHome=yes --property=PrivateTmp=yes --property=LimitCORE=0 --property=ReadWritePaths=/var/lib/cats-pilot-02 --property=RestrictAddressFamilies="AF_UNIX AF_INET AF_INET6" --working-directory=/var/lib/cats-pilot-02 /usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py resume --mode metadata
```

Never use resume to clear an operator stop, rejection, quota, outage, authorization
failure, pending request or clock fault. To regenerate reports after termination
within the read window and with continued approval use
`runuser -u catsmeta02 -- /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py results`.
Read-only status and report access require the current approval. Responses use
the same plan and access time gates. A stopped directory remains closed.

### Emergency stop, rollback and expiry

For imminent harm or revocation disable the dedicated API credential immediately
and close egress. Mark the private state and stop only this unit. An in-flight
call may already have reached the provider. Never replay a pending reservation.

```bash
touch /var/lib/cats-pilot-02/STOP
systemctl stop cats-pilot-02.service
runuser -u catsmeta02 -- /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py purge
```

If the transient unit has already unloaded, verify the host lock is available and
run purge. Purge removes this worker's named SQLite files and reports and retains
the STOP latch. Revoke the API credential, remove the key and authorization,
delete all private copies, and verify absence. Keep the encrypted state excluded
from backup. Suppress restored access, destroy the volume key and document a
sanitized deletion receipt. Remove the isolated installation after revocation.
Never roll back the bot or its database for this exercise. Rehearsal data and
the #64 worktree are independent.
