# Implementation plan

The [current acceptance matrix](DISCOVERY_ACCEPTANCE_MATRIX.md) defines work
package order and qualification gates. The research contracts below remain the
provider and persistence design baseline.

Research baseline `0d498a469f530eccd7b8b289a92334516f97d3a4` includes merged
watchlist PR #45. The [provider comparison](PROVIDER_COMPARISON.md) recommends the
Data API as the first identity/metadata adapter, subject to separately authorized
credential/quota qualification. [Experiments](EXTRACTION_EXPERIMENTS.md) distinguish
historical observations, offline replay and unexecuted live proposals.

| PR slice | Dependency | Reviewable acceptance |
| --- | --- | --- |
| #18 production resolver | D1 registry already merged | channels.list ID/forHandle normalization, strict returned identity, no arbitrary URL fetch; timeout/cancellation/quota/auth fixtures; authorization before provider calls |
| #19 provider protocol and API adapter | existing Entry/Candidate/PageResult; agree envelope with #20 | uploads playlist and metadata batching, bounded pagination, null preservation, classification unknown by default; explicit page/error semantics and no media calls |
| #20 ledger migration and repositories | existing watched_channels UUID and agreed #19 contracts | unique provider/video rows, immutable source, atomic observation/checkpoint CAS, actual SQLite/PostgreSQL migrations and rollback/restart tests |
| #19/#20 one-shot scanner integration | provider plus ledger | two-page success, second-page failure, expiry restart, duplicates, bounded backfill and partial observation commits without completed-watermark advancement |
| Optional #19 Shorts-tab adapter | explicit provider selection and approved metadata-only evidence | pinned yt-dlp output, ownership/timeout cleanup, known nulls, tab evidence, no automatic fallback; full pagination qualification before unattended use |
| #21 single-process orchestration | qualified scanner and durable run ownership | fake clock, overlap/stale-owner fencing, one-channel failure isolation, persisted retry budgets, backlog/reporting and dry-run side-effect checks |
| #21 host scheduling documentation | one-shot acceptance | one operator-reviewed four-hour scheduler, persistent state and host-offline recovery procedure; activation separately authorized |
| #22 acquisition bridge | future separate scope | explicit permissions, durable handoff and human moderation; discovery remains independently usable |

Each implementation PR must use current main, a precise diff, focused and supported
full tests, context validation/generation and Ubuntu/Windows/PostgreSQL CI on its
actual head. Preserve initial failures. Do not rerun live probes as a CI prerequisite.
Provider and ledger implementation can proceed independently after their envelope
and failure semantics are agreed. A production resolver and #19 adapter may share
a small transport/configuration boundary without creating a generic orchestration
framework or another source registry.

## Repository inspection and reconciliation

Current sources are [discovery](../../cats_channel/discovery/),
[SQLAlchemy registry](../../cats_channel/persistence/discovery_repositories.py),
[model owner](../../cats_channel/persistence/models.py),
[UoW](../../cats_channel/persistence/database.py),
[watchlist migration](../../alembic/versions/0008_discovery_watchlist.py),
[ledger migration](../../alembic/versions/0009_discovery_ledger.py) and
[one-shot recovery tests](../../tests/test_discovery_scanner.py). Existing MediaService is single-video
acquisition and must not enumerate channels. Bot intake, review, publication and
their recovery owners remain independent of metadata discovery.

README accurately introduces D1 and defers live resolution/scans. Repository and
workflow maps retain earlier baseline tables plus a D1 correction; add a prominent
current-state view in a separate reconciliation slice rather than erasing evidence.
The historical YouTube investigation must retain its original dates and failures.
The roadmap and Issues #17-#22 contain October planning baselines. Before implementing
the next slices, update #18 to merged registry/remaining resolver, #19 to the agreed
provider semantics, and #20 to reuse watched_channels instead of creating a registry.
Keep #21/#22 open. This research PR does not alter their checklists or claim delivery.

## CAT-PILOT-01 preparatory branch

[Preflight, synthetic evidence and operational blockers](cat-pilot-01/README.md)
track the two-creator experiment under #17. Use the existing #51 data-clearance
gate before collecting real performance observations. Under #21 qualify the
host-level worker and the fixed deadline independently from the offline clock.
Under #22 require rights evidence and a hosted-only transfer into normal review.
#9 owns restart and reconciliation evidence. The owner must authorize a specific
pinned launch after these checks. No change to release or permission status.

The [nine-creator discovery cadence](cat-pilot-01/staggered.md) now uses one
creator every 26 minutes 40 seconds. Each creator repeats every four hours.
Verify per-creator dispatch under #21 before enabling any worker. This offline
preview leaves the existing two-creator rehearsal and delivery gates intact.

The [24-hour observation run](cat-pilot-01/observation.md) follows all nine
creator identities through the synthetic scanner, hosted intake, review and
publication services. The report records deadlines, interrupted delivery, thread
parents, captions and cost per slot. See #17, #21, #22 and #9 for live qualification.

## Remaining evidence gaps

No new channel/provider probes, API credentials or quota were used. Live resolver
behavior, provider pagination/expiry and unattended extraction remain unqualified.
Historical Honey evidence proves loaded tab membership only. API metadata does not
prove Shorts membership, rights or geometry. The next implementation must include
all synthetic cases in the experiment matrix before an opt-in live qualification.

The acceptance decision for this research is a documented design and replayable
offline evidence. It grants no scheduler activation, acquisition or release approval.

The [shared envelope and budget contract](AUTOMATION_ARCHITECTURE.md#shared-scan-envelope-acceptance-contract)
is frozen for D2/D3 implementation. The first integration acceptance is two synthetic
channels, two pages each, failed-page recovery, independent channel progress and
zero duplicates. Four-hour scheduler delivery follows this acceptance. The ordinary
pytest suite runs the historical fixture replay; this gate proves DTO compatibility
only. Live extraction and the recommended Data API adapter remain unqualified.

The [policy and retention decision](YOUTUBE_API_POLICY_AND_RETENTION.md) gates live API-backed discovery under #51. Keep the #18 resolver, #19 provider and #20 ledger independently reviewable. Scheduling (#21), media acquisition (#22) and link-only review (#52) retain independent acceptance criteria.

## CAT-PILOT-02 owner-controlled metadata observation

The [current runbook](cat-pilot-02/RUNBOOK.md) and [mode boundaries](cat-pilot-02/CLEARANCE.md)
supersede earlier pilot request packets. #51 tracks use and deletion risks.
#17 covers documented uploads observations. #21 retains its independent scheduler
criteria and #9 owns host qualification. #22 requires separate item-specific
acquisition and publication rights and qualification. Source integration follows
#63, #64, #65 with revalidation after changes to the stack.

### Private roster delivery follow-up

The [live checkpoint](cat-pilot-02/PRIVATE-WINDOW.md) covers the separate owner-run
workflow. Use the latest unposted eligible Short for each available creator.
The 24-hour private cadence differs from the #21 four-hour scheduling contract.
Keep one publication per creator and nine total including the qualification item.


### Opt-in discovery-to-review source path

`YouTubeShortsScanProvider` adapts the experimental UUSH listing to the scanner.
`OneShotScanner(..., allow_provider_observations=True)` explicitly permits bounded,
expiring provider observations; the default remains synthetic-only. The explicit
`DiscoveryReviewPipeline.run_due(enabled=True)` connects an injected scheduler to
`DiscoveryReviewWorker`, which admits matching provider observations, acquires a
validated yt-dlp library item, checks the exact video and creator, and queues a
normal intent for review. A durable provenance marker and the existing unique source
identity allow interrupted submissions and intents to be reconciled without a second
submission. Completed opt-in scans atomically record a durable review-handoff marker;
each tick drains markers before and after scanning, and removes one only after its
handoff succeeds. If the underlying retained observations expire, the marker remains
blocked for operator reconciliation rather than silently acknowledging lost data.
Migration 0010 does not infer handoffs from pre-migration completed runs; those runs
need explicit operator rescan or reconciliation. Review approval and publication remain separate. The pipeline does not
start a task, configure a host scheduler, migrate roster history, or authorize live
API use. The scan-claim repository still accepts only watchlist entries with synthetic
resolution evidence, so this source path does not yet admit real resolved creators.
UUSH classification, policy and retention, source rights, host operation, and the
shared authority with the standalone roster still require qualification.
