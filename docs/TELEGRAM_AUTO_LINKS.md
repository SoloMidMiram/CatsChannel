# Automatic private YouTube links

Set `TELEGRAM_AUTO_LINKS=true` in the private bot environment and restart the single poller.
The feature defaults to off. It needs the existing Telethon user session for the private
admin and the optional userbot dependencies. Check `TELEGRAM_DOWNLOADER_BOT` first.
The external operator can associate the canonical video link with your signed-in account.
Only send links you have permission to share and reuse.

Paste one original HTTPS watch, Shorts or youtu.be video link in the private admin chat.
If creator refresh is enabled, CatsChannel resolves the video ID against the
configured catalog and Shorts listings before starting the Telegram relay.
The relay inspects the matching outgoing Telegram message. It reuses an eligible
document even if the preview includes a player. If only a thumbnail, player or no preview
is available, the admin session sends one watch URL stripped of tracking parameters to
the configured bot. A busy session, identity mismatch, changed message or policy violation
stops processing. The app never clicks menus, pays, retries or switches providers. The
media relay only contacts Telegram. Creator refresh uses a separate metadata lookup.

The relay accepts a standalone Telegram video within 45 MiB and 180 seconds or tighter
configured limits. The reply must come from the resolved bot after the request and any
explicit reply must target that request. A separate response can belong to a prior request.
Check it against the original before approving. The owner session sends the existing document
by Telegram reference once as a reply in the private CatsChannel chat. CatsChannel matches
the returning video by a one-use caption, original message and size. The VPS does no media
download or local decoding. Metadata checks cannot verify playback, rights or source identity.

With `TELEGRAM_AUTO_REVIEW=true`, paste a single link or send a Telegram video in the
private admin conversation to submit it for review. By default the admin approves each clip.
With automatic review disabled, a bare link returns only a private receipt. The inspection
command `/preview` remains read-only. Explicit media commands still use the configured backend.

## Automatic approval for the private pilot

Set `TELEGRAM_AUTO_APPROVE=true` in the private environment and restart the single poller.
This requires `TELEGRAM_AUTO_LINKS=true`, `TELEGRAM_AUTO_REVIEW=true` and
`REVIEW_ISOLATION_MODE=private_pilot`. Set the switch back to `false` and restart
to resume manual review.

The default `TELEGRAM_AUTO_APPROVE_IDS=[]` uses the authenticated `ADMIN_USER_ID`.
To restrict it to specific admin IDs, use a JSON array of positive integers such as
`TELEGRAM_AUTO_APPROVE_IDS=[123456789,987654321]`. The bot currently admits one admin.
Adding an ID here grants no bot access. A configured list excluding the current
admin keeps that admin on manual review.

New bare links and direct videos from the eligible admin publish immediately without
a review card. This includes third-party results that arrived outside the original
reply chain. Keep manual review enabled when you need to check the returned clip.
Existing cards, explicit replies, and manual source selections retain manual review.
The bot records the actor, time and `auto_approve` decision before publication.
If the bot reports uncertain delivery, check the destination before resending.

## Creator metadata from flat Shorts listings

Set `TELEGRAM_SHORTS_CATALOG=.runtime/creator-shorts.jsonl` to an existing private
JSON Lines file. An empty file is valid for initial discovery. Set
`TELEGRAM_SHORTS_CREATORS` to a JSON array of one or two distinct stable
YouTube channel IDs, in lookup order. Restart the single poller after changing
the configuration. An empty array keeps the original offline catalog behavior.

Paste a single Short in the private bot conversation. The bot looks up the
case-sensitive video ID locally. On a miss it checks up to 50 recent Shorts per
configured creator in order, stopping at an exact match. Each child has a 25-second
deadline, uses a fixed channel Shorts URL, runs yt-dlp with flat extraction and
simulation, ignores plugins, configuration, proxies from the environment, and cookies,
and has zero retries. The lookup never sends a pasted URL to yt-dlp or requests a
video stream. The ordinary Telegram relay and approval policy run after a match.

The bot validates the enclosing channel ID and any available clip owner ID.
It atomically merges listing fields into the 2 MB catalog, retaining older entries.
Known IDs use their saved titles and creator paths. The original source of a cached
entry must be trusted. Counts are optional. A miss outside both recent windows or a
listing failure stops that submission before the downloader, review or publication.
Optionally set `TELEGRAM_SHORTS_VIDEO_API_KEY` to perform one YouTube Data API
known-video lookup after a completed listing miss. The returned video ID and stable
creator ID must match the request and a configured creator. This checks creator
identity, not Shorts membership; it does not add the result to the Shorts catalog.
Provider errors still stop before relay. The key must meet the separate live API
policy and qualification requirements. A handle hint cannot override this scope. With automatic refresh disabled, a cache
miss still uses the normal Telegram attribution path.

A YouTube challenge, access denial or rate limit stops the lookup and creates
`<catalog>.blocked`. Future misses stay paused through restarts. Already known
IDs remain usable offline. The owner can remove the marker after resolving the
block. The bot performs no scheduled scans or automatic resubmissions. The optional
known-video fallback performs one detail lookup on a completed listing miss.
Creator names and video titles are linked separately from hashtags.

## Reply placement

1. An active authorized reply link selects its exact published post. A private Telegram
   reply to an accepted video also targets that exact post once it has been published.
   An unavailable private video parent stops intake. Reply to an earlier video in the
   admin chat or open the published post’s reply button.
2. A manual source selected through `/post` overrides automatic grouping.
3. Otherwise, a relayed video with a known YouTube channel ID or handle appends to that
   channel’s chain. Handles are case-insensitive, UC IDs are case-sensitive. These are
   different identifiers. Without a trusted mapping, aliases do not merge. A display name
   or the account sending the link is insufficient. Every distinct video without a usable
   creator key starts a fresh thread.
   When Telegram omits the path, the private owner can supply a handle or a YouTube
   channel URL on the second line of the same message. For example, send

   ```text
   https://www.youtube.com/shorts/abcdefghijk
   @PawCats
   ```

   Only the video link enters the relay. An existing channel path from Telegram takes
   precedence. Check the linked creator in the review caption before approving.
4. Direct native videos group by the authenticated sender's numeric identity, without
   storing it in the thread label. A change to the display name does not split the chain.

Normal posts reply to the current tail when approved. Exact replies create a side branch
without moving that tail. Review copies never become parents. Automatic placement keeps the
file's Telegram provider and unresolved acquisition evidence. The owner-selected routing
policy does not verify creator identity. Internal automatic groups stay out of the manual
source picker. Existing posts, review items and thread history retain their original placement.

## Captions

For new submissions the title links to the requested video. Missing titles fall back to
the video ID. Telegram preview authors can supply a name or handle. An HTTPS YouTube
channel path or handle supplies the Shorts link. A display name alone stays plain.
The optional stats row shows reported likes, views and comments. The relay reads labeled
figures from the downloader's returned video caption. A detached response must also
identify the requested video. Unknown and conflicting counts are omitted. Counts are
snapshots from Telegram or available listing fields. No individual video detail request is made.

Only direct Telegram uploads display the sender's name as submitted at intake. The current
private pilot accepts only its owner. No forwarded caption, account ID, mention link,
tracking query or downloader advertising is copied. The review copy keeps the technical
details and response warning for manual validation. Approved link posts use the compact
caption. Prior posts retain their existing captions. Caption attribution does not select
or create a publication thread.

The submission retains Telegram
file identity, reported dimensions and a separate record of the requested ID and response
association. Only approval generates the destination post with the short caption. In a shared
private pilot with one channel for both roles, watch the clip in the private bot chat.
The channel receives a text card with link previews disabled and Approve and Reject buttons.
Approval publishes one video. The card records the decision and loses its buttons.
Separate review channels still receive a video preview.
Reject leaves the video unpublished. A failed review send leaves the
submission saved for inspection without an automatic resend.

One attempt runs at a time for up to 180 seconds with up to 15 additional seconds for the
Bot API receipt. Messages over 90 seconds old are skipped. The poller saves the latest
claimed timestamp and message number beside the private session to suppress redelivery
across restarts. A new paste is a new request. If delivery is uncertain, check the chat
before resending. After a restart a late receipt cannot join a different pending submission.
To disable, set `TELEGRAM_AUTO_LINKS=false` and restart the poller.
