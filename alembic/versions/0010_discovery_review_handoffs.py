"""Persist completed discovery scans awaiting review handoff."""

import sqlalchemy as sa

from alembic import op

revision = "0010_discovery_review_handoffs"
down_revision = "0009_discovery_ledger"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "discovery_review_handoffs",
        sa.Column("run_id", sa.String(36), primary_key=True),
        sa.Column(
            "watchlist_id", sa.String(36), sa.ForeignKey("watched_channels.id"), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    connection = op.get_bind()
    count = connection.scalar(sa.text("SELECT COUNT(*) FROM discovery_review_handoffs"))
    if count:
        raise RuntimeError("Resolve pending discovery review handoffs before downgrade")
    op.drop_table("discovery_review_handoffs")
