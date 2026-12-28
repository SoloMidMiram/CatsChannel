# Private listing refresh, 2026-12-28 UTC

The owner authorized automatic metadata-only creator catalog refresh on link intake
for the two previously verified creators. Stable channel IDs came from the existing
listing snapshots and were checked against both stored thread tails before activation.
The first per-item output probe exposed an incomplete listing. The final bounded
single JSON playlist mode verified the enclosing creator and individual owner IDs
where present. A cold read through the resolver into a temporary catalog returned
65 entries across the pair, matched both known ID/title pairs and contained a
previously unseen usable ID for each creator. No origin video bytes, cookies,
credentials or retries were used for this query. No bot submission was made.

Focused synthetic tests exercised the media gate, lookup and private review boundary.
Simulated block and challenge cases killed the child and persisted a pause through
a second lookup; the dispatcher never relayed the request. The isolation preflight
was ready before restart. The single project poller was restarted with the two
approved IDs and the previously configured catalog. A separate read verified one
poller, both original thread tails, both cached matches and private readiness.

The active miss path checks only the first 50 Shorts per creator. A persisted
challenge marker pauses further remote checks until the operator clears it.
Live publication for a pasted cold miss remains untested. This is separate from
watchlist scheduling or automated channel ingestion.
