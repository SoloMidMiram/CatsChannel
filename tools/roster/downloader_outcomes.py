"""Classify downloader replies without retaining their text or assuming attribution."""

import re

from cats_channel.youtube_urls import youtube_url


def classify(messages, *, sender_id, request_id, canonical, previously_unattributed=False):
    matches = []
    saw_other = False
    for message in messages:
        if message.sender_id != sender_id or message.id <= request_id:
            continue
        text = (message.raw_text or "").lower()
        buttons = " ".join(
            getattr(button, "text", "") or "" for row in (message.buttons or []) for button in row
        ).lower()
        if re.search(r"subscrib|join (?:the |our )?(?:channel|group)", text + " " + buttons):
            return "subscription", None
        if re.search(
            r"account.{0,30}(?:restrict|blocked|banned)|(?:restrict|blocked|banned).{0,30}account|sign[ -]?in|login required",
            text,
        ):
            return "account_restriction", None
        if not message.video:
            if getattr(message, "document", None) is not None:
                return "unsupported_media", None
            saw_other = True
            continue
        links = [getattr(x, "url", "") or "" for x in (message.entities or [])]
        links += re.findall(r"https://[^\s]+", message.raw_text or "")
        associated = False
        for link in links:
            try:
                associated = youtube_url(link.strip()) == canonical
            except ValueError:
                pass
            if associated:
                break
        if not associated:
            return "ambiguous_response", None
        matches.append(message)
    if len(matches) > 1 or (matches and (saw_other or previously_unattributed)):
        return "ambiguous_response", None
    if not matches:
        return ("unattributed_response" if saw_other else "no_response"), None
    msg = matches[0]
    document = getattr(msg, "document", None)
    file = getattr(msg, "file", None)
    if document is None or getattr(document, "mime_type", None) != "video/mp4":
        return "unsupported_media", None
    duration = getattr(file, "duration", None)
    if (
        not isinstance(duration, (int, float))
        or isinstance(duration, bool)
        or not 0 < duration <= 60
    ):
        return "invalid_duration", None
    size = getattr(file, "size", None)
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= 20 * 1024**2:
        return "unsupported_media", None
    return "matched", msg
