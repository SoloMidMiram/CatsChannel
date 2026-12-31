# CAT-PILOT-01 | Preflight decision, 2026-12-28 UTC

**NO-GO for live operation.** No live pilot scan, acquisition, relay, approval,
publication, persistent timer or production database write belongs to this rehearsal.
The [manifest](plan.json) has no live consumer. The source branch, production
checkout and synthetic results are different evidence.

## Configuration decision required

| Quantity | Working draft (Phase 3) | Alternative JSON | Additional recommendation |
| --- | --- | --- | --- |
| Window and cadence | 24 h, 4 h, 6 slots | 48 h, 2 h, 24 slots | 2 h |
| Creator count and listing depth | 2 × up to 30 | 2, depth unspecified | 9 × 50 |
| Sends per slot / overall | 2 / 12 | 5 / unspecified | unspecified |
| Video limits | 20 MiB / 60 s | 45 MiB / 180 s | unspecified |

Use the more restrictive prose only for planning. Do not mix the profiles.
Require owner selection before any live run. One acquisition at a time. Never spend,
subscribe, use FFmpeg, compile clips or download original media. The present effective
send and acquisition budgets are both zero. Six half-open UTC slots start at
T + 0, 4, 8, 12, 16 and 20 hours. T is a future aligned UTC start assigned once,
expires strictly at T + 24 h. No seventh tick, rolling window, downtime extension,
automatic reactivation, background subscription or catch-up burst.

## Revision boundary

The prior preflight concerned open PR #63 and an owner checkout with extra
uncommitted changes. The independent [nine-creator observation exercise](observation.md)
uses private fixture databases. Its effective live limits are zero.
The existing private poller may automatically process links. Keep pilot exercises
in a separate checkout with an empty environment. The private destination and
credentials are outside this proposal.

## Creator qualification

Public channel pages associated the supplied handles with stable IDs. Recheck
identity at the authorized observation time. No operator credentials were used
for this public identity check. The user-supplied subscriber and viral examples
are excluded from scoring.

| Requested creator | Public ID evidence | Qualified Shorts / cap | Views, likes, comments, upload time, duration and derived distributions |
| --- | --- | --- | --- |
| That Little Puff | [@ThatLittlePuff](https://www.youtube.com/channel/UClFN9LShD_Pv0wnSeUKbUZw) | 0 / 30 | unavailable |
| Hosico Cat | [@Hosico_cat](https://www.youtube.com/channel/UCTCOnxnWsjYiFByBqTJbLOw) | 0 / 30 | unavailable |

Zero qualified rows describes evidence, not creator activity. No creator ranking
is supported. No owner-supplied performance export or applicable provider clearance
was available. The project requires a reviewed source for real qualification.
Direct channel links and public search support identity only. The previous
metadata-only flat listing pilot on other creators lacked engagement totals.
The two approved manual-link catalog creators do not authorize a new scheduled feed.

- [Data-policy gate #51](https://github.com/SoloMidMiram/CatsChannel/issues/51):
  require a written provider determination for two independently owned channels,
  ingestion, age/ID joins, shared audience, retention and ranking. Validate the
  channel's owner relationship and the permitted input, deletion and restore plan.
  Require separate operator approval for network route, credentials and quota.
- [Acquisition gate #22](https://github.com/SoloMidMiram/CatsChannel/issues/22):
  no permission for either creator is on file for this pilot. Obtain video-specific
  rights covering reuse, audio, captions, Telegram delivery and third-party handling.
  Link-only distribution needs its own review under #52. No fallback send.
- With independently licensed or creator-supplied metric snapshots, retain per
  creator the stable UC ID, canonical video ID, source, permission reference,
  Shorts membership evidence, UTC observation and publication timestamps,
  duration seconds, views, likes, comment count, availability and expiry. Reject
  ambiguous source/ownership, unknown membership or missing policy evidence.
  Compute 100 × (likes + comments) / views for positive views and lifetime
  views / age in hours for positive ages. Report per-creator min, median, mean,
  max and valid/missing n, excluding undefined inputs. Preserve zeros. Only rank
  authorized, comparable candidates by descending velocity then engagement,
  break ties by canonical ID, leave missing values unranked, never queue a rank
  with unknown rights. This is a proposal for permitted data, not API clearance.

## Component boundary and acceptance work

| Owner | Evidence and remaining work |
|---|---|
| #17, #18, #19, #20 | WatchlistService, opt-in resolver, known-video lookup, uploads/UUSH and SqlAlchemyDiscoveryLedger exist. OneShotScanner owns per-creator progress. The CLI uses FixtureSource only. No live approved provider, proof of coverage, engagement enrichment or qualified retention. Unknown Shorts classification remains unknown. |
| #21, #9 | OfflineDiscoveryScheduler owns an in-memory cursor and event-loop overlap guard. The persistent scan ledger deduplicates provider/video keys. A live host needs watchdog, durable operator stop, fenced worker ownership, wall-clock and reboot tests plus resource accounting. |
| #22, #8 | PrivateLinkRelay requires a real private admin message. It can disclose the requested URL to a third party. The streaming override can download and reupload video bytes. A menu, payment, block, ambiguous response or unverified standalone document must stop. Require an authenticated transfer and exact source/video match. A real submission handoff cannot be synthesized from a URL. |
| #7, #9 | Existing reply finalization and publication own Telegram parent projection, delivery claims and unknown-send reconciliation. No discovery-to-post glue, canonical-to-hosted crosswalk or pilot-wide reservation exists. No approved autonomous supervision. |

For a future implementation use a separate locked-down deployment, new private test
chat, independent database/session and explicit key for each authorized creator.
Never run a second poller against the existing token. Use transactional unique claims
for both (provider, video ID) and (bot, file_unique_id) including legacy submissions.
Reject expired references, unsupported media and unknown byte/duration evidence
before intake. Validate again at delivery. Enforce 20 × 1,048,576 bytes and 60 s
in both relay and publisher. Reuse Telegram references exclusively. Disable
streaming reuploads, local fallback, transcoding, media storage and all payments.
Keep normal creator-tail append, explicit-parent priority and strict parent projection.
Resolve against the intended destination; never reply to a moderation copy.

The live worker must persist immutable pilot/slot identity, plan digest, creator IDs,
approved revision, original deadline and a monotonically fenced ownership epoch.
Guard every external action against deadline, stop and stale ownership, including
callbacks and restart recovery. Use a single host lock, independent absolute cutoff,
one acquisition lease, and transactional slot and total reservations **before** send.
Consume uncertain sends against both budgets. On lost acknowledgement quarantine
the attempt and dependent tail; reconcile using exact Telegram evidence, never resend.
Halt on expired ownership, payment, challenge or exhausted budget. Honor Retry-After
by deferring to a permitted future slot. Enforce bounded request and disk limits.
Keep network and publication access denied to the rehearsal.

## Operator commands and rollback

For the earlier two-creator discovery-only fixture use the following command. It uses
the existing synthetic scanner, database ledger and scheduler under virtual time.
It terminates in seconds and never starts the actual 24-hour observation window.
Use a fresh private directory and the installed locked Python 3.11 environment.

```bash
mkdir -p .runtime
run_dir=$(mktemp -d .runtime/cat01-XXXXXXXX)
env -i PATH=/usr/bin:/bin LANG=C.UTF-8 .venv/bin/python -B -m tools.cat_pilot_01 --state-dir "$run_dir/fixture"
env -i PATH=/usr/bin:/bin LANG=C.UTF-8 .venv/bin/python -B -m tools.cat_pilot_01 --state-dir "$run_dir/fixture" --resume
```

Emergency stop for the **fixture**: `touch "$run_dir/fixture/STOP"`. Checked
before each tick and latched in control.sqlite. For an immediate interruption
send SIGTERM only to the foreground rehearsal PID. Never signal the live poller.
A terminal stop or failure stays closed on resume. The control file stores the
six UTC labels and results separately from scanner transactions. After interruption
a partially recorded slot reuses its stable cycle key. A process lock covers this
one local directory only. The scanner uses real observation time; the clock and
deadline here bound virtual slot eligibility only. Use one directory per rehearsal.
No service, host timer or repeating background task is installed. For rollback
archive the private fixture directory for evidence, then discard only that fixture
when authorized. No production config or database rollback is needed.

**No authorized live command exists.** The pilot CLI supports synthetic scheduling and simulated delivery. A future release must supply a pinned reviewed revision, exact start/deadline,
destination confirmation, rights and data-access records, explicit launch approval,
tested host unit and expiry, backup/restore receipt and rollback command. A future
operator must fence the pilot first, stop new starts, isolate pending sends, preserve
audit history and reconcile ambiguous attempts before resuming the prior deployment.
Never restore over newer publication history. Do not change the existing bot's settings.

## Receipts and verdict

The private fixture run finished six slots and its completed resume returned identical
records. One fixture page holds ten rows and two pages per creator returned 20
per creator per slot, below the requested 30 cap. The ledger retained 40 distinct
keys from 240 examinations. There were no acquisition, delivery or reconciliation
attempts. Total CPU was 1.069 s rounded across slots, peak RSS 67,504 KiB and
fixture file growth between first and last receipts 94,208 bytes. Those are local
process measurements for compressed virtual time. They exclude the live bot.
The focused discovery, reply, Telegram reference and publication suite returned
115 passes and 88 skips. A separate rerun of the pilot, scanner and scheduler
returned 19 passes and 10 skips. PostgreSQL cases require a disposable instance.
Automated release clearance is pending. The existing coordination update is on
[#17](https://github.com/SoloMidMiram/CatsChannel/issues/17#issuecomment-8158531469).


[Fixture measurements](fixture-report.json) and [proposed bounds](plan.json).
Do not count synthetic observations as Shorts. A future authorized report must
bind configuration digest, head/tree SHA, source and destination, start and stop
reason. Per cycle retain coverage, request counts and quota, permission state,
latencies by stage, selected and skipped IDs with reasons, dedup keys, exact parent,
budget reservations, redacted acquisition and publication receipts, unknowns and
manual reconciliation state. Include CPU delta, peak RSS, database plus WAL growth
and measured network bytes per worker. File size cannot substitute for transfer bytes.
The fixture has no external adapters; zero sends and network requests are structural.
No host network byte meter or live acquisition timings have been qualified.

**Verdict:** historical scheduling evidence only. See the [subsequent observation run](observation.md). Prioritize (1) #51 metadata permission
and #22 media rights, (2) #21/#9 bounded host and recovery qualification, (3) #22/#8
moderated hosted-reference bridge and cross-provider dedup, (4) independent review
of observed receipts and a separate live authorization. The requested nine-channel,
50-per-creator expansion would need a separate scope decision.
