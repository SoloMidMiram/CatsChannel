# Private channel pilot · December 31 live checkpoint

**Running at 10:31 UTC on the VPS clock.** The owner authorized one separate item
and confirmed video and audio permissions for the nine roster channels for this
private pilot. At this checkpoint there were three confirmed video deliveries.
Two came from the roster. Six of nine total slots remained. The off-roster
qualification consumes one slot. Never replace a missing creator or fill a
vacant slot with an extra video from a served channel.

## What ran

The private runner used the source tree from the private-channel fix on top
of the original #65 stack. The host supplied its own orchestration and isolated
ledger. Main, the polling bot and the production publication ledger kept their
existing configuration. The tracked CAT-PILOT-02 metadata command is a separate
experiment. Its rehearsal and request budget cannot certify this route.

| Stage | Observed evidence | Remaining work |
| --- | --- | --- |
| Lists | MeTube checked nine fixed Shorts pages. Eight returned three IDs each, 24 distinct IDs in total. One returned zero and a separate channel check showed termination. | Retain unavailable status separately from inactivity. Preserve the two unrelated pending jobs. Verify cleanup if a list request loses its response. |
| Metadata | The corrected route ran yt-dlp with simulation and download disabled. It returned titles and view counts for the eight responding heads. | Keep captions, dates, duration and views nullable. Verify source binding where the extractor omits the channel ID. |
| Acquisition | The configured Telegram downloader returned MP4 files. A membership prompt delayed the supplied Short. The existing response was recovered using its source link after the owner completed the subscription. | Persist correlation and revoke on a changed session. Stop on membership, ambiguous replies and unrelated media. No automatic resend. |
| Library | FFprobe stream inspection, full FFmpeg decode, file size and SHA-256 checks passed on three items. | Test recovery with real process interruption in an independently controlled run. |
| Delivery | Three sendVideo attempts, three video responses, three confirmed ledger entries. Independent channel readback matched the message IDs and file sizes. Streaming was enabled. | Preserve scoped posting authority, moderation and reconciliation for ambiguous sends. Prove the final receipt ledger at closeout. |

The first roster transfer took 30.971 seconds and the next took 22.190 seconds.
The two corresponding Bot API calls each completed in about a second. The three
receipts are independent of earlier fixtures. Private destination coordinates,
content IDs, raw replies, credentials and evidence files stay off GitHub.

## Updated selection and timing

The original fresh-upload-only rule left previously observed heads idle. The owner
changed this during the window. Refresh the MeTube list just before each slot and
select the latest eligible unposted Short from that channel, regardless of age.
Check at most the first three IDs in list order. Skip previous use by source ID
and content digest. Use the private channel's pinned destination and require a
durable message receipt. Stop on uncertain delivery and inspect before recovery.

The clock started December 31 at 10:06:46 UTC. The exclusive deadline is January 1
at 10:06:46 UTC. The first of the seven rescheduled slots was confirmed at
10:28 UTC. The remaining targets are 14:07, 17:46, 21:26, 01:06, 04:45 and
08:25 UTC. The nine-post ceiling and channel exclusivity apply across restarts.
The host runs one worker with a file lock, pre-send reservations, resource limits,
an operator STOP and a fixed deadline. The observed rollout uses a private
SQLite store. Merge-time integration still needs a durable handoff to the normal
publication ledger so subsequent deployments can check these receipts.

## What to verify next

1. **#9 and #21** capture final receipts, errors, skipped slots, resource use,
   queue cleanup and stop reason. Exercise restart and ambiguous-outcome recovery.
2. **#7 and #8** agree on who may publish through every bot, review and pilot
   entry point. Keep approval for the private pilot scoped to its destination.
3. **#22 and #20** bring the private runner under source control, with acquisition
   provenance, a single posting authority and deduplication across stores.
4. **#18 and #19** reconcile the unavailable source and measure list coverage
   separately from Shorts classification. Keep #51 focused on use and deletion.

The service that sent the videos used PublicationService with the video-only
AiogramPublisher and private host checks. This evidence does not establish that
the standalone owner-ticket entry point was invoked. The private runner scripts
are outside this reviewed tree. The 24-hour outcome is pending.
