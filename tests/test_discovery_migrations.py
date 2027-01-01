"""D1 schema upgrade/downgrade, rollback and legacy-data preservation."""

import asyncio
import os
from pathlib import Path
from uuid import uuid4

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("aiosqlite")

import sqlalchemy.ext.asyncio as async_sa
from alembic.config import Config
from alembic.operations import Operations
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from alembic import command


@pytest.fixture(params=["sqlite", "postgres"])
def migrated_database(request, tmp_path, monkeypatch):
    schema = None
    if request.param == "sqlite":
        url = f"sqlite+aiosqlite:///{(tmp_path / 'discovery.sqlite3').as_posix()}"
        options = {}
    else:
        url = os.environ.get("CATS_TEST_POSTGRES_URL")
        if not url:
            pytest.skip("disposable PostgreSQL not configured")
        parsed = make_url(url)
        assert os.environ.get("CATS_TEST_POSTGRES_DISPOSABLE") == "1"
        assert parsed.host in {"127.0.0.1", "localhost"}
        assert parsed.database == parsed.username == "cats_test"
        schema = "discovery_" + uuid4().hex
        options = {"connect_args": {"server_settings": {"search_path": schema}}}

    async def execute(statement, *, unscoped=False, fetch=False):
        engine = async_sa.create_async_engine(url, **({} if unscoped else options))
        try:
            async with engine.begin() as connection:
                result = await connection.execute(text(statement))
                return result.fetchall() if fetch else None
        finally:
            await engine.dispose()

    if schema:
        asyncio.run(execute(f'CREATE SCHEMA "{schema}"', unscoped=True))
        original = async_sa.async_engine_from_config

        def configured(*args, **kwargs):
            return original(*args, **kwargs, **options)

        monkeypatch.setattr(async_sa, "async_engine_from_config", configured)
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.attributes["configure_logger"] = False
    config.set_main_option("script_location", str(root / "alembic"))
    monkeypatch.setenv("DATABASE_URL", url)
    try:
        yield config, execute, url, options
    finally:
        if schema:
            asyncio.run(execute(f'DROP SCHEMA "{schema}" CASCADE', unscoped=True))


def test_upgrade_downgrade_reupgrade_preserves_legacy(migrated_database):
    config, execute, _, _ = migrated_database
    command.upgrade(config, "0007_review_rejection")
    asyncio.run(
        execute(
            "INSERT INTO cat_video_submissions "
            "(id,source_provider,source_media_id,status) "
            "VALUES ('legacy','youtube','legacy','pending')"
        )
    )
    command.upgrade(config, "head")
    command.check(config)
    assert asyncio.run(execute("SELECT version_num FROM alembic_version", fetch=True)) == [
        ("0011_publication_capacity",)
    ]
    assert asyncio.run(execute("SELECT version FROM watchlist_control WHERE id=1", fetch=True)) == [
        (0,)
    ]
    command.downgrade(config, "0007_review_rejection")
    assert asyncio.run(
        execute("SELECT source_media_id FROM cat_video_submissions", fetch=True)
    ) == [("legacy",)]
    command.upgrade(config, "head")
    command.check(config)


def test_fresh_upgrade_and_interrupted_ddl_are_atomic(migrated_database, monkeypatch):
    config, execute, url, options = migrated_database
    command.upgrade(config, "0007_review_rejection")
    original = Operations.create_table

    def fail(operations, name, *args, **kwargs):
        result = original(operations, name, *args, **kwargs)
        if name == "watchlist_requests":
            raise RuntimeError("synthetic migration interruption")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(Operations, "create_table", fail)
        with pytest.raises(RuntimeError, match="synthetic migration interruption"):
            command.upgrade(config, "head")
    assert asyncio.run(execute("SELECT version_num FROM alembic_version", fetch=True)) == [
        ("0007_review_rejection",)
    ]

    async def tables():
        engine = async_sa.create_async_engine(url, **options)
        try:
            async with engine.connect() as connection:
                return await connection.run_sync(lambda sync: inspect(sync).get_table_names())
        finally:
            await engine.dispose()

    assert not {"watched_channels", "watchlist_control", "watchlist_requests"} & set(
        asyncio.run(tables())
    )
    command.upgrade(config, "head")
    command.check(config)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)


def test_ledger_migration_rollback_preserves_watchlist(migrated_database):
    config, execute, _, _ = migrated_database
    command.upgrade(config, "0008_discovery_watchlist")
    asyncio.run(execute("UPDATE watchlist_control SET version=7 WHERE id=1"))
    command.upgrade(config, "0009_discovery_ledger")
    for table in (
        "discovery_candidates",
        "discovery_observations",
        "discovery_scan_runs",
        "discovery_checkpoints",
    ):
        assert asyncio.run(execute(f"SELECT COUNT(*) FROM {table}", fetch=True)) == [(0,)]
    command.downgrade(config, "0008_discovery_watchlist")
    assert asyncio.run(execute("SELECT version FROM watchlist_control WHERE id=1", fetch=True)) == [
        (7,)
    ]
    command.upgrade(config, "head")
    command.check(config)


def test_pending_handoffs_block_lossy_downgrade(migrated_database):
    config, execute, _, _ = migrated_database
    command.upgrade(config, "head")
    asyncio.run(
        execute(
            "INSERT INTO watched_channels "
            "(id, reference, enabled, retired, status, evidence, page_budget, lookback_days, version, provider, channel_id) "
            "VALUES ('channel', 'UC0000000000000000000000', TRUE, FALSE, 'resolved', 'synthetic', 30, 30, 1, 'youtube', 'UC0000000000000000000000')"
        )
    )
    asyncio.run(
        execute(
            "INSERT INTO discovery_review_handoffs (run_id, watchlist_id, expires_at) "
            "VALUES ('run', 'channel', '2030-01-01 00:00:00')"
        )
    )
    with pytest.raises(RuntimeError, match="Resolve pending discovery review handoffs"):
        command.downgrade(config, "0009_discovery_ledger")
    assert asyncio.run(execute("SELECT COUNT(*) FROM discovery_review_handoffs", fetch=True)) == [
        (1,)
    ]
    asyncio.run(execute("DELETE FROM discovery_review_handoffs"))
    command.downgrade(config, "0009_discovery_ledger")
    command.upgrade(config, "head")
    command.check(config)


def test_capacity_migration_backfills_existing_publication_without_inventing_scope(
    migrated_database,
):
    config, execute, url, options = migrated_database
    if options:
        pytest.skip("SQLite restore test; PostgreSQL migration suite is separate")
    from cats_channel.persistence import Database, SourceIdentity
    from cats_channel.reply_chains.service import ReplyChainService

    command.upgrade(config, "0010_discovery_review_handoffs")

    async def seed():
        database = Database(url)
        try:
            async with database.unit_of_work() as uow:
                thread = await uow.threads.get_or_create(SourceIdentity("youtube", "creator"))
                submission = await uow.submissions.create(
                    source_provider="youtube",
                    source_media_id="historical",
                    source_channel_id="creator",
                    source_identity_status="verified",
                    thread_id=thread.id,
                    status="validated",
                )
            chains = ReplyChainService(database.unit_of_work, destination_chat_id=-100123)
            intent = await chains.create_normal_intent(submission.id, thread.id)
            post = await chains.finalize_intent(intent.id)
            async with database.unit_of_work() as uow:
                await uow.publications.create(post.post_id, -100123)
        finally:
            await database.dispose()

    asyncio.run(seed())
    command.upgrade(config, "head")
    command.check(config)
    assert asyncio.run(
        execute(
            "SELECT scope_id, COUNT(*) FROM publication_capacity_reservations GROUP BY scope_id",
            fetch=True,
        )
    ) == [("legacy", 1)]
    assert asyncio.run(
        execute("SELECT reserved FROM publication_capacity_scopes WHERE id='legacy'", fetch=True)
    ) == [(1,)]

    async def finite_capacity_is_blocked():
        from cats_channel.publication.errors import PublicationError

        database = Database(url)
        try:
            with pytest.raises(PublicationError, match="publication_legacy_capacity_unresolved"):
                async with database.unit_of_work() as uow:
                    await uow.publications.configure_capacity("production", 2)
        finally:
            await database.dispose()

    asyncio.run(finite_capacity_is_blocked())
    command.downgrade(config, "0010_discovery_review_handoffs")
    command.upgrade(config, "head")
    assert asyncio.run(
        execute("SELECT COUNT(*) FROM publication_capacity_reservations", fetch=True)
    ) == [(1,)]
