# CAT-PILOT-02 owner authority and operating risks

The project owner removed the external receipt gate because a correspondence
workflow could indefinitely delay even a bounded metadata observation. The former
application check compared files to supplied hashes. Matching bytes established
neither permitted use nor host readiness. The root-installed owner decision now
binds the installed source, roster, worker UID, host, interpreter, exact UTC window,
operation and budget. Revocation, expiry, provider denials and local safety
limits still stop dispatch. Source acceptance and launch are separate decisions.

Issue #51 tracks uncertainty about permitted uses, visibility, repeated observations,
derived fields and deletion. Before choosing a window the owner assesses the
actual use against the [provider policies](https://developers.google.com/youtube/terms/developer-policies),
project restrictions, quota, retention and any applicable law or rights limits.
Stop on a restriction or access denial. Never rotate projects to evade quota or
access controls. An unresolved risk can lead the owner to withhold launch.
The worker requires no correspondence, case number, external approval receipt or hash field
for those reviews. The prior [policy memo](../YOUTUBE_API_POLICY_AND_RETENTION.md)
covers the broader proposed discovery system.

Minimize data to private first-page observations. Scope video history by roster slot
owner. Keep raw API responses, credentials and URLs out of logs. Restrict access to
the owner. Keep SQLite and reports on encrypted private storage. Purge by T+48 h
or earlier on withdrawal, deletion request or a shorter applicable deadline.
Test expiry and restore suppression on the deployment host. Report access expiry
does not remove files. The host must enforce cleanup even after a worker crash.

## Separate qualification decisions

The metadata executable accepts only metadata. It has no application settings,
media or Telegram path. No automatic transfer from observation to intake is allowed.
For a separate owner invocation use the application service functions in
[cats_channel/pilot_qualification.py](../../../cats_channel/pilot_qualification.py)
with the existing configured services. These are isolated integration entry points,
outside the metadata installation. Their live behavior is unqualified.

Use a separate unprivileged UID and empty private 0700 /var/lib/cats-pilot-02
on an isolated qualification host. The owner installs one root-controlled
0440 /etc/cats-pilot-02/{mode}.json for the service group. Supply the exact mode,
decision, uid, start and deadline (integer UTC seconds, at most one hour),
video_id, acquisition_basis, rights_verified true and rights_basis. Record the
source, grant, method, territory, intended use and expiry applicable to that item.
Each mode consumes its exclusive attempt before external work. Keep the attempt
file after interruption. Remove the owner record and touch STOP to prevent new
work. Stop the process and revoke its dedicated credentials for immediate shutdown.

* **Acquisition** uses acquisition.json, decision `AUTHORIZE ACQUISITION ONLY`
  and an explicitly permitted backend (yt_dlp or telegram_bot). Invoke
  `qualify_acquisition(media_service)` for that single video. Establish the method
  independently, including any onward transfer to a downloader. The application
  validates the library manifest, source, digest, playback and current policy.
  An existing cache hit cannot qualify a fresh download. No automatic submission.
* **Publication** uses publication.json, decision `AUTHORIZE PUBLICATION ONLY`,
  bot_id, destination (numeric chat ID), submission_id and sha256.
  Verify publication and distribution rights independently. Invoke
  `await qualify_publication(publication_service)` on an isolated pilot database
  with the private bot transport. For a private channel, set destination_type to
  `private_channel` explicitly. Pin the exact configured negative channel ID,
  use AiogramPublisher with video_only=True, and verify posting permission.
  A public alias or linked discussion rejects delivery. The default private
  user scope accepts positive IDs only. Video-only dispatch refuses documents
  and treats missing video evidence as uncertain. Verify the validated submission, exact digest,
  chat type and coordinates. Inspect the durable claim and Telegram projection.
  For unknown outcomes use PublicationService.reconcile with independent chat
  and message evidence or proof of non-delivery. Never resend on timeout.

Earlier [one-hour](CLEARANCE-HOUR.md) and [day](CLEARANCE-24H.md) proposals
explain the retired process. Their receipts have historical scope only.

## Live delivery follow-up

The [December 31 private checkpoint](PRIVATE-WINDOW.md) records the successful
owner item and two roster videos after the earlier interruption. Use MeTube for
lists, yt-dlp for metadata only and the Telegram downloader for media. The
owner-supplied item remains outside the roster and counts against the overall cap.

## Historical interruption before the downloader returned media

A bounded public feed check found eight responding sources and one unavailable
account. One recent item returned a login challenge with zero playable formats.
The configured Telegram destination reported a private channel with posting
permission. The previous positive-user-only check rejected that channel. The
isolated candidate adds an opt-in private channel and video receipt check.
Validation tools were staged in private storage. Real acquisition, playback,
delivery, interruption recovery and the day-long window remain unqualified.
Source discovery alone cannot verify rights to the media and audio.

The owner then authorized an off-roster, single-item qualification including video
and audio. Its public player advertised a progressive MP4. The application's
yt-dlp path reported authentication required. The downloader bot offered a
subscription menu. Local MeTube accepted a single job and ended with no formats.
No library file or channel message resulted. Keep the two existing pending
MeTube jobs undisturbed. Retain the failed pilot job for diagnosis.
