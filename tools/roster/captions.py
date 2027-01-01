"""Safe Telegram HTML caption for an authorized roster video."""

import re
import unicodedata
from html import escape


def roster_caption(title: str, handle: str, video_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("invalid video id")
    if not re.fullmatch(r"@[A-Za-z0-9_.-]{3,30}", handle):
        raise ValueError("invalid channel handle")
    clean = "".join(c for c in title if c.isspace() or not unicodedata.category(c).startswith("C"))
    clean = " ".join(clean.split())[:140]
    if not clean:
        raise ValueError("missing title")
    return (
        f'{escape(clean)}\n<a href="https://www.youtube.com/shorts/{video_id}">{escape(handle)}</a>'
    )


def confirmed_parent(db, channel_id: str, destination: int) -> int | None:
    """Resolve the confirmed destination projection of a creator's current tail."""
    threads = db.execute(
        "select tail_post_id from cat_threads where source_provider='youtube' and source_channel_id=?",
        (channel_id,),
    ).fetchall()
    if not threads:
        return None
    if len(threads) != 1 or not threads[0][0]:
        raise ValueError("creator thread is not ready")
    refs = db.execute(
        "select r.message_id from telegram_message_refs r "
        "join publications p on p.post_id=r.post_id and p.destination_chat_id=r.chat_id "
        "where r.post_id=? and r.chat_id=? and r.purpose='destination' and p.state='confirmed'",
        (threads[0][0], destination),
    ).fetchall()
    if len(refs) != 1 or refs[0][0] <= 0:
        raise ValueError("creator tail is not confirmed")
    return refs[0][0]
