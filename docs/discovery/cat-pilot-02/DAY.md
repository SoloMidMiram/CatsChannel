# CAT-PILOT-02 · 24-hour review and operating checklist

**Live is blocked** by [#51](https://github.com/SoloMidMiram/CatsChannel/issues/51). The clock is synchronized.
No provider access, permission, bot intake or release is implied by these instructions.
Use [the updated clearance request](REQUEST.md) and [the pinned runbook](RUNBOOK.md).
Previously generated day and one-hour proposals are incompatible with this worker.

## 1. One channel every 6 minutes 40 seconds

Approve an exact UTC start T. The example labels assume midnight solely to show
the offsets. For any other T add the indicated elapsed time. The order and
stable IDs come from #64. Run round h=0..23 at T+h hours with these offsets.

| Position | Creator | First offset | Final offset | Checks |
| ---: | --- | ---: | ---: | ---: |
| 1 | @ThatLittlePuff | 00:00:00 | 23:00:00 | 24 |
| 2 | @OscarsFunnyWorld | 00:06:40 | 23:06:40 | 24 |
| 3 | @ChefCatChangAn666 | 00:13:20 | 23:13:20 | 24 |
| 4 | @Kittisaurus | 00:20:00 | 23:20:00 | 24 |
| 5 | @OwlKitty | 00:26:40 | 23:26:40 | 24 |
| 6 | @waltersanti | 00:33:20 | 23:33:20 | 24 |
| 7 | @KittyCatsHub | 00:40:00 | 23:40:00 | 24 |
| 8 | @wildcatlife0 | 00:46:40 | 23:46:40 | 24 |
| 9 | @Hosico_cat | 00:53:20 | 23:53:20 | 24 |

There are 216 opportunities. At most one page per opportunity, up to 30 rows.
No automatic retries, paging or parallel work. A check outside its 120-second
grace expires. The service reserves a call before sending. A hold or outage may
reduce total dispatches. Recovery retains the same UTC deadline and skips
expired work. The last planned start is T+23:53:20. The cutoff is exclusive at
T+24:00:00. Data must be gone by T+48 h or earlier if required.

### Detailed operations and evidence

| Time | Responsible person and task | Recorded outcome |
| --- | --- | --- |
| Before proposing T | Owner gets the written policy determination, reviews 216-call project budget, owners, derived fields and route. Host admin tests lock, expiry, restore suppression and stop. | Named reviewers and outstanding conditions. Hold on any omission. |
| Before T minus 5 minutes | Administrator verifies both source hashes, unprivileged user, privacy controls, state path, cleanup timer, memory pressure and clock. Select a fresh T. | Approved plan and four genuine private decisions. |
| T minus 5 minutes to T | Operator validates local evidence and launches once only on final authorization. | One private activation, one lock and a fixed deadline. |
| First round | Check first receipt after 120 seconds. Check each subsequent source on the slot offsets. Inspect status and resource accounting without printing bodies. | Nine distinct slot IDs. Flag failed identity, limited pages, status, latency and quota. |
| Hours 2–6 | Inspect at each hour boundary. Review nine expected slots, cooldown, skipped slots, swap pressure, memory and disk. | At T+6h up to 54 dispatches, six opportunities per creator. |
| Hours 7–12 | Continue the same cadence. Verify 108 possible slots at halfway. Investigate long gaps and pressure using systemd counters and worker status. | Keep scheduled and actual coverage separate. Never replay a previous call. |
| Hours 13–18 | Check cadence drift, source outages and unresolved calls. T+18h covers up to 162 calls. | Pause on revocation. No expansion of quota or deadline. |
| Hours 19–24 | Validate the STOP path, original deadline and deletion timer. Observe final counters before unit unload. | Up to 216 attempts. No additional cycle at the deadline. |
| At T+24h | Check termination reason, unresolved calls and all five CSVs against JSON. Inspect missingness, repeated IDs and new observations. | Review results privately. Unknown calls require reconciliation. |
| Before T+48h | Revoke the dedicated key, purge the protected volume and reports, verify no backups or exports can be restored. | Dated disposal receipt or incident response. |

[Hour-by-hour CSV](day/hours.csv) · [Slot ledger](day/checks.csv) ·
[Creator results](day/creators.csv) · [Request ledger](day/attempts.csv) ·
[Resources](day/resources.csv) · [JSON](day/results.json)

All linked values are synthetic observations or rehearsal host samples. The
accelerated worker recorded 216 successful simulated checks, 2,892 observations,
224 distinct identities, nine historical items, 215 in-window publications and
2,668 repeats. The resource samples are local measurements during virtual time.
This is no evidence about the real provider's performance. Report paid quota,
unsupported metrics and delivery performance as unknown. Use slot to join
resources, attempts and checks. Hour is one-based. Slots start at zero. The
T+0h slot is in hour 1. Each hour includes checks, reservations, successes, missed
and backoff counts, not-started count, p95 latency, truncation, new items and repeats.
Missed and backoff overlap not-started. After a partial run, untouched hours are
unobserved. See [the measurement contract](DESIGN.md) for all abort conditions.

### Independent Telegram process observation

The private Linux health sampler targets one already running poller. It has no
Telegram API, provider connection, message content or publication path. It reads
process CPU time, resident memory, thread count, system availability and swap,
plus stdout size and inode to detect rotation. It stops on PID identity change,
loss of process access or 86,400 monotonic seconds. It never follows a replacement
PID. A second sampler cannot share a run directory. The private JSONL is flushed
every minute. Preserve a restricted copy for the requested review, then discard
the samples. Do not post server observations to the repository. Process liveness
cannot establish polling, command delivery, application errors or successful sends.
If the host or sampler dies there is no automatic restart. Use the timestamps
to detect missing intervals. Never import these observations into the fixture.
The one-day metadata gate is entirely separate.

The operator can identify the private log without reading bot traffic. From the
VPS checkout as the service operator use:

```bash
ls -t .runtime/cat02-telegram-health-*/health.jsonl
```

Record first and last UTC, sampler terminal state, one-minute intervals with gaps,
median and peak RSS, CPU percentage and swap changes. Log growth is an I/O measure.
A quiet file is inconclusive. Use a private, least-privilege review of the production
bot's own logs to verify application outcomes. Do not copy raw lines into reports.


## 2. First action for the project owner

1. Open [the private submission draft](REQUEST.md). Replace bracketed details with
   the actual API project number, contact, URLs, host and route. Verify the nine
   IDs with authorized evidence. Disclose all other project traffic honestly.
2. Start at the [official audit intake](https://support.google.com/youtube/contact/yt_api_form?hl=en).
   Use an applicable request category only. If neither additional quota nor a
   requested re-audit applies, send the draft routing question to your project
   support contact. Ask the API Services team how to submit analytics-only review.
   A quota grant, key, public listing, or creator consent alone cannot clear #51.
3. For applicable intake, select the analytics/reporting use in Section 5 and
   explicitly request permission for derived metrics. Show the real intended
   product, public privacy policy, access arrangements, screenshots and a clearly
   labeled synthetic screencast for the private tool. Include all proposed joins,
   source comparison and ranking, age, retention and exports. Ask about the
   experimental playlist ID explicitly. A written grant must cover this exact
   operator and use. If the answer is limited or unclear, defer and revise.
4. Save the private case record. Post a redacted determination in #51. Obtain the
   terms and retention reviews in [the gate checklist](CLEARANCE.md), including
   evidence of deletion, revocation and no-restoration tests. Require independent
   technical review, integration CI, source acceptance, clock and resource checks.
   Nothing here authorizes redistribution or publication.

## 3. Host and permissions

Use the [pinned runbook](RUNBOOK.md) in order. The worker revision is
`3c6e1ef9452f567c85454a3950b56aab3220ac50`. The installation block is for the VPS administrator,
running Bash as root from the reviewed checkout. Stop if the target already
exists. Reserve one private egress route, encrypted local filesystem and
persistent expiry timer with an independent deletion check. Keep state out
of backups. No authority for unrelated changes. Verify UTC again after reboot.
Provision a restricted, short-lived API key through a private administrator
channel per the runbook. Do not paste it in chat or shell history.

Choose an agreed UTC start with lead time for actual review. As root set START
to its Unix second with `read -r -p 'Agreed UTC start (Unix seconds): ' START`.
Generate proposal.json using the runbook. Review it privately. It must show 9
distinct creators, 400 s spacing, 216 checks, 86,400 s duration, no retries and
a 216-attempt ceiling. Get explicit separate owner approval for that precise file,
service identity, revision and host. If time runs out, review a fresh start.

The administrator must independently validate the four genuine decisions. Install
their redacted nonempty records with the same names as the runbook table, owned
by root and group catsmeta02, mode 0440 in /etc/cats-pilot-02. Never synthesize
a receipt. Only after verifying these decisions, use this local command to bind
the exact bytes to the proposal. This script reads no application credentials
and makes no requests. The operator must compare the displayed hashes with the
privately approved evidence. A hash cannot certify who approved a document.

```bash
/usr/bin/python3.11 -I -S -B - <<'PY'
import os, pwd, json, hashlib, stat
from pathlib import Path
assert os.geteuid() == 0
folder = Path('/etc/cats-pilot-02')
worker = pwd.getpwnam('catsmeta02')
proposal = json.loads((folder / 'proposal.json').read_bytes())
assert proposal['slots'] == 216 and proposal['spacing'] == 400
assert proposal['deadline'] - proposal['start'] == 86400
assert proposal['attempt_cap'] == 216 and proposal['retries_total'] == 0
ticket = {'plan':proposal, 'issue':51, 'uid':worker.pw_uid, 'decision':'AUTHORIZED CAT-PILOT-02 ONLY'}
for name in ('provider_determination','terms_review','retention_review','owner_launch'):
    path = folder / name
    st = path.lstat()
    assert stat.S_ISREG(st.st_mode) and st.st_size > 0
    assert st.st_uid == 0 and st.st_gid == worker.pw_gid and stat.S_IMODE(st.st_mode) == 0o440
    ticket[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    print(name, ticket[name])
out = folder / 'authorization.json'
with out.open('x') as stream:
    os.fchown(stream.fileno(),0,worker.pw_gid)
    os.fchmod(stream.fileno(),0o440)
    json.dump(ticket,stream)
PY
```

Install the key only through the dedicated private method. The provisional
credential must remain isolated from the bot. After independent deletion,
stop and restore tests, insert only the verified authorization file. If you have
to change the window or any decision, discard the stale proposal before starting.

## 4. Only for the approved UTC window

During the five minutes before T, first verify `timedatectl show -p NTPSynchronized`
returns yes. Then use the runbook's **check-approval** command under the service UID.
Confirm the two UTC timestamps, attempt cap and matched receipts. Hold on any
mismatch. Start only after a separate operator go decision and before T for full
coverage. The exact live command, emergency stop, resume and deletion commands
are in the [runbook](RUNBOOK.md). There is no channel, bot or delivery target to set.

Read status after T+120 s and again at T+12 h. The last planned check is
T+23:53:20. Inspect the final JSON and five CSVs in `/var/lib/cats-pilot-02/reports`
after T+24:00:00. Confirm nine different sources, no late dispatches and at most
216 attempted requests. Count missing checks and excluded items. Exit status
2 requires examination. Respect the STOP latch and never replay uncertain calls.
Securely revoke the credential and purge on the approved deadline or earlier.
Do not place the private live reports in Git.


## Acceptance at the review meeting

Do not widen coverage when the source rejects the route, any owner match fails,
or delivery is unresolved. Investigate every ambiguous call before closing. For
each creator, require at least 20 successful slots before considering manual
comparison. Treat empty pages, throttling and time gaps as separate categories.
Inspect detection-age distribution and repeat share alongside latency. A high
coverage result alone says nothing about Shorts recall. No real creator ranking
or downstream action is supported by this accelerated fixture. Keep provider
clearance, separate operator permission and independent rights verification open.
