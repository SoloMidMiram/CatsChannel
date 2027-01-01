"""Read-only cross-ledger conflict report; never authorizes or performs a cutover."""

import sqlite3
from collections import Counter
from pathlib import Path


class ReconciliationError(ValueError):
    """The input cannot be safely inspected as a consistent ledger snapshot."""


def _open(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ReconciliationError("ledger must be an existing file")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
        db.close()
        raise ReconciliationError("ledger integrity check failed")
    return db


def _rows(db):
    return db.execute(
        """SELECT s.source_provider, s.source_media_id, t.source_channel_id,
                  p.id, p.parent_post_id, u.id, u.destination_chat_id, u.state,
                  u.current_attempt_id, a.id, a.outcome, a.recovery, r.chat_id, r.message_id
           FROM cat_posts p
           JOIN cat_video_submissions s ON s.id=p.submission_id
           JOIN cat_threads t ON t.id=p.thread_id
           JOIN publications u ON u.post_id=p.id
           LEFT JOIN publication_attempts a ON a.id=u.current_attempt_id AND a.publication_id=u.id
           LEFT JOIN telegram_message_refs r ON r.post_id=p.id
             AND r.purpose='destination' AND r.chat_id=u.destination_chat_id
           ORDER BY s.source_provider, s.source_media_id, u.destination_chat_id"""
    ).fetchall()


def _invalid_graphs(db):
    invalid = 0
    for thread, root, tail in db.execute("SELECT id, root_post_id, tail_post_id FROM cat_threads"):
        posts = dict(
            db.execute("SELECT id, parent_post_id FROM cat_posts WHERE thread_id=?", (thread,))
        )
        if not posts:
            invalid += int(root is not None or tail is not None)
            continue
        if root not in posts or tail not in posts or posts.get(root) is not None:
            invalid += 1
            continue
        for post in posts:
            seen = set()
            cursor = post
            while cursor is not None and cursor in posts and cursor not in seen:
                seen.add(cursor)
                cursor = posts[cursor]
            if cursor is not None or root not in seen:
                invalid += 1
                break
    return invalid


def inspect(pilot_path, authority_path):
    """Report conflicts for later manual review, using isolated SQLite copies.

    Inputs must be operator-created consistent copies, including any WAL data;
    never point this at a live ledger. This is not a migration, a complete
    equivalence proof, or a proof of writer quiescence. It cannot grant permission
    to send or to promote either database to an authority.
    """
    if Path(pilot_path).samefile(authority_path):
        raise ReconciliationError("expected two distinct ledgers")
    pilot = _open(pilot_path)
    try:
        authority = _open(authority_path)
        try:
            src = _rows(pilot)
            dst = _rows(authority)
            issues = Counter()
            for name, db in (("pilot", pilot), ("authority", authority)):
                fk_errors = len(db.execute("PRAGMA foreign_key_check").fetchall())
                if fk_errors:
                    issues[f"{name}_foreign_key_errors"] += fk_errors
                uncertain = db.execute(
                    "SELECT count(*) FROM publications WHERE state IN ('sending','unknown')"
                ).fetchone()[0]
                if uncertain:
                    issues[f"{name}_uncertain_publication"] += uncertain
                unresolved_attempts = db.execute(
                    "SELECT count(*) FROM publication_attempts WHERE outcome IS NULL OR "
                    "(outcome!='confirmed' AND NOT (outcome='unknown' AND "
                    "coalesce(recovery, '') = 'confirmed_reference'))"
                ).fetchone()[0]
                if unresolved_attempts:
                    issues[f"{name}_nonconfirmed_attempt"] += unresolved_attempts
                invalid = _invalid_graphs(db)
                if invalid:
                    issues[f"{name}_invalid_creator_graph"] += invalid
            if len(src) != pilot.execute("SELECT count(*) FROM publications").fetchone()[0]:
                issues["publication_join_mismatch"] += 1
            for (
                provider,
                video,
                channel,
                post,
                parent,
                publication,
                chat,
                state,
                attempt,
                attempt_id,
                outcome,
                recovery,
                ref_chat,
                message,
            ) in src:
                if (
                    state != "confirmed"
                    or not attempt
                    or attempt_id != attempt
                    or not (
                        outcome == "confirmed"
                        or (outcome == "unknown" and recovery == "confirmed_reference")
                    )
                ):
                    issues["unconfirmed_or_inconsistent_attempt"] += 1
                if state == "confirmed" and (
                    ref_chat != chat or not isinstance(message, int) or message <= 0
                ):
                    issues["missing_confirmed_destination"] += 1
                if (
                    parent
                    and pilot.execute(
                        "SELECT 1 FROM cat_posts WHERE id=? AND thread_id=(SELECT thread_id FROM cat_posts WHERE id=?)",
                        (parent, post),
                    ).fetchone()
                    is None
                ):
                    issues["invalid_parent"] += 1
                elif (
                    parent
                    and not pilot.execute(
                        """SELECT 1 FROM publications u JOIN telegram_message_refs r
                       ON r.post_id=u.post_id AND r.chat_id=u.destination_chat_id
                       AND r.purpose='destination'
                       WHERE u.post_id=? AND u.destination_chat_id=?
                       AND u.state='confirmed' AND r.message_id>0""",
                        (parent, chat),
                    ).fetchone()
                ):
                    issues["unconfirmed_parent"] += 1
                if authority.execute(
                    "SELECT 1 FROM cat_video_submissions WHERE source_provider=? AND source_media_id=?",
                    (provider, video),
                ).fetchone():
                    issues["source_identity_collision"] += 1
                if authority.execute(
                    "SELECT 1 FROM cat_threads WHERE source_provider=? AND source_channel_id=?",
                    (provider, channel),
                ).fetchone():
                    issues["creator_graph_collision"] += 1
                if (
                    message
                    and authority.execute(
                        "SELECT 1 FROM telegram_message_refs WHERE chat_id=? AND message_id=?",
                        (chat, message),
                    ).fetchone()
                ):
                    issues["destination_coordinate_collision"] += 1
            orphan_attempts = pilot.execute(
                "SELECT count(*) FROM publication_attempts a LEFT JOIN publications u ON u.id=a.publication_id WHERE u.id IS NULL"
            ).fetchone()[0]
            if orphan_attempts:
                issues["orphan_attempt"] += orphan_attempts
            unplaced = pilot.execute(
                "SELECT count(*) FROM cat_video_submissions s LEFT JOIN cat_posts p ON p.submission_id=s.id WHERE p.id IS NULL"
            ).fetchone()[0]
            if unplaced:
                issues["unplaced_submission"] += unplaced
            unpublished = pilot.execute(
                "SELECT count(*) FROM cat_posts p LEFT JOIN publications u ON u.post_id=p.id WHERE u.id IS NULL"
            ).fetchone()[0]
            if unpublished:
                issues["post_without_publication"] += unpublished
            return {
                "pilot_publications": len(src),
                "authority_publications": len(dst),
                "issues": dict(sorted(issues.items())),
                "advisory_only": True,
                "limitations": [
                    "not a complete cross-ledger equivalence or migration assessment",
                    "independent copies do not prove simultaneous writer quiescence",
                ],
                "writer_quiescence_verified": False,
                "cutover_authorized": False,
            }
        finally:
            authority.close()
    except sqlite3.Error as error:
        raise ReconciliationError("ledger schema or read failure") from error
    finally:
        pilot.close()
