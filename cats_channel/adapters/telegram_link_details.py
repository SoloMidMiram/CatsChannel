"""Read optional attribution from Telegram. Never fetch links or retain whole captions."""

import re
from decimal import Decimal
from urllib.parse import urlsplit

from ..link_caption import display_text
from ..youtube_urls import youtube_url

_CHANNEL = re.compile(r"(?:@[a-zA-Z0-9._-]{3,30}|channel/UC[a-zA-Z0-9_-]{22})")
_NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,15}(?:\.[0-9]{1,2})?[KMB]?)"
_LABELS = {"likes": r"❤️?|👍|likes?", "views": r"👁️?|👀|views?", "comments": r"💬|comments?"}
_SEPARATOR = r"\s*[:：]?\s*"


def _count(text: str, label: str) -> int | None:
    pattern = rf"(?:{label}){_SEPARATOR}({_NUMBER})(?=$|[\s·|,•])|(?<!\S)({_NUMBER})\s*(?:{label})(?=$|[\s·|,•])"
    values = set()
    for before, after in re.findall(pattern, text, re.IGNORECASE):
        token = (before or after).replace(",", "").upper()
        multiplier = {"K": 1000, "M": 10**6, "B": 10**9}.get(token[-1])
        if multiplier:
            count = Decimal(token[:-1]) * multiplier
        elif "." in token:
            continue
        else:
            count = int(token)
        if count <= 10**15:
            values.add(int(count))
    return values.pop() if len(values) == 1 else None


def channel_path(url: str) -> str | None:
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != "https" or parts.netloc.lower() not in {
        "www.youtube.com",
        "m.youtube.com",
        "youtube.com",
    }:
        return None
    path = parts.path.strip("/").removesuffix("/shorts")
    return path if _CHANNEL.fullmatch(path) else None


def preview_fields(author: str | None) -> dict:
    name = display_text(author, limit=80)
    if not name or name.casefold() == "youtube":
        return {}
    if name.startswith("@") and _CHANNEL.fullmatch(name):
        return {"channel": name}
    path = channel_path(name)
    if path:
        return {"channel": path}
    if "@" in name or "://" in name or "www." in name:
        return {}
    return {"channel_name": name}


def response_fields(reply, canonical: str, *, require_match: bool = False) -> dict:
    """Only take explicit figures and channel paths from the relevant video reply."""
    from telethon.tl import types

    text = (reply.raw_text or "")[:2048]
    links = [(m[0].rstrip(".,)"), "") for m in re.finditer(r"https://[^\s<>]+", text)]
    for entity, label in (
        reply.get_entities_text(types.MessageEntityTextUrl)
        if getattr(reply, "entities", None)
        else []
    ):
        links.append((entity.url, label))
    matches = set()
    channels = {}
    for url, label in links:
        path = channel_path(url)
        if path:
            channels[path] = display_text(label, limit=80)
            continue
        try:
            matches.add(youtube_url(url))
        except ValueError:
            continue
    if require_match and matches != {canonical}:
        raise ValueError("Missing or conflicting video reference")
    if (matches and matches != {canonical}) or (not reply.reply_to_msg_id and not matches):
        return {}
    fields = {}
    if len(channels) == 1:
        path, label = next(iter(channels.items()))
        fields["channel"] = path
        if label and not re.search(r"@|://|www\.|[a-z0-9]\.[a-z]{2,}\b", label, re.IGNORECASE):
            fields["channel_name"] = label
    for name, pattern in _LABELS.items():
        value = _count(text, pattern)
        if value is not None:
            fields[name] = value
    return fields
