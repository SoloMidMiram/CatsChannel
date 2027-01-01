"""Offline, read-only reconciliation assessment; never a cutover approval."""

import sqlite3

import pytest

from tools.roster.reconciliation import ReconciliationError, inspect

SCHEMA = """
CREATE TABLE cat_threads(id TEXT PRIMARY KEY, source_provider TEXT, source_channel_id TEXT, root_post_id TEXT, tail_post_id TEXT);
CREATE TABLE cat_video_submissions(id TEXT PRIMARY KEY, source_provider TEXT, source_media_id TEXT);
CREATE TABLE cat_posts(id TEXT PRIMARY KEY, submission_id TEXT, thread_id TEXT, parent_post_id TEXT);
CREATE TABLE publications(id TEXT PRIMARY KEY, post_id TEXT, destination_chat_id INTEGER, state TEXT, current_attempt_id TEXT);
CREATE TABLE publication_attempts(id TEXT PRIMARY KEY, publication_id TEXT, outcome TEXT, recovery TEXT);
CREATE TABLE telegram_message_refs(post_id TEXT, purpose TEXT, chat_id INTEGER, message_id INTEGER);
"""


def ledger(path, *, state="confirmed", source="v1", channel="c1", chat=-1, message=17):
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO cat_threads VALUES ('t','youtube',?,'p','p')", (channel,))
        db.execute("INSERT INTO cat_video_submissions VALUES ('s','youtube',?)", (source,))
        db.execute("INSERT INTO cat_posts VALUES ('p','s','t',NULL)")
        db.execute("INSERT INTO publications VALUES ('u','p',?,?, 'a')", (chat, state))
        db.execute("INSERT INTO publication_attempts VALUES ('a','u',?,NULL)", (state,))
        if message is not None:
            db.execute(
                "INSERT INTO telegram_message_refs VALUES ('p','destination',?,?)", (chat, message)
            )


def test_conflicts_and_uncertainty_are_advisory_and_read_only(tmp_path):
    pilot, authority = tmp_path / "pilot.db", tmp_path / "authority.db"
    ledger(pilot, state="unknown")
    ledger(authority)
    before = (pilot.read_bytes(), authority.read_bytes())
    report = inspect(pilot, authority)
    assert report["issues"] == {
        "creator_graph_collision": 1,
        "destination_coordinate_collision": 1,
        "pilot_uncertain_publication": 1,
        "pilot_nonconfirmed_attempt": 1,
        "source_identity_collision": 1,
        "unconfirmed_or_inconsistent_attempt": 1,
    }
    assert report["advisory_only"] and not report["cutover_authorized"]
    assert not report["writer_quiescence_verified"]
    assert (pilot.read_bytes(), authority.read_bytes()) == before


def test_clean_report_does_not_authorize_cutover_and_missing_receipt_is_flagged(tmp_path):
    pilot, authority = tmp_path / "pilot.db", tmp_path / "authority.db"
    ledger(pilot, message=None)
    ledger(authority, source="v2", channel="c2", message=18)
    report = inspect(pilot, authority)
    assert report["issues"] == {"missing_confirmed_destination": 1}
    assert not report["cutover_authorized"]
    with sqlite3.connect(pilot) as db:
        db.execute("INSERT INTO telegram_message_refs VALUES ('p','destination',-1,17)")
    report = inspect(pilot, authority)
    assert not report["issues"] and not report["cutover_authorized"]
    with pytest.raises(ReconciliationError):
        inspect(pilot, pilot)


def test_missing_join_and_unconfirmed_parent_require_reconciliation(tmp_path):
    pilot, authority = tmp_path / "pilot.db", tmp_path / "authority.db"
    ledger(pilot)
    ledger(authority, source="v2", channel="c2", message=18)
    with sqlite3.connect(pilot) as db:
        db.execute("INSERT INTO cat_video_submissions VALUES ('s2','youtube','v3')")
        db.execute("INSERT INTO cat_posts VALUES ('p2','s2','t','p')")
        db.execute("INSERT INTO publications VALUES ('u2','p2',-2,'confirmed','a2')")
        db.execute("INSERT INTO publication_attempts VALUES ('a2','u2','confirmed',NULL)")
        db.execute("INSERT INTO telegram_message_refs VALUES ('p2','destination',-2,19)")
        db.execute("INSERT INTO cat_video_submissions VALUES ('orphan','youtube','v4')")
    issues = inspect(pilot, authority)["issues"]
    assert issues["unconfirmed_parent"] == 1
    assert issues["unplaced_submission"] == 1
    with sqlite3.connect(pilot) as db:
        db.execute("DELETE FROM cat_posts WHERE id='p2'")
    assert inspect(pilot, authority)["issues"]["publication_join_mismatch"] == 1


def test_self_cycle_and_uncertain_authority_are_not_hidden(tmp_path):
    pilot, authority = tmp_path / "pilot.db", tmp_path / "authority.db"
    ledger(pilot)
    ledger(authority, state="unknown", source="v2", channel="c2", message=18)
    with sqlite3.connect(pilot) as db:
        db.execute("UPDATE cat_posts SET parent_post_id='p' WHERE id='p'")
    issues = inspect(pilot, authority)["issues"]
    assert issues["pilot_invalid_creator_graph"] == 1
    assert issues["authority_uncertain_publication"] == 1


def test_audit_accepts_real_schema_without_claiming_approval(tmp_path):
    from sqlalchemy import create_engine

    from cats_channel.persistence.models import Base

    pilot, authority = tmp_path / "pilot.db", tmp_path / "authority.db"
    for path in (pilot, authority):
        engine = create_engine(f"sqlite:///{path}")
        try:
            Base.metadata.create_all(engine)
        finally:
            engine.dispose()
    result = inspect(pilot, authority)
    assert result["issues"] == {}
    assert not result["cutover_authorized"] and result["advisory_only"]


def test_reconciled_unknown_remains_auditable_without_false_outstanding_attempt(tmp_path):
    pilot, authority = tmp_path / "pilot.db", tmp_path / "authority.db"
    ledger(pilot)
    ledger(authority, source="v2", channel="c2", message=18)
    with sqlite3.connect(pilot) as db:
        db.execute(
            "UPDATE publication_attempts SET outcome='unknown', recovery='confirmed_reference'"
        )
    report = inspect(pilot, authority)
    assert report["issues"] == {}
    assert report["advisory_only"] and not report["cutover_authorized"]
    with sqlite3.connect(pilot) as db:
        db.execute("UPDATE publication_attempts SET recovery='operator_required'")
    assert inspect(pilot, authority)["issues"]["pilot_nonconfirmed_attempt"] == 1


def test_inventory_distinguishes_matching_missing_and_conflicting_receipts(tmp_path):
    pilot, authority = tmp_path / "pilot.db", tmp_path / "authority.db"
    ledger(pilot)
    ledger(authority)
    assert inspect(pilot, authority)["inventory"]["matching_receipts"] == 1
    with sqlite3.connect(authority) as db:
        db.execute("UPDATE telegram_message_refs SET message_id=19")
    assert inspect(pilot, authority)["inventory"]["conflicting_or_missing_receipts"] == 1
    with sqlite3.connect(authority) as db:
        db.execute("UPDATE cat_video_submissions SET source_media_id='other'")
    inventory = inspect(pilot, authority)["inventory"]
    assert inventory["missing_from_authority"] == inventory["authority_only"] == 1
    assert inventory["pilot_capacity_discrepancies"] is None
