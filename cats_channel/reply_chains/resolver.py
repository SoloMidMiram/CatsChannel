"""Database-backed reply entry with explicit actor authorization and safe denial."""

from collections.abc import Awaitable, Callable

from ..persistence.entities import TelegramMessageRef
from ..reply_tokens import ReplyTarget
from .service import ReplyChainService, token_digest

ActorAuthorizer = Callable[[int, ReplyTarget], Awaitable[bool]]


class DatabaseReplyTargetResolver:
    def __init__(self, service: ReplyChainService, *, authorize_actor: ActorAuthorizer) -> None:
        self._service = service
        self._authorize_actor = authorize_actor

    async def resolve(self, token: str, *, actor_id: int) -> ReplyTarget | None:
        try:
            digest = token_digest(token)
            if type(actor_id) is not int or actor_id <= 0:
                return None
            async with self._service.unit_of_work() as uow:
                entry = await uow.reply_tokens.get(digest)
                now = self._service.now()
                if (
                    entry is None
                    or entry.revoked_at is not None
                    or (entry.expires_at is not None and entry.expires_at <= now)
                    or entry.created_at > now
                ):
                    return None
                return await self._authorized_post(uow, entry.post_id, actor_id)
        except Exception:  # noqa: BLE001 - all unavailable entries have the same safe result
            return None

    async def resolve_message(
        self, reference: TelegramMessageRef, *, actor_id: int
    ) -> ReplyTarget | None:
        """Honor a private reply only if its video already has a published destination."""
        try:
            if type(actor_id) is not int or actor_id <= 0 or reference.chat_id != actor_id:
                return None
            async with self._service.unit_of_work() as uow:
                projection = await uow.projections.get_by_reference(reference)
                if (
                    projection is None
                    or projection.purpose != "private"
                    or not projection.submission_id
                ):
                    return None
                post = await uow.threads.get_post_for_submission(projection.submission_id)
                if post is None:
                    return None
                return await self._authorized_post(uow, post.id, actor_id)
        except Exception:  # noqa: BLE001 - unavailable and unauthorized look identical
            return None

    async def _authorized_post(self, uow, post_id, actor_id):
        post = await uow.threads.get_post(post_id)
        if post is None:
            return None
        thread = await self._service._thread(uow, post.thread_id)
        if thread.root_post_id is None:
            return None
        await self._service._ancestry(uow, thread, post.id)
        target = ReplyTarget(post.id, thread.id)
        if not await self._authorize_actor(actor_id, target):
            return None
        await self._service._projection(uow, post.id)
        return target
