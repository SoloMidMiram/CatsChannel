"""Explicit, bounded discovery-to-review handoff; no scheduler or live activation."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime

from ..reply_chains.errors import ReplyChainError
from ..submissions import (
    LibraryManifestSourceResolver,
    SubmissionError,
    SubmissionRequest,
    SubmissionService,
    local_media_from_library_item,
)
from .domain import Status, WatchlistError


@dataclass(frozen=True)
class ReviewHandoff:
    video_id: str
    outcome: str
    submission_id: str | None = None


class DiscoveryReviewWorker:
    """Queue verified local media from Shorts-playlist observations for review."""

    def __init__(self, unit_of_work, *, media_service, chains, review_service):
        self._uow = unit_of_work
        self._media = media_service
        self._chains = chains
        self._review = review_service
        self._submissions = SubmissionService(unit_of_work, LibraryManifestSourceResolver())

    async def run_channel(self, watchlist_id: str, *, enabled: bool = False, limit: int = 1000):
        if enabled is not True:
            return ()
        async with self._uow() as uow:
            entry = await uow.watchlist.get(watchlist_id)
            if not entry or not entry.enabled or entry.retired or entry.status != Status.RESOLVED:
                raise WatchlistError("watchlist_ineligible")
            rows = await uow.discovery.list_candidates(
                watchlist_id, now=datetime.now(UTC), limit=limit
            )
        if len(rows) == limit:
            raise WatchlistError("discovery_candidate_limit")
        results = []
        # Publish timestamps are needed to queue older observations first.
        rows = sorted(
            rows, key=lambda row: (row["current"].get("published_at") or "", row["video_id"])
        )
        for row in rows:
            current = row["current"]
            if not (
                row["provider"] == "youtube"
                and current.get("category") == "provider"
                and current.get("method") == "youtube_uush"
                and current.get("classification") == "shorts_playlist"
                and current.get("published_at")
                and "video_owner_channel_id" in current.get("evidence", ())
            ):
                continue
            results.append(await self._handoff(entry, row["video_id"]))
        return tuple(results)

    async def _handoff(self, entry, video_id: str) -> ReviewHandoff:
        async with self._uow() as uow:
            existing = await uow.submissions.get_by_source_media("youtube", video_id)
        if existing is None:
            media = local_media_from_library_item(
                await self._media.acquire_async(f"https://www.youtube.com/watch?v={video_id}")
            )
            if (
                media.backend != "yt_dlp"
                or media.source_provider != "youtube"
                or media.source_media_id != video_id
                or media.source_metadata.channel_id != entry.channel_id
            ):
                raise WatchlistError("candidate_source_mismatch")
            media = replace(
                media, provenance={**media.provenance, "discovery_watchlist_id": entry.id}
            )
            try:
                created = await self._submissions.submit(SubmissionRequest(media=media))
            except SubmissionError as error:
                if error.code != "duplicate_media":
                    raise
            else:
                async with self._uow() as uow:
                    existing = await uow.submissions.get(created.submission_id)
            if existing is None:
                async with self._uow() as uow:
                    existing = await uow.submissions.get_by_source_media("youtube", video_id)
        if existing is None:
            raise WatchlistError("discovery_submission_unavailable")
        if (
            existing.source_channel_id != entry.channel_id
            or existing.source_identity_status != "verified"
            or existing.placement_mode != "normal_append"
            or existing.provenance.get("media", {}).get("discovery_watchlist_id") != entry.id
            or not existing.thread_id
        ):
            return ReviewHandoff(video_id, "already_submitted", existing.id)
        async with self._uow() as uow:
            intent = await uow.intents.get_for_submission(existing.id)
        if intent is None:
            try:
                await self._chains.create_normal_intent(existing.id, existing.thread_id)
            except ReplyChainError:
                async with self._uow() as uow:
                    intent = await uow.intents.get_for_submission(existing.id)
                if intent is None:
                    raise
        if intent is not None and (
            intent.thread_id != existing.thread_id
            or intent.mode != "normal_append"
            or intent.selected_parent_post_id is not None
        ):
            raise WatchlistError("discovery_intent_conflict")
        await self._review.enqueue(existing.id)
        return ReviewHandoff(video_id, "queued", existing.id)


class DiscoveryReviewPipeline:
    """Drain durable scan handoffs before and after each scheduled scan tick."""

    def __init__(self, scheduler, worker: DiscoveryReviewWorker):
        self._scheduler = scheduler
        self._worker = worker

    async def _drain(self):
        async with self._worker._uow() as uow:
            pending = await uow.discovery.pending_review_handoffs()
        handoffs = []
        for item in pending:
            expires = item["expires_at"]
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=UTC)
            if expires <= datetime.now(UTC):
                raise WatchlistError("discovery_handoff_expired")
            handoffs.extend(await self._worker.run_channel(item["watchlist_id"], enabled=True))
            async with self._worker._uow() as uow:
                await uow.discovery.finish_review_handoff(item["run_id"])
        return handoffs

    async def run_due(self, *, enabled: bool = False):
        if enabled is not True:
            return ()
        handoffs = await self._drain()
        await self._scheduler.run_due(enabled=True)
        handoffs.extend(await self._drain())
        return tuple(handoffs)
