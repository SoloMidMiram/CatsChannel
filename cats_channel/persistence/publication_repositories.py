"""Flush-only durable delivery repository with optimistic ownership checks."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..publication.entities import Attempt, Publication, validate_transition
from ..publication.errors import PublicationError
from .models import (
    CatVideoSubmissionModel,
    PublicationAttemptModel,
    PublicationCapacityReservationModel,
    PublicationCapacityScopeModel,
    PublicationCreatorClaimModel,
    PublicationModel,
    ReplyEntryTokenModel,
)
from .repositories import _utc


def _publication(model):
    return Publication(
        model.id,
        model.post_id,
        model.destination_chat_id,
        model.state,
        model.version,
        model.current_attempt_id,
        model.error_category,
        model.markup_status,
        model.markup_token_digest,
        model.navigation_post_id,
        _utc(model.created_at),
        _utc(model.updated_at),
    )


def _attempt(model):
    return Attempt(
        model.id,
        model.publication_id,
        model.number,
        model.claim_token,
        _utc(model.started_at),
        _utc(model.completed_at) if model.completed_at else None,
        model.outcome,
        model.error_category,
        model.recovery,
    )


class SqlAlchemyPublicationRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def claim_creator(self, channel_id, thread_id):
        """One stable creator has one normal thread across all publication writers."""
        existing = await self._session.get(PublicationCreatorClaimModel, channel_id)
        if existing is None:
            try:
                async with self._session.begin_nested():
                    self._session.add(
                        PublicationCreatorClaimModel(
                            canonical_channel_id=channel_id, thread_id=thread_id
                        )
                    )
                    await self._session.flush()
            except IntegrityError:
                existing = await self._session.get(PublicationCreatorClaimModel, channel_id)
                if existing is None:
                    raise PublicationError("publication_creator_reconciliation_required") from None
        if existing is not None and existing.thread_id != thread_id:
            raise PublicationError("publication_creator_reconciliation_required")

    async def configure_capacity(self, scope_id, capacity):
        """Create a fixed-capacity scope; changes require an explicit migration."""
        import re

        if not isinstance(scope_id, str) or not re.fullmatch(
            r"(?:production|pilot:[A-Za-z0-9_-]{1,60})", scope_id
        ):
            raise PublicationError("publication_scope_invalid")
        if capacity is not None and (type(capacity) is not int or capacity < 1):
            raise PublicationError("publication_capacity_invalid")
        if scope_id.startswith("pilot:") and capacity is None:
            raise PublicationError("publication_capacity_invalid")
        existing = await self._session.get(PublicationCapacityScopeModel, scope_id)
        if existing:
            if existing.capacity == capacity:
                return
            if scope_id != "production" or existing.capacity is not None or capacity is None:
                raise PublicationError("publication_capacity_conflict")
            legacy = await self._session.scalar(
                select(func.count())
                .select_from(PublicationCapacityReservationModel)
                .where(PublicationCapacityReservationModel.scope_id == "legacy")
            )
            if legacy:
                raise PublicationError("publication_legacy_capacity_unresolved")
            result = await self._session.execute(
                update(PublicationCapacityScopeModel)
                .where(
                    PublicationCapacityScopeModel.id == scope_id,
                    PublicationCapacityScopeModel.capacity.is_(None),
                    PublicationCapacityScopeModel.reserved <= capacity,
                )
                .values(capacity=capacity)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                raise PublicationError("publication_capacity_conflict")
            return
        self._session.add(PublicationCapacityScopeModel(id=scope_id, capacity=capacity, reserved=0))
        await self._session.flush()

    async def reserve_capacity(self, submission_id, destination, scope_id):
        """Reserve capacity atomically with source ownership inside the caller transaction."""
        key = {"submission_id": submission_id, "destination_chat_id": destination}
        existing = await self._session.get(PublicationCapacityReservationModel, key)
        if existing:
            if existing.scope_id != scope_id:
                raise PublicationError("publication_scope_conflict")
            return
        result = await self._session.execute(
            update(PublicationCapacityScopeModel)
            .where(
                PublicationCapacityScopeModel.id == scope_id,
                (PublicationCapacityScopeModel.capacity.is_(None))
                | (PublicationCapacityScopeModel.reserved < PublicationCapacityScopeModel.capacity),
            )
            .values(reserved=PublicationCapacityScopeModel.reserved + 1)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise PublicationError("publication_capacity_unavailable")
        submission = await self._session.get(CatVideoSubmissionModel, submission_id)
        if submission is None:
            raise PublicationError("publication_not_eligible")
        provider, media_id = submission.source_provider, submission.source_media_id
        requested = (submission.provenance or {}).get("media", {}).get("requested_video")
        if provider == "telegram" and requested is not None:
            import re

            video_id = requested.get("video_id") if isinstance(requested, dict) else None
            if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                raise PublicationError("publication_identity_invalid")
            provider, media_id = "youtube", video_id
        self._session.add(
            PublicationCapacityReservationModel(
                **key, scope_id=scope_id, canonical_provider=provider, canonical_media_id=media_id
            )
        )
        await self._session.flush()

    async def release_capacity(self, submission_id, destination):
        key = {"submission_id": submission_id, "destination_chat_id": destination}
        existing = await self._session.get(PublicationCapacityReservationModel, key)
        if existing is None:
            return
        scope_id = existing.scope_id
        await self._session.delete(existing)
        await self._session.flush()
        result = await self._session.execute(
            update(PublicationCapacityScopeModel)
            .where(
                PublicationCapacityScopeModel.id == scope_id,
                PublicationCapacityScopeModel.reserved > 0,
            )
            .values(reserved=PublicationCapacityScopeModel.reserved - 1)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise PublicationError("publication_capacity_conflict")

    async def get(self, publication_id):
        model = await self._session.get(PublicationModel, publication_id, populate_existing=True)
        return _publication(model) if model else None

    async def get_for_post(self, post_id, chat_id):
        model = await self._session.scalar(
            select(PublicationModel)
            .where(
                PublicationModel.post_id == post_id, PublicationModel.destination_chat_id == chat_id
            )
            .execution_options(populate_existing=True)
        )
        return _publication(model) if model else None

    async def create(self, post_id, chat_id):
        model = PublicationModel(id=str(uuid4()), post_id=post_id, destination_chat_id=chat_id)
        self._session.add(model)
        await self._session.flush()
        await self._session.refresh(model)
        return _publication(model)

    async def _cas(self, publication, state, **values):
        validate_transition(publication.state, state)
        result = await self._session.execute(
            update(PublicationModel)
            .where(
                PublicationModel.id == publication.id,
                PublicationModel.version == publication.version,
                PublicationModel.state == publication.state,
                PublicationModel.current_attempt_id == publication.current_attempt_id,
            )
            .values(state=state, version=publication.version + 1, **values)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise PublicationError("publication_conflict")
        return await self.get(publication.id)

    async def transition(self, publication, state, *, category=None):
        # Owned outcomes must go through finish, never a bare transition.
        if publication.state in {"sending", "unknown"} or state == "sending":
            raise PublicationError("publication_transition_invalid")
        return await self._cas(publication, state, error_category=category)

    async def claim(self, publication, now: datetime):
        if publication.state != "pending":
            raise PublicationError("publication_conflict")
        number = (
            await self._session.scalar(
                select(func.max(PublicationAttemptModel.number)).where(
                    PublicationAttemptModel.publication_id == publication.id
                )
            )
            or 0
        ) + 1
        model = PublicationAttemptModel(
            id=str(uuid4()),
            publication_id=publication.id,
            number=number,
            claim_token=str(uuid4()),
            started_at=now,
        )
        await self._cas(publication, "sending", current_attempt_id=model.id, error_category=None)
        self._session.add(model)
        await self._session.flush()
        return _attempt(model)

    async def current_attempt(self, publication):
        model = await self._session.get(PublicationAttemptModel, publication.current_attempt_id)
        return _attempt(model) if model else None

    async def finish(self, publication, attempt, state, now, *, category=None, recovery=None):
        if attempt.publication_id != publication.id or attempt.id != publication.current_attempt_id:
            raise PublicationError("publication_conflict")
        values = (
            {"recovery": recovery}
            if publication.state == "unknown"
            else {
                "outcome": state,
                "completed_at": now,
                "error_category": category,
                "recovery": recovery,
            }
        )
        result = await self._session.execute(
            update(PublicationAttemptModel)
            .where(
                PublicationAttemptModel.id == attempt.id,
                PublicationAttemptModel.publication_id == publication.id,
                PublicationAttemptModel.claim_token == attempt.claim_token,
                PublicationAttemptModel.outcome
                == ("unknown" if publication.state == "unknown" else None),
            )
            .values(**values)
        )
        if result.rowcount != 1:
            raise PublicationError("publication_conflict")
        return await self._cas(publication, state, error_category=category)

    async def list_sending(self):
        return tuple(
            _publication(m)
            for m in await self._session.scalars(
                select(PublicationModel).where(PublicationModel.state == "sending")
            )
        )

    async def set_markup(self, publication_id, status):
        if status not in {"pending", "installed", "failed"}:
            raise PublicationError("publication_transition_invalid")
        await self._session.execute(
            update(PublicationModel)
            .where(PublicationModel.id == publication_id, PublicationModel.state == "confirmed")
            .values(markup_status=status)
        )

    async def replace_token(self, publication_id, digest):
        publication = await self.get(publication_id)
        if publication is None or publication.state != "confirmed":
            raise PublicationError("publication_transition_invalid")
        if publication.markup_token_digest:
            await self._session.execute(
                delete(ReplyEntryTokenModel).where(
                    ReplyEntryTokenModel.token_digest == publication.markup_token_digest,
                    ReplyEntryTokenModel.post_id == publication.post_id,
                )
            )
        await self._session.execute(
            update(PublicationModel)
            .where(PublicationModel.id == publication_id)
            .values(markup_token_digest=digest, markup_status="pending")
        )

    async def set_navigation(self, publication_id, child_post_id):
        await self._session.execute(
            update(PublicationModel)
            .where(PublicationModel.id == publication_id, PublicationModel.state == "confirmed")
            .values(navigation_post_id=child_post_id, markup_status="pending")
        )
