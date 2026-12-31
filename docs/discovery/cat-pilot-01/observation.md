# CAT-PILOT-01 observation runbook

**Live decision: BLOCKED.** The nine-creator exercise uses a 24-hour virtual window.
The operator can inspect all stages without a service, production database or credentials.
See [schedule and proposed identities](staggered.md), [prior preflight](README.md)
and [disabled profile](plan.json). The two-creator experiment remains a separate baseline.

## Reproduce from a Linux source checkout

Use a private working directory, Python 3.11 and the locked project environment.
The checkout supplies the disabled JSON profile. Each invocation exits after the
requested steps. Use the same revision and state directory for resume. The manifest
records the checkout HEAD, pilot module digest, plan digest and virtual window.
The recorded run used the previous PR #64 head with the revisions present locally.
Use the reviewed PR head for a fresh reproduction.

```bash
umask 077
parent=$(mktemp -d)
state="$parent/run"
pilot() {
  env -i PATH=/usr/bin:/bin LANG=C.UTF-8 .venv/bin/python -B -m cats_channel pilot "$@"
}
pilot preflight
pilot rehearse --state-dir "$state" --ticks 27
pilot status --state-dir "$state"
pilot rehearse --state-dir "$state" --resume
pilot report --state-dir "$state" > "$parent/report.json"
```

For an early stop from another terminal use the same command with
`pilot stop --state-dir "$state"`, replacing the path with the private run path.
The STOP file is checked before each slot and at adapter boundaries. A stopped
resume exits 2. A completed resume returns the same receipts. The lock fences
one private directory on one host. Keep both SQLite files and the lock together.
On resume an interrupted tick is skipped. Confirmed receipts and deduplication keys survive. A send with a lost acknowledgement consumes
quota and requires reconciliation. Never replay it. Archive the run directory to
retain the measurements. Rollback consists of stopping the fixture and retiring
its directory. No daemon, production schema migration or settings change is involved.

## Observed behavior

[54 slot records with simulated receipts](observation-log.jsonl) ·
[Cycle totals, measurements and per-creator fixture distributions](observation-summary.json)

The worker ran 27 slots, exited, resumed for 27, then resumed at the deadline.
The final resume added zero attempts. A separate stop exercise stayed at one
slot on resume. The scheduler calls one creator every 1,600 seconds. Each creator
gets six checks spaced four hours apart. Each tick examines 20 synthetic entries
from two local pages, capped at 30. The ledger saw 1,080 examinations of 180 keys.
All creator statistics, review decisions, message IDs and media references are
synthetic. Real creator performance and hosted-media availability remain unknown.

| Virtual UTC cycle | Observed | Simulated confirmations | New roots | Creator replies |
| --- | ---: | ---: | ---: | ---: |
| 00:00 | 9 | 2 | 2 | 0 |
| 04:00 | 9 | 2 | 2 | 0 |
| 08:00 | 9 | 2 | 2 | 0 |
| 12:00 | 9 | 2 | 2 | 0 |
| 16:00 | 9 | 2 | 1 | 1 |
| 20:00 | 9 | 2 | 0 | 2 |

The worker reads zero-based positions and simulated limits from
`nine_creator_discovery.rehearsal` in [plan.json](plan.json). Every live budget is zero.
Lowering either rehearsal limit suppresses later opportunities. Every reservation
also checks the stored limits inside the SQLite transaction. Changing the plan
invalidates resume.

| Cycle UTC | First simulated send | Second simulated send |
| --- | --- | --- |
| 00 | 00:00:00 | 02:13:20 |
| 04 | 04:26:40 | 06:40:00 |
| 08 | 08:53:20 | 11:06:40 |
| 12 | 13:20:00 | 15:33:20 |
| 16 | 17:46:40 | 19:33:20 |
| 20 | 20:53:20 | 22:40:00 |

Eight gaps are 133m20s, two are 106m40s and two are 80m including the
boundary back to midnight. The shorter gaps allow all nine creators a turn
within six cycles. These are scheduled opportunities. Ineligible items leave gaps.

A separate worker exited abruptly with code 79 after committing the first send
receipt and before completing the tick. The next invocation recorded an interrupted
check, kept slot 0 confirmed and continued through slot 5. The only sends were
slots 0 and 5. This exercise required an explicit resume. Unconfirmed reservations
still block further sends.

Within a selected creator, sort eligible fixtures by descending views per hour, engagement and
canonical ID as the final ascending tie-break. Reject missing eligibility,
correlation, rights, duration, size, metrics or media identity. Three previously
selected clips were skipped. SQLite deduplicates both video and hosted-media keys.
The audit reserves at most two simulated sends per cycle and twelve total before
approval dispatch. Each synthetic Telegram reference crosses the hosted intake,
private review, synthetic administrator approval and publication services.
A separate fake review destination receives a review card. Each simulated target
send must have the last confirmed parent for its stable creator, or start a root.
The caption checks verify exactly the video and channel links. The real formatter
preserves the title's own tags outside the anchors. Tests cover no tags, inline
and adjacent tags, tags alone, non-Latin text and escaped markup. No default
hashtags are appended.
A failed caption check stops the exercise.

Median discovery took 76.834 ms and ranking 1.149 ms. Median hosted-reference
intake took 31.727 ms, review 13.516 ms and simulated approval plus send 95.413 ms.
Summed tick wall time was 6.317 seconds and CPU time 4.756 seconds. The Linux
process high-water RSS reached 205,612 KiB. Sampled SQLite growth from first to
last tick was 847,872 bytes. These measurements include local fixture overhead.
There are zero live requests, acquisitions and sends by construction. External
transfer timing, host network consumption and real delivery latency are unknown.
The report keeps per-tick observations apart from derived distributions.
Treat all fixture identifiers as test data.

## Proposed live procedure and outstanding gates

1. Under #51 qualify permitted metadata collection for each owner, storage,
   retention and ranking. Verify canonical channel and Shorts membership on each
   candidate. Stop on a provider challenge. Honor backoff without catching up.
2. Under #22 and #8 record rights per clip, including audio and third-party handling.
   Admit one verified Telegram-hosted reference at a time, at most 20 MiB and 60 s.
   Require exact correlation and stable key deduplication. Stop on payment, menus,
   ambiguous media or missing limits. Omit local retrieval, reupload and transcoding.
3. Under #21 and #9 qualify a fenced single worker, fixed UTC expiry across reboot,
   emergency stop during calls, measured worker network usage, durable skipped
   slots and reconciliation against real receipts. The current restart test
   continues virtual time from a committed prefix. Host downtime requires wall-clock
   skip decisions. The local scheduler tests cover busy and expired slots separately.
4. Pin the reviewed revision, an isolated private review and destination pair,
   owner decision, absolute start and deadline, database backup and restore evidence.
   Verify each first post, creator parent, explicit reply priority and captions.
   Move only approved entries to the destination. Stop on unknown delivery.
   Reconcile before any further dispatch. Preserve all prior publication history.

No live launcher is exposed. Source acceptance and authorization to operate are separate.
Recommend an offline technical review first, followed by a separately authorized
metadata-only qualification once the provider gate clears.
