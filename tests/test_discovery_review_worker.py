"""Offline discovery-to-review recovery; no provider or Telegram calls."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from test_discovery import IDS, OPERATOR, SyntheticResolver, service
from test_discovery_ledger import claim
from test_reply_chains import chain_database as _chain_database
from test_submission_contracts import library_item

from cats_channel.discovery.domain import Candidate, PageResult, WatchlistError
from cats_channel.discovery.review_worker import DiscoveryReviewWorker
from cats_channel.reply_chains.service import ReplyChainService

chain_database = _chain_database


def observed(channel, video="abcdefghijk"):
    return Candidate(
        channel,
        video,
        datetime.now(UTC),
        "youtube_uush",
        title="Cat",
        published_at=datetime.now(UTC) - timedelta(days=1),
        classification="shorts_playlist",
        evidence=("video_owner_channel_id",),
    )


async def put(db, entry, item, *, allowed):
    lease = await claim(db, entry.id)
    async with db.unit_of_work() as uow:
        return await uow.discovery.record_page(
            lease,
            PageResult((item,), "complete"),
            items_examined=1,
            requests=1,
            expires_at=datetime.now(UTC) + timedelta(days=1),
            allow_provider_observations=allowed,
            coverage_through=datetime.now(UTC),
        )


async def test_real_observation_requires_explicit_opt_in(chain_database):
    db = chain_database
    entry = (await service(db, SyntheticResolver()).register(IDS[0], operator=OPERATOR)).entry
    with pytest.raises(WatchlistError, match="data_category_unapproved"):
        await put(db, entry, observed(IDS[0]), allowed=False)
    await put(db, entry, observed(IDS[0]), allowed=True)
    async with db.unit_of_work() as uow:
        rows = await uow.discovery.list_candidates(entry.id, now=datetime.now(UTC))
    assert rows[0]["current"]["category"] == "provider"


async def test_worker_recovers_after_intent_failure_without_duplicate_download(
    chain_database, tmp_path, monkeypatch
):
    db = chain_database
    entry = (await service(db, SyntheticResolver()).register(IDS[0], operator=OPERATOR)).entry
    await put(db, entry, observed(IDS[0]), allowed=True)
    item = library_item(tmp_path)
    item.manifest["metadata"]["channel_id"] = IDS[0]
    media = AsyncMock()
    media.acquire_async.return_value = item
    review = AsyncMock()
    chains = ReplyChainService(db.unit_of_work)
    original = chains.create_normal_intent
    calls = 0

    async def fail_once(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            from cats_channel.reply_chains.errors import ReplyChainError

            raise ReplyChainError("reply_chain_unavailable")
        return await original(*args)

    monkeypatch.setattr(chains, "create_normal_intent", fail_once)
    worker = DiscoveryReviewWorker(
        db.unit_of_work, media_service=media, chains=chains, review_service=review
    )
    assert await worker.run_channel(entry.id) == ()
    with pytest.raises(Exception, match="reply_chain_unavailable"):
        await worker.run_channel(entry.id, enabled=True)
    result = await worker.run_channel(entry.id, enabled=True)
    assert result[0].outcome == "queued"
    assert result[0].submission_id
    media.acquire_async.assert_awaited_once()
    review.enqueue.assert_awaited_once_with(result[0].submission_id)
    async with db.unit_of_work() as uow:
        submission = await uow.submissions.get(result[0].submission_id)
        intent = await uow.intents.get_for_submission(submission.id)
    assert submission.source_channel_id == IDS[0]
    assert intent.mode == "normal_append" and intent.selected_parent_post_id is None


async def test_worker_rejects_mismatched_download_creator(chain_database, tmp_path):
    db = chain_database
    entry = (await service(db, SyntheticResolver()).register(IDS[0], operator=OPERATOR)).entry
    await put(db, entry, observed(IDS[0]), allowed=True)
    media, review = AsyncMock(), AsyncMock()
    media.acquire_async.return_value = library_item(tmp_path)
    worker = DiscoveryReviewWorker(
        db.unit_of_work,
        media_service=media,
        chains=ReplyChainService(db.unit_of_work),
        review_service=review,
    )
    with pytest.raises(WatchlistError, match="candidate_source_mismatch"):
        await worker.run_channel(entry.id, enabled=True)
    review.enqueue.assert_not_awaited()


async def test_pipeline_disabled_does_not_run_scheduler_or_worker(chain_database):
    from cats_channel.discovery.review_worker import DiscoveryReviewPipeline

    scheduler, worker = AsyncMock(), AsyncMock()
    worker._uow = chain_database.unit_of_work
    pipeline = DiscoveryReviewPipeline(scheduler, worker)
    assert await pipeline.run_due() == ()
    scheduler.run_due.assert_not_awaited()
    worker.run_channel.assert_not_awaited()


async def test_real_scan_to_review_offline_and_repeat_is_idempotent(chain_database, tmp_path):
    from cats_channel.discovery.domain import ProviderConfiguration
    from cats_channel.discovery.scanner import FetchedPage, OneShotScanner
    from cats_channel.persistence import TelegramMessageRef
    from cats_channel.review.service import ReviewService

    db = chain_database
    entry = (await service(db, SyntheticResolver()).register(IDS[0], operator=OPERATOR)).entry
    provider = AsyncMock()
    provider.page.return_value = FetchedPage(PageResult((observed(IDS[0]),), "complete"), 1)
    scanner = OneShotScanner(
        db.unit_of_work,
        provider,
        configuration=ProviderConfiguration("youtube_uush"),
        allow_provider_observations=True,
    )
    assert (await scanner.scan(cycle="one"))[0].state == "completed"
    item = library_item(tmp_path)
    item.manifest["metadata"]["channel_id"] = IDS[0]
    media, transport, publisher = AsyncMock(), AsyncMock(), AsyncMock()
    media.acquire_async.return_value = item
    transport.send_review.return_value = TelegramMessageRef(-100456, 12)
    review = ReviewService(
        db.unit_of_work,
        transport=transport,
        publication_service=publisher,
        review_chat_id=-100456,
        destination_chat_id=-100789,
        admin_user_id=42,
    )
    worker = DiscoveryReviewWorker(
        db.unit_of_work,
        media_service=media,
        chains=ReplyChainService(db.unit_of_work),
        review_service=review,
    )
    first = await worker.run_channel(entry.id, enabled=True)
    second = await worker.run_channel(entry.id, enabled=True)
    assert first[0].submission_id == second[0].submission_id
    media.acquire_async.assert_awaited_once()
    transport.send_review.assert_awaited_once()
    publisher.approve_pilot.assert_not_awaited()


async def test_synthetic_and_provider_observations_cannot_share_a_candidate(chain_database):
    db = chain_database
    entry = (await service(db, SyntheticResolver()).register(IDS[0], operator=OPERATOR)).entry
    await put(db, entry, observed(IDS[0]), allowed=True)
    lease = await claim(db, entry.id, cycle="synthetic-other")
    async with db.unit_of_work() as uow:
        with pytest.raises(WatchlistError, match="candidate_category_mismatch"):
            await uow.discovery.record_page(
                lease,
                PageResult(
                    (Candidate(IDS[0], "abcdefghijk", datetime.now(UTC), "synthetic"),), "complete"
                ),
                items_examined=1,
                requests=1,
                coverage_through=datetime.now(UTC),
                expires_at=datetime.now(UTC) + timedelta(days=1),
            )


@pytest.mark.parametrize("scheduler_kind", ["staggered", "four_hour"])
async def test_pipeline_retries_final_slot_handoff_after_restart(
    chain_database, tmp_path, monkeypatch, scheduler_kind
):
    from cats_channel.discovery.domain import ProviderConfiguration
    from cats_channel.discovery.review_worker import DiscoveryReviewPipeline
    from cats_channel.discovery.scanner import FetchedPage, OneShotScanner
    from cats_channel.discovery.scheduler import (
        OfflineDiscoveryScheduler,
        StaggeredDiscoveryScheduler,
    )
    from cats_channel.reply_chains.errors import ReplyChainError

    db = chain_database
    await service(db, SyntheticResolver()).register(IDS[0], operator=OPERATOR)
    provider = AsyncMock()
    provider.page.return_value = FetchedPage(PageResult((observed(IDS[0]),), "complete"), 1)
    scanner = OneShotScanner(
        db.unit_of_work,
        provider,
        configuration=ProviderConfiguration("youtube_uush"),
        allow_provider_observations=True,
    )
    now = datetime.now(UTC).replace(microsecond=0)
    if scheduler_kind == "staggered":
        scheduler = StaggeredDiscoveryScheduler(
            scanner,
            clock=lambda: now,
            first_slot=now,
            channel_ids=(IDS[0],),
            deadline=now + timedelta(seconds=1),
        )
    else:
        now = now.replace(hour=(now.hour // 4) * 4, minute=0, second=0)
        scheduler = OfflineDiscoveryScheduler(scanner, clock=lambda: now, first_slot=now)
    item = library_item(tmp_path)
    item.manifest["metadata"]["channel_id"] = IDS[0]
    media, review = AsyncMock(), AsyncMock()
    media.acquire_async.return_value = item
    chains = ReplyChainService(db.unit_of_work)
    original = chains.create_normal_intent
    calls = 0

    async def fail_once(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ReplyChainError("reply_chain_unavailable")
        return await original(*args)

    monkeypatch.setattr(chains, "create_normal_intent", fail_once)
    worker = DiscoveryReviewWorker(
        db.unit_of_work, media_service=media, chains=chains, review_service=review
    )
    with pytest.raises(ReplyChainError, match="reply_chain_unavailable"):
        await DiscoveryReviewPipeline(scheduler, worker).run_due(enabled=True)
    async with db.unit_of_work() as uow:
        assert len(await uow.discovery.pending_review_handoffs()) == 1
    if scheduler_kind == "staggered":
        assert scheduler.next_slot is None
    else:
        assert scheduler.next_due > now
    # A fresh pipeline with no future scheduler slots must recover the committed scan.
    empty_scheduler = AsyncMock()
    empty_scheduler.run_due.return_value = ()
    new_worker = DiscoveryReviewWorker(
        db.unit_of_work, media_service=media, chains=chains, review_service=review
    )
    result = await DiscoveryReviewPipeline(empty_scheduler, new_worker).run_due(enabled=True)
    assert result[0].outcome == "queued"
    media.acquire_async.assert_awaited_once()
    review.enqueue.assert_awaited_once()
    async with db.unit_of_work() as uow:
        assert not await uow.discovery.pending_review_handoffs()
    assert await DiscoveryReviewPipeline(empty_scheduler, new_worker).run_due(enabled=True) == ()
    review.enqueue.assert_awaited_once()


async def test_expired_pending_scan_is_not_acknowledged(chain_database):
    from sqlalchemy import update

    from cats_channel.discovery.review_worker import DiscoveryReviewPipeline
    from cats_channel.persistence.models import discovery_review_handoffs

    db = chain_database
    entry = (await service(db, SyntheticResolver()).register(IDS[0], operator=OPERATOR)).entry
    await put(db, entry, observed(IDS[0]), allowed=True)
    async with db.engine.begin() as connection:
        await connection.execute(
            update(discovery_review_handoffs).values(
                expires_at=datetime.now(UTC) - timedelta(seconds=1)
            )
        )
    scheduler, worker = AsyncMock(), AsyncMock()
    worker._uow = db.unit_of_work
    with pytest.raises(WatchlistError, match="discovery_handoff_expired"):
        await DiscoveryReviewPipeline(scheduler, worker).run_due(enabled=True)
    scheduler.run_due.assert_not_awaited()
    worker.run_channel.assert_not_awaited()
    async with db.unit_of_work() as uow:
        assert len(await uow.discovery.pending_review_handoffs()) == 1


async def test_pending_marker_survives_scheduler_failure_after_scan(chain_database):
    from cats_channel.discovery.review_worker import DiscoveryReviewPipeline

    db = chain_database
    entry = (await service(db, SyntheticResolver()).register(IDS[0], operator=OPERATOR)).entry
    scheduler, worker = AsyncMock(), AsyncMock()
    worker._uow = db.unit_of_work
    worker.run_channel.return_value = ("queued",)

    async def completed_then_failed(**kwargs):
        await put(db, entry, observed(IDS[0]), allowed=True)
        raise RuntimeError("later slot failed")

    scheduler.run_due.side_effect = completed_then_failed
    with pytest.raises(RuntimeError, match="later slot failed"):
        await DiscoveryReviewPipeline(scheduler, worker).run_due(enabled=True)
    worker.run_channel.assert_not_awaited()
    scheduler.run_due.side_effect = None
    scheduler.run_due.return_value = ()
    assert await DiscoveryReviewPipeline(scheduler, worker).run_due(enabled=True) == ("queued",)
    worker.run_channel.assert_awaited_once_with(entry.id, enabled=True)
    async with db.unit_of_work() as uow:
        assert not await uow.discovery.pending_review_handoffs()


async def test_scan_and_pending_marker_roll_back_together(chain_database):
    db = chain_database
    entry = (await service(db, SyntheticResolver()).register(IDS[0], operator=OPERATOR)).entry
    lease = await claim(db, entry.id)
    with pytest.raises(RuntimeError, match="rollback"):
        async with db.unit_of_work() as uow:
            await uow.discovery.record_page(
                lease,
                PageResult((observed(IDS[0]),), "complete"),
                items_examined=1,
                requests=1,
                expires_at=datetime.now(UTC) + timedelta(days=1),
                coverage_through=datetime.now(UTC),
                allow_provider_observations=True,
            )
            raise RuntimeError("rollback")
    async with db.unit_of_work() as uow:
        assert not await uow.discovery.pending_review_handoffs()
        assert not await uow.discovery.list_candidates(entry.id, now=datetime.now(UTC))
