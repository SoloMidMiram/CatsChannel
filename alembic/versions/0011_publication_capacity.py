"""Add scoped publication reservations in the existing application database."""

import re

import sqlalchemy as sa

from alembic import op

revision = "0011_publication_capacity"
down_revision = "0010_discovery_review_handoffs"
branch_labels = None
depends_on = None


def upgrade():
    scopes = op.create_table(
        "publication_capacity_scopes",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("capacity", sa.Integer()),
        sa.Column("reserved", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint(
            "capacity IS NULL OR capacity > 0", name="ck_publication_capacity_positive"
        ),
        sa.CheckConstraint(
            "reserved >= 0 AND (capacity IS NULL OR reserved <= capacity)",
            name="ck_publication_capacity_reserved",
        ),
    )
    creator_claims = op.create_table(
        "publication_creator_claims",
        sa.Column("canonical_channel_id", sa.String(24), primary_key=True),
        sa.Column(
            "thread_id",
            sa.String(36),
            sa.ForeignKey("cat_threads.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
    )
    threads = sa.table(
        "cat_threads",
        sa.column("id", sa.String()),
        sa.column("source_provider", sa.String()),
        sa.column("source_channel_id", sa.String()),
        sa.column("root_post_id", sa.String()),
    )
    seen = {}
    for thread_id, provider, source_id in op.get_bind().execute(
        sa.select(threads.c.id, threads.c.source_provider, threads.c.source_channel_id).where(
            threads.c.root_post_id.is_not(None)
        )
    ):
        channel = None
        if provider == "youtube" and re.fullmatch(r"UC[A-Za-z0-9_-]{22}", source_id):
            channel = source_id
        elif provider == "telegram" and re.fullmatch(
            r"auto:youtube:channel/UC[A-Za-z0-9_-]{22}", source_id
        ):
            channel = source_id.removeprefix("auto:youtube:channel/")
        if channel is not None:
            if channel in seen and seen[channel] != thread_id:
                raise RuntimeError("Conflicting creator histories require reconciliation")
            seen[channel] = thread_id
    if seen:
        op.bulk_insert(
            creator_claims,
            [
                {"canonical_channel_id": channel, "thread_id": thread_id}
                for channel, thread_id in seen.items()
            ],
        )
    reservations = op.create_table(
        "publication_capacity_reservations",
        sa.Column(
            "submission_id",
            sa.String(36),
            sa.ForeignKey("cat_video_submissions.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("destination_chat_id", sa.BigInteger(), primary_key=True),
        sa.Column("canonical_provider", sa.String(32), nullable=False),
        sa.Column("canonical_media_id", sa.String(255), nullable=False),
        sa.UniqueConstraint(
            "canonical_provider",
            "canonical_media_id",
            "destination_chat_id",
            name="uq_publication_canonical_destination",
        ),
        sa.Column(
            "scope_id",
            sa.String(80),
            sa.ForeignKey("publication_capacity_scopes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
    )
    op.bulk_insert(
        scopes,
        [
            {"id": "production", "capacity": None, "reserved": 0},
            {"id": "legacy", "capacity": None, "reserved": 0},
        ],
    )
    posts = sa.table(
        "cat_posts", sa.column("id", sa.String()), sa.column("submission_id", sa.String())
    )
    publications = sa.table(
        "publications",
        sa.column("post_id", sa.String()),
        sa.column("destination_chat_id", sa.BigInteger()),
    )
    submissions = sa.table(
        "cat_video_submissions",
        sa.column("id", sa.String()),
        sa.column("source_provider", sa.String()),
        sa.column("source_media_id", sa.String()),
        sa.column("provenance", sa.JSON()),
    )
    connection = op.get_bind()
    for (provenance,) in connection.execute(
        sa.select(submissions.c.provenance).where(submissions.c.source_provider == "telegram")
    ):
        media = provenance.get("media", {}) if isinstance(provenance, dict) else None
        requested_video = media.get("requested_video") if isinstance(media, dict) else None
        if requested_video is not None:
            video_id = (
                requested_video.get("video_id") if isinstance(requested_video, dict) else None
            )
            if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                raise RuntimeError("Invalid historical requested video identity")
    requested = submissions.c.provenance["media"]["requested_video"]["video_id"].as_string()
    is_requested = sa.and_(submissions.c.source_provider == "telegram", requested.is_not(None))
    historical = (
        sa.select(
            posts.c.submission_id,
            publications.c.destination_chat_id,
            sa.literal("legacy"),
            sa.case((is_requested, "youtube"), else_=submissions.c.source_provider),
            sa.case((is_requested, requested), else_=submissions.c.source_media_id),
        )
        .select_from(
            posts.join(publications, posts.c.id == publications.c.post_id).join(
                submissions, submissions.c.id == posts.c.submission_id
            )
        )
        .distinct()
    )
    op.execute(
        sa.insert(reservations).from_select(
            [
                "submission_id",
                "destination_chat_id",
                "scope_id",
                "canonical_provider",
                "canonical_media_id",
            ],
            historical,
        )
    )
    op.execute(
        sa.update(scopes)
        .where(scopes.c.id == "legacy")
        .values(reserved=sa.select(sa.func.count()).select_from(reservations).scalar_subquery())
    )


def downgrade():
    connection = op.get_bind()
    active = connection.scalar(
        sa.text("SELECT COUNT(*) FROM publication_capacity_reservations WHERE scope_id != 'legacy'")
    )
    pilot_scopes = connection.scalar(
        sa.text(
            "SELECT COUNT(*) FROM publication_capacity_scopes WHERE id NOT IN ('production', 'legacy')"
        )
    )
    if active or pilot_scopes:
        raise RuntimeError("Reconcile scoped publication reservations before downgrade")
    op.drop_table("publication_capacity_reservations")
    op.drop_table("publication_creator_claims")
    op.drop_table("publication_capacity_scopes")
