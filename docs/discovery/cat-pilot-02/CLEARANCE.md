# CAT-PILOT-02 · provider and launch decision

**Deferred.** [Issue #51](https://github.com/SoloMidMiram/CatsChannel/issues/51) remains open with a pending
written determination. The issue has no comments granting permission. Its
[repository memo](../YOUTUBE_API_POLICY_AND_RETENTION.md) records the historical
review. Current terms must be rechecked before a live decision. The worker
validates hashes of operator-installed receipts. A human must verify the
authenticity and scope of each decision before installing those records.

## Source and issue findings

- [#63](https://github.com/SoloMidMiram/CatsChannel/pull/63) at `cc7762c2db6f65f16ab3c00b8fbf27f78f50ee9b` targets `main`. GitHub reported open, successful head CI and zero submitted reviews.
- [#64](https://github.com/SoloMidMiram/CatsChannel/pull/64) at `7466ba98930d7d22a68a5eed4a32f8f50fbd712e` targets `codex/telegram-intake-review-and-reply-chains`. GitHub reported open, draft, successful head CI and zero submitted reviews.

The 49-file #63 change includes hosted Telegram intake and optional reactive
metadata refresh for two creators. A new private link can also cause acquisition.
The 27-file #64 change adds a targeted scanner, virtual spacing and simulated
dispatch. Its virtual clock and disabled manifest cannot supervise this host.
The separate worker reads only #64's stable creator roster. The original code
and rehearsal receipts have zero changes. Revalidate #63 and #64 in order before
source integration. Prior CI applies only to the base revisions.

- #17 owns source viability. Confirm the nine public IDs via an approved method
  before using them. The experimental playlist is not independent Shorts evidence.
- #21 owns bounded orchestration, overlap exclusion and missed-slot policy. One
  SQLite file and a local file lock cover one host window. Recovery and retries
  have offline evidence. Distributed scheduling and deployment remain open.
- #22 owns independent acquisition permission, exact source handoff, moderation
  and media validation. No such path is invoked by this worker.
- #9 owns supervision and recovery. Verify UTC, memory pressure, accounting,
  host outage, stop and deletion on the isolated installation.
- #51 owns the written determination. #20 owns longer-lived retention and restore
  controls. Both remain open.

## Proposed disclosure

One operator would privately compare nine separately owned YouTube channels on
one VPS. Each approved check uses one fixed credentialed playlistItems request,
up to 30 rows, no pagination. The experimental playlist convention is inherited
from #19. The following projection comes from the source candidate.

```text
"route": HOST + "/youtube/v3/playlistItems",
            "part": "snippet,contentDetails",
            "playlistId": "UUSH" + channel[2:],
            "fields": "nextPageToken,items(snippet(videoOwnerChannelId),contentDetails(videoId,videoPublishedAt))",
```

The proposed data includes the input stable channel roster, matching API owner
ID, video ID, nullable UTC publication time, observation time, detail about
limited pages and normalized outcomes. Discard cursor values and raw bodies.
Compare identities across observations and owners. Count duplicates, calculate
first-observation age, item freshness, owner-level coverage and uncertainty.
Sort creators in a single private operator report. Store a local identity ledger
and private JSON/CSV outputs including resource, timing and outcome summaries.
No OAuth, handles lookup, enrichment, audience metrics, media access, bot calls,
redistribution, recommendations to viewers or publication bridge.

## Exact outstanding decisions

1. **Written provider determination.** Obtain permission for the full input
   population, experimental source, private operator audience, unrelated-owner
   combination, identity comparisons, derived statistics, ordering, storage and
   export. Verify handle-to-owner evidence with a permitted source. An API key
   establishes neither data permission nor redistribution rights. Defer on doubt
   and consider creator-supplied catalogs with independent permission.
2. **Terms and quota review.** Revisit the latest provider rules, allowed route,
   access method, service audience and project restrictions. Determine actual
   request costs and headroom for the entire 216-attempt budget alongside existing
   project usage. Verify restricted key delivery and egress. Never rotate projects,
   switch to a downloader, browser or alternate route to avoid a refusal.
3. **Retention approval.** Bind fields, provenance, deletion and revocation to
   the exact plan. Proposed purge by start + 48 hours, or sooner on withdrawal.
   Re-pin if a shorter limit applies. Require encrypted private storage,
   independently enforced expiry, deletion of temporary files and all copies,
   inaccessible-item and withdrawal drills, and restore suppression. Exclude all
   backups and snapshots. Destroy the run on revocation. Test loss of host and
   timer outage before ingestion. SQLite deletion alone cannot erase snapshots.
4. **Separate launch authorization.** Record the decision under #51. Require
   explicit operator consent to this exact revision, machine, non-root UID,
   evidence readers, source, UTC start and deadline, route, quota, disposal and
   abort conditions. Verify synchronized UTC and memory, swap and storage health.
   The current host clock passed the offline preflight. There is no approved UTC start.

## Daily schedule review

The one-hour profile is retired. Apply for the [nine-owner, 216-check scope](REQUEST.md).
The [accelerated schedule](DAY.md) proves only local execution. No new authorization
or live evidence. Recheck the fixed route, cross-source identity comparisons,
derived monitoring and ranking, retention, and revocation tests for this specific
24-hour interval. Fresh reviewer and owner sign-off is required.

## Technical disposition for the day candidate

Review in order #63 → #64 → the isolated metadata branch. A change to the roster,
worker, request cap, runtime or privacy scope invalidates the plan digest. The worker
source pin lives in RUNBOOK.md. Human source acceptance and operational acceptance
remain separate. No CI result from either base is transferred to this source head.
The earlier permission files and reports remain historical. Use the updated day
packet even if an earlier proposal later receives a response.
