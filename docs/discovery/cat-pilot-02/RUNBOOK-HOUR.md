> **Archived proposal.** Superseded for CAT-PILOT-02. Use the [owner runbook](RUNBOOK.md) and [current scope](CLEARANCE.md).

# CAT-PILOT-02 · one-hour operating procedure

**HOLD.** These are future operator commands. No approval file, live key,
deployment directory, scheduled deletion or worker has been installed.
The operator must resolve [all clearance requirements](CLEARANCE.md) first.
The virtual rehearsal uses a different path and command.

## Offline verification in the isolated checkout

Use the Linux 3.11 standard library. The worker imports no application settings,
ORM, bot or download helper. It consumes only two immutable files. Reviewed
worker candidate `cfdf9d4d4745e5e319ed1df42d9a92a289d76d96`, stacked on PR #64.
Verify the pin even when receiving it by bundle.

```bash
git cat-file -e cfdf9d4d4745e5e319ed1df42d9a92a289d76d96^{commit}
git diff --exit-code cfdf9d4d4745e5e319ed1df42d9a92a289d76d96 -- tools/cat_pilot_02.py docs/discovery/cat-pilot-01/plan.json
/usr/bin/python3.11 -I -S -B tools/cat_pilot_02.py preflight
private=$(mktemp -d)
/usr/bin/python3.11 -I -S -B tools/cat_pilot_02.py fixture "$private/offline"
```

The preflight is a fail-closed checklist and local resource snapshot. Its
BLOCKED output has no authority to open the network. The fixture exclusively
creates a fresh directory, advances a virtual UTC clock and never constructs a
real provider connection. Validate the report against [the one-hour evidence](ONE_HOUR.md).
The Linux qualification suite includes ownership, restart, permission, failure and
expiry tests. Run `uv run --frozen pytest -q tests/test_cat_pilot_02.py` in a
disposable checkout. Windows lacks the Linux worker lock and skips these cases.

## Proposed approved installation

A dedicated, root-controlled source tree must contain just the following files.
On the destination host, the administrator can install them **after** source
acceptance. Use a reviewed bundle transferred to a private, untracked location.
Do not install under the running bot or copy the bot environment.

```bash
set -eu
umask 077
pin=cfdf9d4d4745e5e319ed1df42d9a92a289d76d96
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
54d6d297951701ae4091aae3c614f5c0c0e0ecb2c6f61af73f5e29b3426ec144  tools/cat_pilot_02.py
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

### Approval packet

Have the owner choose one UTC second T in the signed window. Define START as
that exact Unix second on the authorized host. An example window is deliberately
absent to avoid accidental launch. Generate the private proposal with

```bash
: "${START:?owner-approved UTC epoch required}"
/usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py proposal "$START" > /etc/cats-pilot-02/proposal.json
```

This step is local. It pins the machine digest, Python executable, source and
roster digests, T, T+3600, deletion by T+172800, nine IDs, audience scope,
page cap, route, budget and spacing. Exclude machine identity from external reports.
Any revision, UID, machine, route, deletion horizon or scope change requires new review.

The owner installs a root-owned 0440 `authorization.json` in `/etc/cats-pilot-02`
after verifying four separate, nonempty, root-owned 0440 redacted decision records
in that same directory. Grant read access only to the dedicated group. The JSON
must contain the exact object from proposal.json under `plan`, integer `issue` 51,
the dedicated integer `uid`, and `decision` equal to `AUTHORIZED CAT-PILOT-02 ONLY`.
The four lowercase SHA-256 fields below bind the private records with matching
filenames. Verify identities and written approvals independently. Never generate
placeholder approvals.

| Receipt | Required content |
| --- | --- |
| provider_determination | Provider permission covering every field, unrelated owners and derived uses in #51 |
| terms_review | Current route, project quota, allowed access and data handling reviewed |
| retention_review | Expiry, deletion, request handling, revocation, lost-host and restore suppression evidence |
| owner_launch | Operator authorization for exactly this candidate, host, budget, source, UTC window, audience, stop procedure and route |

### Local clearance verification

The pinned worker accepts a single pass only. Use a fresh private directory and
fresh approval records. An earlier 24-hour proposal cannot start or resume this
revision. No repeat checks, retries or catch-up dispatches are authorized.
The approved time is the anchor even after a crash. Retention stays at 48 hours
from the start including reports, subject to earlier mandatory deletion.

Read the [one-hour checklist](ONE_HOUR.md) for private receipt preparation.
Check the recorded proposal against the new scope: spacing 400 seconds, duration
3,600 seconds, nine slots, nine attempts maximum, zero retries, zero media.
From T−300 through T+103, run this local check as root. It opens no connection
and creates no ledger, activation or service. It checks matching records and key
syntax only. It cannot determine the authenticity or legal scope of a decision.

```bash
runuser -u catsmeta02 -- /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py check-approval
```

Expect local_evidence matched, nine attempts maximum, zero provider requests.
If blocked, stop here and verify every outstanding receipt. The preflight
command always reports the default closed state, independently of this check.

### Lifecycle and exact launch pin

Before running the worker, test supervision and install independent persistent
expiry enforcement. Mandatory purge target is T+48 h or earlier. Require a tested
external revocation procedure for clock outages and encrypted key destruction on
offline hosts. No persistent poller, autostart, production restart or cron entry.
The pilot application deadline is exclusive at T+1 h. The unit lifetime is a
secondary fuse. A resume reuses the originally stored UTC deadline.

Only after the above conditions pass, the privileged operator runs the following once
from five minutes before T through T + 103 seconds. The command accepts no target,
media option or arbitrary URL.

```bash
/usr/bin/systemd-run --unit=cats-pilot-02 --uid=catsmeta02 --gid=catsmeta02 --property=Type=exec --property=Restart=no --property=RuntimeMaxSec=3940 --property=TimeoutStopSec=20 --property=UMask=0077 --property=MemoryMax=128M --property=TasksMax=8 --property=CPUQuota=20% --property=IPAccounting=yes --property=CPUAccounting=yes --property=IOAccounting=yes --property=MemoryAccounting=yes --property=NoNewPrivileges=yes --property=ProtectSystem=strict --property=ProtectHome=yes --property=PrivateTmp=yes --property=LimitCORE=0 --property=ReadWritePaths=/var/lib/cats-pilot-02 --property=RestrictAddressFamilies="AF_UNIX AF_INET AF_INET6" --working-directory=/var/lib/cats-pilot-02 /usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py live
```

No command was authorized or executed against a live provider during preparation.
The root trust boundary blocks a live start from a checkout. Qualification has no
automatic retry of a rejected credential and no fallback provider.

### Supervise and recover

```bash
systemctl show cats-pilot-02.service -p ActiveState -p Result -p CPUUsageNSec -p MemoryPeak -p IPIngressBytes -p IPEgressBytes -p IOReadBytes -p IOWriteBytes
runuser -u catsmeta02 -- /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py status
```

Check after the first slot and at mid-window. Capture systemd counters before the
transient unit disappears, summing separate service lifetimes on resume. Mark
unsupported counters unknown. Inspect late, limited, failed, pending and unknown
checks privately. After normal exit read `/var/lib/cats-pilot-02/reports/results.json`
and its four adjacent CSV files. Exit 2 includes partial evidence, gated preflight
failures and safe aborts. Do not pipe raw service environments, request headers
or secrets into incident logs.

A process crash releases the file lock. Check the original UTC plan, marker,
clock, authority and SQLite integrity before recovery. Never reset the activation
file. Only to recover a crashed worker under an unexpired unchanged approval, run
this same pinned invocation with resume. The missed-slot policy consumes missed
checks. An unresolved network call requires investigation and stops dispatch.

```bash
/usr/bin/systemd-run --unit=cats-pilot-02 --uid=catsmeta02 --gid=catsmeta02 --property=Type=exec --property=Restart=no --property=RuntimeMaxSec=3940 --property=TimeoutStopSec=20 --property=UMask=0077 --property=MemoryMax=128M --property=TasksMax=8 --property=CPUQuota=20% --property=IPAccounting=yes --property=CPUAccounting=yes --property=IOAccounting=yes --property=MemoryAccounting=yes --property=NoNewPrivileges=yes --property=ProtectSystem=strict --property=ProtectHome=yes --property=PrivateTmp=yes --property=LimitCORE=0 --property=ReadWritePaths=/var/lib/cats-pilot-02 --property=RestrictAddressFamilies="AF_UNIX AF_INET AF_INET6" --working-directory=/var/lib/cats-pilot-02 /usr/bin/env -i PATH=/usr/bin:/bin LANG=C.UTF-8 /usr/bin/python3.11 -I -S -B /opt/cats-pilot-02/tools/cat_pilot_02.py resume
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
