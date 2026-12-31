> **Archived proposal.** Superseded for CAT-PILOT-02. Use the [owner runbook](RUNBOOK.md) and [current scope](CLEARANCE.md).

# CAT-PILOT-02 · one-hour launch checklist

**Live is blocked.** First obtain written clearance for [#51](https://github.com/SoloMidMiram/CatsChannel/issues/51) using
[the one-hour request and fixed roster](REQUEST.md). No permission, approved start,
installation or network activity is implied by these instructions. This is a standalone
metadata worker. It never uses the production bot, its database, Telegram sessions,
cookies or media. The first page may be empty or incomplete. One check per source is
a discovery test. It cannot establish repeatability, recall or ongoing source viability.

## 1. Schedule and evidence

Use an exact UTC start T. Dispatch one creator every 400 seconds, last due T+3200,
exclusive deadline T+3600. The final 400 seconds include the last check and idle
time through the cutoff. The request allowance is nine total including failures.
No retries, pagination, overlap or replay of missed checks. A failed or throttled
check may prevent nine successful results. The 120-second slot grace is for
scheduling latency. Requests need more than 16 seconds left. The worker waits
until the fixed deadline unless stopped by a safety condition. The 48-hour
deletion deadline runs from T and is independent of permission to make requests.

| Slot | Creator | Offset from T |
| ---: | --- | ---: |
| 1 | @ThatLittlePuff | 00:00 |
| 2 | @OscarsFunnyWorld | 06:40 |
| 3 | @ChefCatChangAn666 | 13:20 |
| 4 | @Kittisaurus | 20:00 |
| 5 | @OwlKitty | 26:40 |
| 6 | @waltersanti | 33:20 |
| 7 | @KittyCatsHub | 40:00 |
| 8 | @wildcatlife0 | 46:40 |
| 9 | @Hosico_cat | 53:20 |

[Timing and completion CSV](one-hour/checks.csv) · [Creator CSV](one-hour/creators.csv) ·
[JSON](one-hour/results.json) · [Attempts](one-hour/attempts.csv) · [Resources](one-hour/resources.csv)

The offline clock ran all nine checks at their due instants. Seventeen simulated
rows contained nine historical items and eight in-window publications. The first
fixture creator had only a historical item. No provider request, media or post
occurred. Identity matching still runs within and between pages. A source sampled
early has less opportunity to show a new publication. Neither this ranking nor a
one-hour live ordering should decide a delivery source on its own.

The archived [virtual-day results](README.md) remain historical evidence. Use the
one-hour pin for all new proposals. Prior authorization files, ledgers and timers
cannot be reused. Do not mix profiles.

For a private recording, choose a fresh shell in the reviewed checkout. Use the
following single offline block to display the nine slots. The fixture clock starts
at an arbitrary virtual epoch. Its timestamps never authorize a real start.

```bash
private=$(mktemp -d)
/usr/bin/python3.11 -I -S -B tools/cat_pilot_02.py preflight
/usr/bin/python3.11 -I -S -B tools/cat_pilot_02.py fixture "$private/replay"
cat "$private/replay/reports/checks.csv"
```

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
`cfdf9d4d4745e5e319ed1df42d9a92a289d76d96`. The installation block is for the VPS administrator,
running Bash as root from the reviewed checkout. Stop if the target already
exists. Reserve one private egress route, encrypted local filesystem and
persistent expiry timer with an independent deletion check. Keep state out
of backups. No authority for unrelated changes. Verify UTC again after reboot.
Provision a restricted, short-lived API key through a private administrator
channel per the runbook. Do not paste it in chat or shell history.

Choose an agreed UTC start with lead time for actual review. As root set START
to its Unix second with `read -r -p 'Agreed UTC start (Unix seconds): ' START`.
Generate proposal.json using the runbook. Review it privately. It must show 9
distinct creators, 400 s spacing, nine checks, 3,600 s duration, no retries and
a nine-attempt ceiling. Get explicit separate owner approval for that precise file,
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
assert proposal['slots'] == 9 and proposal['spacing'] == 400
assert proposal['deadline'] - proposal['start'] == 3600
assert proposal['attempt_cap'] == 9 and proposal['retries_total'] == 0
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

Read status after T+120 s and again at T+1800 s. The last planned check is
T+53:20. Inspect the final JSON and four CSVs in `/var/lib/cats-pilot-02/reports`
after T+60:00. Confirm nine different sources, no late dispatches and at most
nine attempted requests. Count missing checks and excluded items. Exit status
2 requires examination. Respect the STOP latch and never replay uncertain calls.
Securely revoke the credential and purge on the approved deadline or earlier.
Do not place the private live reports in Git.
