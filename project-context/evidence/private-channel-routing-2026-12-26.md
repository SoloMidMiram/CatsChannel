# Two approved links in the private pilot, 2026-12-26 UTC

The owner identified the test pair as two Shorts by one channel. Read-only inspection
of the poller log showed pending normal appends at 18:23:46 and 18:23:50 followed by
two confirmed deliveries and approvals at 18:24:05 and 18:24:14. The destination
projections for those submissions mapped to distinct threads, each with a null parent
and an automatic standalone source key. The media provenance for each contained a
requested video ID and correlation only. The first was an unthreaded response and the
second was a preview document. The stored source identity and creator name were empty.

An independent Telegram check of the two destination posts found two videos with no
reply header or linked channel. The test exercised the unknown-creator fallback.
Same-creator automatic association still needs a pilot with matching creator paths.
No message was sent and no publication state was changed by this check.
