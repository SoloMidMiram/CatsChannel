# CAT-PILOT-02 · owner-controlled qualification

See the [live private delivery checkpoint](PRIVATE-WINDOW.md) for the separate roster run.

For the metadata worker start with the [launch checklist](DAY.md), [runbook](RUNBOOK.md) and
[mode boundaries and risks](CLEARANCE.md). The worker is an explicit one-shot
Linux process. No scheduler, timer or bot can activate it.

| State | Meaning |
| --- | --- |
| TECHNICAL_BLOCKED | Local checks failed or the exact owner configuration is missing or unusable. |
| READY | The local check passed. Only the owner issues the launch command. |
| RUNNING | The worker holds the exclusive lock and checkpoints reserved calls. |
| STOPPED | Operator stop, revocation or incomplete window. Inspect the stop reason. |
| COMPLETED | All 216 slots succeeded and the UTC deadline was reached. |
| FAILED | A safety fence, ambiguous dispatch or provider error terminated the run. |

The worker uses [channels.list](https://developers.google.com/youtube/v3/docs/channels/list)
with the exact channel ID, reads
[contentDetails.relatedPlaylists.uploads](https://developers.google.com/youtube/v3/docs/channels#contentDetails.relatedPlaylists.uploads)
and passes that opaque ID to [playlistItems.list](https://developers.google.com/youtube/v3/docs/playlistItems/list).
It rejects channel or video-owner mismatch. It never constructs a playlist ID.
The old UUSH prefix was an undocumented experiment. Upload membership gives
no Shorts classification. A page is limited to 30 items and 128 KiB.
The request budget covers both methods, even after a restart. Resolution
commits with the request record. Identity comparisons stay within a channel.
Live reports keep roster order and operational counters. Synthetic per-source
content counts are confined to fixture runs. No ranking or pooled creator metrics.

[Original day](day/results.json), [one-hour](one-hour/results.json) and
[earlier offline](offline/results.json) receipts describe superseded candidates.
Git history at PR #65 head before this revision retains their original scope.
No live API, acquisition, publication or host qualification was performed for this revision.
