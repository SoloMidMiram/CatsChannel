"""Owner-invoked single-item CAT-PILOT-02 qualifications, isolated from discovery."""

import json
import os
import re
import time
from pathlib import Path

from .library import verify_download
from .publication.service import PublicationService
from .services.media_service import MediaService
from .youtube_urls import youtube_url

CONTROL = Path("/etc/cats-pilot-02")
STATE = Path("/var/lib/cats-pilot-02")


def _ticket(mode: str) -> dict:
    file = CONTROL / f"{mode}.json"
    for path in (CONTROL, file):
        attrs = path.lstat()
        if path.is_symlink() or attrs.st_uid or attrs.st_mode & 0o022:
            raise PermissionError("unsafe owner record")
    ticket = json.loads(file.read_bytes())
    if (
        ticket["decision"] != f"AUTHORIZE {mode.upper()} ONLY"
        or ticket["mode"] != mode
        or type(ticket["uid"]) is not int
        or not ticket["uid"] == os.getuid() != 0
        or type(ticket["start"]) is not int
        or type(ticket["deadline"]) is not int
        or not ticket["start"] <= time.time() < ticket["deadline"] <= ticket["start"] + 3600
        or ticket["rights_verified"] is not True
        or not ticket["rights_basis"].strip()
        or not ticket["acquisition_basis"].strip()
        or not re.fullmatch(r"[A-Za-z0-9_-]{11}", ticket["video_id"])
        or (STATE / "STOP").exists()
    ):
        raise PermissionError("invalid qualification scope")
    return ticket


def _reserve(ticket: dict) -> None:
    # Persist ownership before any side effect. A crash consumes the attempt.
    mode = ticket["mode"]
    if _ticket(mode) != ticket:
        raise PermissionError("owner record changed")
    with (STATE / f"{mode}.attempt").open("x") as stream:
        os.fchmod(stream.fileno(), 0o600)
        json.dump({"start": ticket["start"], "mode": mode}, stream)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(STATE, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    if _ticket(mode) != ticket:
        raise PermissionError("owner record revoked")


def qualify_acquisition(service: MediaService) -> dict:
    ticket = _ticket("acquisition")
    if ticket["backend"] != service.settings.media_backend or ticket["backend"] not in {
        "yt_dlp",
        "telegram_bot",
    }:
        raise PermissionError("method outside acquisition basis")
    video = ticket["video_id"]
    url = youtube_url(f"https://youtu.be/{video}")
    _reserve(ticket)
    item = service.acquire(url)
    verification = verify_download(service.settings, video)
    if (
        verification["status"] != "ok"
        or item.manifest["acquisition"]["backend"] != ticket["backend"]
    ):
        raise ValueError("acquisition validation failed")
    return {"mode": "acquisition", "download": item.status, "validation": verification}


async def qualify_publication(service: PublicationService):
    ticket = _ticket("publication")
    destination = ticket["destination"]
    if (
        type(destination) is not int
        or destination <= 0
        or service.destination != destination
        or service.transport.destination != destination
        or ticket["bot_id"] != service.transport.bot.id
    ):
        raise PermissionError("private destination required")
    async with service.unit_of_work() as uow:
        submission = await uow.submissions.get(ticket["submission_id"])
        if (
            submission is None
            or submission.status != "validated"
            or submission.source_media_id != ticket["video_id"]
            or submission.validation_evidence.get("full_decode") is not True
            or not re.fullmatch(r"[a-f0-9]{64}", ticket["sha256"])
            or submission.validation_evidence.get("sha256") != ticket["sha256"]
        ):
            raise PermissionError("unverified submission")
    _reserve(ticket)
    chat = await service.transport.bot.get_chat(destination)
    if chat.id != destination or chat.type != "private" or _ticket("publication") != ticket:
        raise PermissionError("private destination required")
    # PublicationService owns the durable claim, receipt and uncertain-send reconciliation.
    return await service.approve_pilot(submission.id)
