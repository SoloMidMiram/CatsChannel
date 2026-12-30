# CAT-PILOT-02 · metadata qualification

**Live decision: BLOCKED.** The deployment-host preflight reported zero provider
requests and an unsynchronized UTC clock. No live start, credentials, worker unit
or production state was provisioned. The [operator procedure](RUNBOOK.md) is staged.
[Source and authorization review](CLEARANCE.md) names the missing evidence.

## What was measured

One offline Linux process ran a deterministic provider against a virtual day
in a new private SQLite directory. There was no wall-clock soak. The synthetic
provider returns a historical clip, then one new clip per subsequent cycle.
The creator IDs and order are from the unchanged [#64 roster](../cat-pilot-01/plan.json).
Recheck the handle-to-ID mapping with authorized identity evidence before launch.
No API-derived live observations were collected. **All nine real sources are unranked.**

- [Per-creator CSV](offline/creators.csv) and [full JSON](offline/results.json)
- [54 UTC slots](offline/checks.csv) and [attempt log](offline/attempts.csv)
- [Worker and host measurements](offline/resources.csv) and [sanitized local preflight](offline/preflight.json)

### 1. Per-creator performance: synthetic input

Offsets repeat from the approved T at four-hour intervals. All timestamps in the
example CSV use a fixed synthetic epoch. Creator aliases are labels from #64.

| Creator alias | UTC offset | Observed | Distinct | Pre-window | In window | Repeats |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| @ThatLittlePuff | 00:00:00 | 6/6 | 6 | 1 | 5 | 15 |
| @OscarsFunnyWorld | 00:26:40 | 6/6 | 6 | 1 | 5 | 15 |
| @ChefCatChangAn666 | 00:53:20 | 6/6 | 6 | 1 | 5 | 15 |
| @Kittisaurus | 01:20:00 | 6/6 | 6 | 1 | 5 | 15 |
| @OwlKitty | 01:46:40 | 6/6 | 6 | 1 | 5 | 15 |
| @waltersanti | 02:13:20 | 6/6 | 6 | 1 | 5 | 15 |
| @KittyCatsHub | 02:40:00 | 6/6 | 6 | 1 | 5 | 15 |
| @wildcatlife0 | 03:06:40 | 6/6 | 6 | 1 | 5 | 15 |
| @Hosico_cat | 03:33:20 | 6/6 | 6 | 1 | 5 | 15 |

### 2. Discovery reliability

The replay completed 54/54 checks and 54 local adapter calls. Zero external requests,
retries, media operations or publications. Offline success only establishes schedule
and accounting behavior. Record per-call HTTP status, failure category, elapsed time,
attempt, provider delay and body bytes. The local adapter's latency distribution
measures Python fixture overhead. Live provider latency is unknown.
The denominator stays 54 even after early termination. Report empty, unavailable,
truncated, late, interrupted and backoff slots separately. A successful empty page
does not establish useful inventory. An access error or ambiguous call stops the run.

### 3. Infrastructure

| Quantity | Observed on VPS during offline execution |
| --- | ---: |
| Process high-water RSS | 33.58 MiB |
| Host available memory, minimum / total | 1.82 / 3.73 GiB |
| Swap occupied / total | 2.17 / 3.00 GiB |
| Active check CPU | 0.125 process seconds |
| Free storage, minimum | 9.27 GiB |
| Sampled database maximum | 40 KiB |
| Provider traffic | 0 requests, 0 payload bytes |
| Host interface movement during checks | 32420 bytes received, 30833 bytes sent |

Host counters include concurrent workloads. CPU and network deltas cover active
checks. Read service-wide counters through the runbook to cover startup, waits and
shutdown. Host swap occupancy warrants checking active swap-in/out and service
pressure before authorizing a day. There is no 24-hour host measurement yet.

### 4. Duplicates and freshness

The replay produced **189 observations, 54 unique IDs, 9 pre-window publications,
45 in-window publications, 135 repeated observations**, zero within-page duplicates
and zero unknown times. The identity key is the provider video ID. A creator or
publication timestamp conflict rolls back the page and stops collection.
Count duplicates in a response separately. Retain one row per ID per successful
check and preserve the original first sighting. The accounting invariants are

- Observations = unique + repeats.
- Unique = pre-window + in-window + unknown time.
- Rows examined on successful pages = observations + within-page duplicates.

A first sighting of an older item belongs to historical inventory even on check six.
Missing or future timestamps remain uncertain. A visible upload published in the
window counts once. Observation age uses the first completed response timestamp.
Visibility prior to that response and missed publications outside page one are unknown.

### 5. Source viability and uncertainty

Rank only a cleared live set by successful slot count, then unique in-window
publications. Ties share rank. Stable input position orders tied rows for display.
Each simulated creator tied at rank one by construction. The descriptive 95% Wilson
interval for 6/6 is approximately 61–100%. Checks share a project, host and route,
so dependencies can make that interval optimistic. The one-page experimental
playlist cannot determine complete recall, true Shorts classification, or channel
quality. Trending scores, viewer counts and media quality are outside this run.

### 6. Reporting boundary

The JSON contains one manifest, termination reason, distributions and a per-source
table. CSV timestamps are Unix UTC seconds. Slot and creator indices start at zero.
A missing measurement is null or empty. No IDs from individual videos, cursors,
raw titles, provider error bodies or API keys appear in logs or exported results.
The source IDs in the synthetic CSV come from the public roster. The identity
join and publication timestamps reside in private SQLite for the permitted window.
Reload the reports after any authorized restart. The run ID binds JSON to the private
directory. Each file is replaced atomically. Read a completed set under the lock.

### 7. Recommendation for a later three-video pilot

Wait for the real cohort. A candidate needs at least five successful checks,
one confirmed fresh observation and manual verification of creator identity,
publication time and Shorts membership. Review limited pages, outages and
provider delays before interpreting low counts. If coverage is poor, investigate
the provider first. When all separate rights, delivery, moderation and operator
gates clear, choose two different clips from one qualified creator and one from a
second. Confirm one root, its same-creator reply and a second independent root in
a private destination. Retain hosted references, explicit review and ambiguous-send
reconciliation. Stop at three and verify receipts. No downstream job is created here.

## Evidence and source decision

The source pin and exact command are in the [runbook](RUNBOOK.md). See the
[measurement contract](DESIGN.md) for rate, checkpoint and observation semantics.
All outputs under offline/ are synthetic or local host measurements.
No video or ranking from this fixture qualifies for downstream delivery.
Approval receipts, raw operator files, host fingerprint, unredacted interface totals,
database, endpoint responses and logs are excluded.

The standalone tests passed 26 cases on this Linux checkout. The broader pilot,
discovery and experimental-adapter selection passed 127 and skipped 39 before the
final fixed-query cleanup. The larger suite on that earlier candidate had 1,004
passes and 153 skips. Two existing sandbox supervision tests failed on startup
process information. A separate isolated #64 replay of those two passed. A prior
#64 qualification also recorded intermittent failures. The finding remains open.
Ruff's security rules flagged runtime SQL construction from a private set of table
names. Fixed SELECT literals replaced it and each attempt is now ordered by slot
and retry. The focused suite and replay passed after the change. Automated checks
do not establish provider approval, an independent review or source acceptance.
Revalidate on the final integration head after #63 and #64. Owner decision pending.
