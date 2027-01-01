"""Isolated SQLite history import never modifies either input."""

import pytest
from test_publication import DESTINATION, pending, publisher

from cats_channel.persistence import Database
from tools.roster.migrate_publications import migrate_copy
from tools.roster.reconciliation import ReconciliationError, inspect


async def create_history(path, *, source, failure=None):
    db = Database(f"sqlite+aiosqlite:///{path}")
    await db.create_schema_for_tests()
    service = publisher(db)
    submission, _ = await pending(db, service, source=source)
    service.transport.error = failure
    result = await service.approve_pilot(submission.id)
    await db.dispose()
    return submission, result


async def test_import_preserves_receipt_and_is_idempotent(tmp_path):
    pilot, authority = tmp_path / "pilot.sqlite3", tmp_path / "authority.sqlite3"
    _, result = await create_history(pilot, source="pilot-source")
    empty = Database(f"sqlite+aiosqlite:///{authority}")
    await empty.create_schema_for_tests()
    await empty.dispose()
    before = pilot.read_bytes(), authority.read_bytes()
    output = tmp_path / "merged.sqlite3"
    report = migrate_copy(pilot, authority, output, scope_id="pilot:fixture", capacity=9)
    assert report == {"status": "imported", "pilot_publications": 1, "cutover_authorized": False}
    assert (pilot.read_bytes(), authority.read_bytes()) == before
    merged = Database(f"sqlite+aiosqlite:///{output}")
    async with merged.unit_of_work() as uow:
        publication = await uow.publications.get(result.id)
        projection = await uow.projections.get_destination(
            post_id=publication.post_id, chat_id=DESTINATION
        )
        assert publication.state == "confirmed" and projection.reference.message_id == 1
    await merged.dispose()
    second = tmp_path / "second.sqlite3"
    assert (
        migrate_copy(pilot, output, second, scope_id="pilot:fixture", capacity=9)["status"]
        == "already_imported"
    )
    assert inspect(pilot, second)["inventory"]["matching_receipts"] == 1


@pytest.mark.parametrize("mode", ["unknown", "conflict"])
async def test_import_refuses_uncertainty_or_conflict_without_output(tmp_path, mode):
    pilot, authority = tmp_path / "pilot.sqlite3", tmp_path / "authority.sqlite3"
    await create_history(
        pilot, source="pilot-source", failure=TimeoutError() if mode == "unknown" else None
    )
    if mode == "conflict":
        await create_history(
            authority, source="authority-source"
        )  # same destination message coordinate
    else:
        empty = Database(f"sqlite+aiosqlite:///{authority}")
        await empty.create_schema_for_tests()
        await empty.dispose()
    before = pilot.read_bytes(), authority.read_bytes()
    output = tmp_path / "refused.sqlite3"
    with pytest.raises(ReconciliationError):
        migrate_copy(pilot, authority, output, scope_id="pilot:fixture", capacity=9)
    assert not output.exists()
    assert (pilot.read_bytes(), authority.read_bytes()) == before


async def test_shared_roster_requires_imported_receipts_and_pilot_reservations(tmp_path):
    from tools.roster.reconciliation import verify_shared_history

    pilot, authority = tmp_path / "pilot.sqlite3", tmp_path / "authority.sqlite3"
    await create_history(pilot, source="pilot-source")
    empty = Database(f"sqlite+aiosqlite:///{authority}")
    await empty.create_schema_for_tests()
    await empty.dispose()
    with pytest.raises(ReconciliationError):
        verify_shared_history(pilot, authority, scope_id="pilot:fixture", capacity=9)
    merged = tmp_path / "merged.sqlite3"
    migrate_copy(pilot, authority, merged, scope_id="pilot:fixture", capacity=9)
    verify_shared_history(pilot, merged, scope_id="pilot:fixture", capacity=9)
    with pytest.raises(ReconciliationError):
        verify_shared_history(pilot, merged, scope_id="pilot:other", capacity=9)


async def test_roster_refuses_isolated_authority_until_history_is_in_shared_database(
    tmp_path, monkeypatch
):
    import os

    from tools.roster import runtime

    root = tmp_path / "state"
    root.mkdir()
    (root / ".env").touch()
    pilot, authority = root / "live-only.sqlite3", tmp_path / "authority.sqlite3"
    await create_history(pilot, source="pilot-source")
    empty = Database(f"sqlite+aiosqlite:///{authority}")
    await empty.create_schema_for_tests()
    await empty.dispose()
    digest = "a" * 64
    monkeypatch.setattr(runtime, "state", root, raising=False)
    monkeypatch.setattr(
        runtime,
        "authorize",
        lambda: {
            "production_db": str(authority),
            "shared_authority_cutover": True,
            "history_reconciled": True,
        },
    )
    with pytest.raises(ReconciliationError):
        runtime.configure(digest)
    merged = tmp_path / "merged.sqlite3"
    migrate_copy(pilot, authority, merged, scope_id="pilot:" + digest[:40], capacity=9)
    monkeypatch.setattr(
        runtime,
        "authorize",
        lambda: {
            "production_db": str(merged),
            "shared_authority_cutover": True,
            "history_reconciled": True,
        },
    )
    monkeypatch.delenv("DATABASE_URL", raising=False)
    runtime.configure(digest)
    assert os.environ["DATABASE_URL"] == "sqlite+aiosqlite:///" + str(merged)
    assert runtime.production == merged
