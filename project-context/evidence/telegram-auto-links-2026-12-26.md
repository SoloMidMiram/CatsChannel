# Automatic private YouTube links

Set `TELEGRAM_AUTO_LINKS=true` in the private bot environment and restart the single poller.
The feature defaults to off. It needs the existing Telethon user session for the private
admin and the optional userbot dependencies. Check `TELEGRAM_DOWNLOADER_BOT` first.
The external operator can associate the canonical video link with your signed-in account.
Only send links you have permission to share and reuse.

Paste one original HTTPS watch, Shorts or youtu.be video link in the private admin chat.
CatsChannel first inspects the matching outgoing Telegram message. It reuses an eligible
document even if the preview includes a player. If only a thumbnail, player or no preview
is available, the admin session sends one watch URL stripped of tracking parameters to
the configured bot. A busy session, identity mismatch, changed message or policy violation
stops processing. The app never clicks menus, pays, retries or switches providers. The
automatic path only contacts Telegram. The third party handles any origin access.

The relay accepts a standalone Telegram video within 45 MiB and 180 seconds or tighter
configured limits. The reply must come from the resolved bot after the request and any
explicit reply must target that request. A separate response can belong to a prior request.
Check it against the original before approving. The owner session sends the existing document
by Telegram reference once as a reply in the private CatsChannel chat. CatsChannel matches
the returning video by a one-use caption, original message and size. The VPS does no media
download or local decoding. Metadata checks cannot verify playback, rights or source identity.

With `TELEGRAM_AUTO_REVIEW=true`, paste a single link or send a Telegram video in the
private admin conversation to submit it for review. Review is required before publication.
With automatic review disabled, a bare link returns only a private receipt. The inspection
command `/preview` remains read-only. Explicit media commands still use the configured backend.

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
snapshots supplied by Telegram contacts. No extra metadata network request is made.

Only direct Telegram uploads display the sender's name as submitted at intake. The current
private pilot accepts only its owner. No forwarded caption, account ID, mention link,
tracking query or downloader advertising is copied. The review copy keeps the technical
details and response warning for manual validation. Approved link posts use the compact
caption. Prior posts retain their existing captions. Caption attribution does not select
or create a publication thread.

The submission retains Telegram
file identity, reported dimensions and a separate record of the requested ID and response
association. Only approval generates the destination post with the short caption. In a shared
private pilot, reviewers see the pending copy and, after approval, a separate destination copy
in that same channel. Reject leaves the video unpublished. A failed review send leaves the
submission saved for inspection without an automatic resend.

One attempt runs at a time for up to 180 seconds with up to 15 additional seconds for the
Bot API receipt. Messages over 90 seconds old are skipped. The poller saves the latest
claimed timestamp and message number beside the private session to suppress redelivery
across restarts. A new paste is a new request. If delivery is uncertain, check the chat
before resending. After a restart a late receipt cannot join a different pending submission.
To disable, set `TELEGRAM_AUTO_LINKS=false` and restart the poller.
