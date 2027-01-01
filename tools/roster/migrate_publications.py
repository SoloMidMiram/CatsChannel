"""Copy an unambiguous pilot history into a new isolated SQLite authority copy.

This never opens an input database writable. It is not a live cutover tool.
"""

import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from .reconciliation import ReconciliationError, inspect

_TABLES = (
    "cat_threads",
    "cat_video_submissions",
    "cat_posts",
    "post_intents",
    "media_handoff_requests",
    "publications",
    "publication_attempts",
    "telegram_message_refs",
    "reply_entry_tokens",
    "review_items",
)


def _columns(db, schema, table):
    rows = db.execute(f'PRAGMA {schema}.table_info("{table}")').fetchall()
    if not rows:
        raise ReconciliationError("required history table missing")
    return [row[1] for row in rows]


def _already_copied(db, table, columns):
    # SQLite IS compares NULL and preserves exact stored values without inference.
    comparison = " AND ".join(f'm."{col}" IS s."{col}"' for col in columns)
    return (
        db.execute(
            f'SELECT NOT EXISTS (SELECT 1 FROM source."{table}" s '
            f'WHERE NOT EXISTS (SELECT 1 FROM main."{table}" m WHERE {comparison}))'
        ).fetchone()[0]
        == 1
    )


def migrate_copy(pilot_copy, authority_copy, output, *, scope_id, capacity):
    """Produce a new checked copy; inputs are read-only and never modified.

    Conflicting creator graphs, duplicate identities, missing receipts or unresolved
    attempts refuse import. The caller must supply consistent, quiesced snapshots.
    """
    pilot, authority, output = map(Path, (pilot_copy, authority_copy, output))
    if (
        not re.fullmatch(r"pilot:[A-Za-z0-9_-]{1,60}", scope_id)
        or type(capacity) is not int
        or capacity < 1
    ):
        raise ReconciliationError("invalid pilot scope")
    if output.exists() or output.is_symlink():
        raise ReconciliationError("output must not exist")
    if pilot.resolve(strict=True) == authority.resolve(strict=True):
        raise ReconciliationError("inputs must be distinct")
    report = inspect(pilot, authority)
    output.parent.mkdir(parents=False, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=".cats-migration-", suffix=".sqlite3", dir=output.parent
    )
    os.close(fd)
    temp = Path(temp_name)
    try:
        source_db = sqlite3.connect(authority.resolve().as_uri() + "?mode=ro", uri=True)
        target = sqlite3.connect(str(temp), uri=True)
        try:
            source_db.backup(target)
        finally:
            source_db.close()
        try:
            target.execute("PRAGMA foreign_keys=ON")
            target.execute("ATTACH DATABASE ? AS source", (pilot.resolve().as_uri() + "?mode=ro",))
            columns = {}
            for table in _TABLES:
                left = _columns(target, "source", table)
                right = _columns(target, "main", table)
                if left != right:
                    raise ReconciliationError("history schema mismatch")
                columns[table] = left
            if not _columns(target, "main", "publication_capacity_reservations"):
                raise ReconciliationError("capacity schema missing")
            for (raw,) in target.execute(
                "SELECT provenance FROM source.cat_video_submissions WHERE source_provider='telegram'"
            ):
                try:
                    provenance = json.loads(raw)
                    media = provenance.get("media", {}) if isinstance(provenance, dict) else None
                    requested = media.get("requested_video") if isinstance(media, dict) else None
                    video_id = requested.get("video_id") if isinstance(requested, dict) else None
                    if requested is not None and (
                        not isinstance(video_id, str)
                        or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)
                    ):
                        raise ValueError
                except (TypeError, ValueError):
                    raise ReconciliationError("invalid historical video identity") from None
            expected = target.execute("SELECT count(*) FROM source.publications").fetchone()[0]
            creator_claims = []
            for thread_id, provider, source_id in target.execute(
                "SELECT id,source_provider,source_channel_id FROM source.cat_threads WHERE root_post_id IS NOT NULL"
            ):
                channel = None
                if provider == "youtube" and re.fullmatch(r"UC[A-Za-z0-9_-]{22}", source_id):
                    channel = source_id
                elif provider == "telegram" and re.fullmatch(
                    r"auto:youtube:channel/UC[A-Za-z0-9_-]{22}", source_id
                ):
                    channel = source_id.removeprefix("auto:youtube:channel/")
                if channel is not None:
                    creator_claims.append((channel, thread_id))
            copied = bool(expected) and all(_already_copied(target, t, columns[t]) for t in _TABLES)
            ignored = (
                {
                    "source_identity_collision",
                    "creator_graph_collision",
                    "destination_coordinate_collision",
                }
                if copied
                else set()
            )
            if any(key not in ignored for key in report["issues"]):
                raise ReconciliationError("history conflicts require reconciliation")
            inventory = report["inventory"]
            if any(
                inventory.get(key)
                for key in (
                    "pilot_duplicate_identities",
                    "authority_duplicate_identities",
                    "pilot_missing_reply_parents",
                    "authority_missing_reply_parents",
                    "pilot_capacity_discrepancies",
                    "authority_capacity_discrepancies",
                )
            ):
                raise ReconciliationError("history inventory requires reconciliation")
            if copied:
                matched = target.execute(
                    "SELECT count(*) FROM source.publications p JOIN source.cat_posts c ON c.id=p.post_id "
                    "JOIN main.publication_capacity_reservations r "
                    "ON r.submission_id=c.submission_id AND r.destination_chat_id=p.destination_chat_id "
                    "WHERE r.scope_id=?",
                    (scope_id,),
                ).fetchone()[0]
                scope = target.execute(
                    "SELECT capacity,reserved FROM publication_capacity_scopes WHERE id=?",
                    (scope_id,),
                ).fetchone()
                actual = target.execute(
                    "SELECT count(*) FROM publication_capacity_reservations WHERE scope_id=?",
                    (scope_id,),
                ).fetchone()[0]
                if not scope or scope[0] != capacity or scope[1] != actual or matched != expected:
                    raise ReconciliationError("existing import scope mismatch")
                for channel, thread_id in creator_claims:
                    if target.execute(
                        "SELECT thread_id FROM publication_creator_claims WHERE canonical_channel_id=?",
                        (channel,),
                    ).fetchone() != (thread_id,):
                        raise ReconciliationError("existing creator claim mismatch")
            else:
                total = target.execute("SELECT count(*) FROM source.publications").fetchone()[0]
                if total > capacity:
                    raise ReconciliationError("pilot capacity exceeded")
                target.execute("BEGIN IMMEDIATE")
                target.execute("PRAGMA defer_foreign_keys=ON")
                for table in _TABLES:
                    fields = ",".join(f'"{col}"' for col in columns[table])
                    target.execute(
                        f'INSERT INTO main."{table}" ({fields}) SELECT {fields} FROM source."{table}"'
                    )
                target.executemany(
                    "INSERT INTO publication_creator_claims (canonical_channel_id,thread_id) VALUES (?,?)",
                    creator_claims,
                )
                target.execute(
                    "INSERT INTO publication_capacity_scopes (id,capacity,reserved) VALUES (?,?,?)",
                    (scope_id, capacity, total),
                )
                target.execute(
                    "INSERT INTO publication_capacity_reservations (submission_id,destination_chat_id,scope_id,canonical_provider,canonical_media_id) "
                    "SELECT c.submission_id,p.destination_chat_id,?, "
                    "CASE WHEN s.source_provider='telegram' AND json_extract(s.provenance,'$.media.requested_video.video_id') IS NOT NULL THEN 'youtube' ELSE s.source_provider END, "
                    "CASE WHEN s.source_provider='telegram' AND json_extract(s.provenance,'$.media.requested_video.video_id') IS NOT NULL THEN json_extract(s.provenance,'$.media.requested_video.video_id') ELSE s.source_media_id END "
                    "FROM source.publications p JOIN source.cat_posts c ON c.id=p.post_id "
                    "JOIN source.cat_video_submissions s ON s.id=c.submission_id",
                    (scope_id,),
                )
                if target.execute("PRAGMA foreign_key_check").fetchone():
                    raise ReconciliationError("foreign key validation failed")
                target.commit()
            if target.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ReconciliationError("output integrity check failed")
        except sqlite3.Error as error:
            raise ReconciliationError("history import failed") from error
        finally:
            target.close()
        # Atomic create without replacing an existing operator artifact.
        os.link(temp, output)
        return {
            "status": "already_imported" if copied else "imported",
            "pilot_publications": report["pilot_publications"],
            "cutover_authorized": False,
        }
    finally:
        temp.unlink(missing_ok=True)


def main(argv=None):
    """Prepare a new offline copy using the existing owner-window scope digest."""
    import argparse
    import hashlib

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot-copy", type=Path, required=True)
    parser.add_argument("--authority-copy", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--authorization", type=Path, required=True)
    parser.add_argument("--approval-sha256", required=True)
    parser.add_argument("--capacity", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        digest = hashlib.sha256(args.authorization.read_bytes()).hexdigest()
        if (
            not re.fullmatch(r"[a-f0-9]{64}", args.approval_sha256)
            or digest != args.approval_sha256
        ):
            raise ReconciliationError("owner-window digest mismatch")
        report = migrate_copy(
            args.pilot_copy,
            args.authority_copy,
            args.output,
            scope_id="pilot:" + digest[:40],
            capacity=args.capacity,
        )
    except (OSError, sqlite3.Error, ReconciliationError, ValueError):
        print(json.dumps({"status": "blocked", "reason": "offline_migration_refused"}))
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
