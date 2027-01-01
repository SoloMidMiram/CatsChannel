# Private roster worker · seven-slot follow-up

This is the scheduler that followed the [opening checkpoint](PRIVATE-WINDOW.md).
It imports the application from this checkout. Only the operator entry point
starts work. The separate CAT-PILOT-02 metadata command has its own scope.

## Reproduce the cadence from a clean checkout

On Linux with Python 3.11 and uv, from the repository root at the reviewed revision, run

```sh
uv sync --frozen --all-extras
.venv/bin/python -I tools/roster/pilot.py replay
.venv/bin/python -I tools/roster/pilot.py template
.venv/bin/python -m pytest -q tests/test_roster_worker.py
```

Replay uses the actual roster, cadence loop, queue checks, source selection, cap,
file reservations and SQLite receipt checks. The clock, pending lists, extractor
responses, two child processes, host counters and opening records are synthetic.
It advances to the first follow-up, checks the three-receipt checkpoint and
reopens the worker lock. Six further simulated deliveries take it to nine.
It uses a disposable directory and requires no accounts. The template prints
disabled examples with an expired clock. Neither command starts a service.

## Source and timing

The original 24 hours opened at 2026-12-31 10:06:46 UTC and expire at
2027-01-01 10:06:46 UTC. The separate qualification and the first roster
receipt already occupied two places when this policy took effect. The first
follow-up was immediate at 10:27:37. The remaining targets are 14:07:14,
17:46:52, 21:26:30, 01:06:08, 04:45:46 and 08:25:24 UTC. See
[schedule.py](../../../tools/roster/schedule.py) for exact offsets and
zero-based creator slots. Index 8 was served at opening and 6 was unavailable.
Missed slots expire after five minutes. No substitute sources or burst catch-up.

- [cadence.py](../../../tools/roster/cadence.py) asks loopback MeTube for
  three pending Shorts per scheduled channel with auto-start disabled.
  Reserve the queue for this worker. It checks pending rows before cleanup
  and removes just the observed additions. Inspect any uncertain queue change.
  It examines the newest unposted eligible item in list order, including older uploads.
  At most seven list adds and 21 simulated yt-dlp probes. The probe reads JSON
  metadata including title, duration, views and caption availability.
- [request_roster.py](../../../tools/roster/request_roster.py) requests one
  Short from the pinned Telegram downloader. It requires a unique source-link
  match, checks MP4 size and duration, and stores the acquisition receipt
  and full decode result. The subscription prompt pauses work. One item per
  creator, at most 60 seconds and 20 MiB each.
- [dispatch_roster.py](../../../tools/roster/dispatch_roster.py) opens the
  existing verified library file. It checks H.264/AAC, hashes, source identity,
  private channel and posting permission. An exclusive reservation precedes
  sendVideo. The returned video receipt must match the database projection.
  Reconcile independent readback separately. Private pilot delivery calls
  PublicationService directly. Production intake and deduplication handoff
  remain open under #21 and #22.

The port reads explicit state paths and pins the destination and both bot IDs.
It requires channel attribution in metadata and checks the ledger message IDs.
The deployed code predates these checks. The checkpoint remains historical
evidence for the original process. This checkout has offline validation only.

## Private checkpoint contract

A clean checkout can resume a **stopped, reconciled, still authorized** window
on its single host. Run only one writer on the original authoritative state.
Copying a live database or creating fresh receipts can repeat deliveries.
Preserve private files across checkouts. Never commit the state directory.

1. Use a dedicated Linux account, its own 0700 state directory outside the
   checkout, 0600 files, an isolated virtual environment, a dedicated signed-in
   Telethon session, FFmpeg and ffprobe on PATH and an exclusive loopback MeTube
   instance matching the pending-list contract. Use a clean process environment.

   Before each scheduled slot and each acquisition, the worker checks that both
   executables start successfully. A missing or unusable validator stops the
   worker with a `validator_unavailable` event before a new slot is reserved.
   This event is not a terminal decision. Restore the environment, verify the
   old worker and children have exited, and explicitly restart within the same
   authorized window. The lock, scope, ledger and journal checks run again. A
   previously reserved slot or item remains fenced and requires reconciliation;
   no automatic resend or terminal-event removal is authorized.

   The production submission database must be readable for duplicate checks.
2. Keep the original `live-only.sqlite3`, `confirmed.json`, `retrieved-media.json`,
   `metube-feeds.jsonl`, `metube-last.jsonl`, `bot.json` and `unstage-proof.json`.
   Preserve the whole `window/` tree with its first roster confirmation and media
   manifests,
   slot journals, metadata, item directories, reservations and receipts together.
   The window files in the template describe the required fields. Keep actual
   owner decisions, original integer UTC start, exclusive deadline, roster and
   checkpoint files. Due times are exact epoch seconds from schedule(start).
   Only the follow-up phase is supported. The separate qualification and first
   delivery require genuine prior records.
3. Put application settings in the state directory's private `.env`. Use the
   approved bot token, numeric channel and review channel, private pilot review
   isolation, Telegram API credentials, absolute session path and downloader
   username. Use the existing private ledger schema at this revision. Both
   publication credentials and media credentials remain operator inputs.
4. Fill the separate `authorization.json` only after a fresh owner decision for
   this exact window. Pin channel IDs in order, the start and deadline, audio and
   video rights, private delivery, private destination, bot ID, downloader name
   and numeric ID, and the absolute production database path. Review the file
   and pass its SHA-256 as the local approval digest. Changing or removing that
   file revokes the scope on the next guard. A digest only binds these inputs.

For an authorized future recovery, export `STATE`, `APPROVAL_SHA256` and
`SECONDS_LEFT` (remaining whole seconds to the original UTC cutoff).
Verify the old unit and all delivery children have exited, the queue is settled,
the ledger and evidence agree, and the STOP marker is clear. Use a fresh unit
name and record its actual checkout SHA.

```sh
systemd-run --user --unit=cats-roster-recovery --collect \
  -p Restart=no -p UMask=0077 -p MemoryMax=640M -p CPUQuota=65% \
  -p TasksMax=28 -p LimitCORE=0 -p KillMode=control-group \
  -p TimeoutStopSec=10s -p RuntimeMaxSec="${SECONDS_LEFT:?}" \
  "$PWD/.venv/bin/python" -I "$PWD/tools/roster/pilot.py" run "${STATE:?}" \
  --approval-sha256 "${APPROVAL_SHA256:?}"
```

A state-root `STOP` file blocks further work. Stop the entire unit for an
in-flight emergency. Revoke the dedicated Telegram session and bot token
at the provider when withdrawing credential access. Inspect both Telegram and
the isolated ledger before resolving a send with an unknown outcome.
A rejected acquisition with no submission, delivery reservation or receipt advances to the next unattempted candidate in the three-item list. Validation, size and download failures retain their evidence. Subscription, credentials, missing results, timeouts and uncertain deliveries still require reconciliation. Exhausting the list records an empty slot and continues.

The worker rejects unfinished reservations, ledger disagreement and terminal
journals. A completed slot is skipped on restart. A quota of nine counts the
opening qualification, even when a channel has no eligible item.

## Evidence

Run against a consistent private checkpoint with the same code and Git metadata.

```sh
.venv/bin/python -I tools/roster/pilot.py snapshot "${STATE:?}"
```

The snapshot reads the ledger in read-only mode. It writes resource, schedule,
discovery, acquisition, publication and failure summaries plus revision and
script hashes to the private state directory. Set `ROSTER_UNIT` to include
systemd health. Keep the archive private. It contains channel and receipt data.
Each candidate has its own acquisition and publication row, including rejected
fallbacks. The per-creator summary aggregates those attempts and identifies the
confirmed receipt when one exists.

The archive `roster-evidence-24h.zip` and its `EVIDENCE-REPORT.md` label the
provenance as synthetic or unverified. Replay explicitly marks its state
synthetic. Missing, malformed, or inconsistent provenance is unverified. A
`live` declaration and review reference remain unverified claims: a local
file or URL cannot prove that review or receipts are authentic. The manifest
preserves matching receipt paths and SHA-256 digests for independent review.
`real_media` is false for synthetic state and null for all other state, so
legacy consumers cannot infer live media from this field. The exporter cannot
automatically certify live evidence without an independently trusted source.
Older `live-24h.zip` archives and reports are historical artifacts; regenerating
does not overwrite or validate them. Consult the newly named archive instead.
