"""Generate bounded HTML captions. No message bodies, uploader handles or arbitrary URLs."""

import unicodedata
from html import escape

from .persistence.entities import CatVideoSubmission
from .submission_provenance import RequestedVideo


def display_text(value: str | None, *, limit: int = 120) -> str:
    """Strip controls and bidi overrides and keep each display field on one line."""
    clean = "".join(
        c for c in value or "" if c.isspace() or not unicodedata.category(c).startswith("C")
    )
    return " ".join(clean.split())[:limit]


def short_count(value: int) -> str:
    for unit, suffix in ((10**9, "B"), (10**6, "M"), (1000, "K")):
        if value >= unit:
            tenths = value * 10 // unit
            whole, fraction = divmod(tenths, 10)
            return f"{whole}.{fraction}{suffix}" if fraction and whole < 100 else f"{whole}{suffix}"
    return str(value)


def video_lines(request: RequestedVideo, title: str | None) -> list[str]:
    text = escape(display_text(title) or f"YouTube · {request.video_id}")
    lines = [f'<a href="https://www.youtube.com/watch?v={request.video_id}">{text}</a>']
    author = display_text(request.channel_name, limit=80)
    if request.channel:
        label = author or (request.channel if request.channel.startswith("@") else "Channel Shorts")
        lines.append(
            f'<a href="https://www.youtube.com/{request.channel}/shorts">{escape(label)}</a>'
        )
    elif author:
        lines.append(escape(author))
    counts = [("❤️", request.likes), ("👁", request.views), ("💬", request.comments)]
    stats = "  ·  ".join(f"{icon} {short_count(n)}" for icon, n in counts if n is not None)
    if stats:
        lines.append(stats)
    return lines


def link_caption(submission: CatVideoSubmission, *, review: bool) -> str | None:
    if submission.media_origin != "telegram_native":
        return None
    media = submission.provenance.get("media", {})
    record = media.get("requested_video")
    if not record:
        sender = display_text(media.get("sender_display_name"), limit=80)
        return f"🎥 {escape(sender)}" if sender else None
    request = RequestedVideo.model_validate(record)
    data = submission.media_metadata
    lines = video_lines(request, data.get("title"))
    if review:
        duration = int(data["duration_seconds"])
        size = submission.validation_evidence["size_bytes"] / (1024 * 1024)
        lines.append(
            f"{duration // 60}:{duration % 60:02d} · {data['width']}×{data['height']} · {size:.1f} MiB"
        )
        if request.correlation == "unthreaded":
            lines.append("Separate downloader response. Verify that this clip matches the link.")
    return "\n".join(lines)
